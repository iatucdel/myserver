import argparse
import asyncio
from enum import Enum
import sys

from ESP32.audio_capture import MicAudioCapture
from ESP32.audio_playback import SpeakerAudioPlayback
from ESP32.mcp_simulator import ESP32MCPSimulator
from ESP32.ws_client import ESP32WSClient


class DeviceMode(str, Enum):
    IDLE = "IDLE"          # Mode thường: tắt mic, chờ nhấn Enter
    LISTENING = "LISTENING"  # Mode nghe: thu mic và stream Opus lên server


async def run_esp32(ws_url: str, device_id: str, enable_mcp: bool = True, profile: str = "bkit", seed: int | None = None) -> None:
    """Run ESP32 simulator with explicit IDLE <-> LISTENING mode transitions."""
    mic = MicAudioCapture()
    client = ESP32WSClient(ws_url=ws_url, device_id=device_id, enable_mcp=enable_mcp)
    loop = asyncio.get_running_loop()

    ack = await client.connect()
    speaker = SpeakerAudioPlayback(sample_rate=client.server_sample_rate)
    mcp_sim = ESP32MCPSimulator(profile=profile, seed=seed)
    print(f"[ESP32] Đã kết nối server! session_id={ack['session_id']} mcp={enable_mcp}")
    print(f"[ESP32 STATE] {mcp_sim.format_state_summary()}")

    mode = DeviceMode.IDLE
    enter_event = asyncio.Event()
    quit_requested = False
    tts_active = False
    drain_task: asyncio.Task | None = None

    def print_idle_prompt() -> None:
        print("[ESP32] Nhấn Enter để NGHE | 's' trạng thái | 'f' lỗi RS485 | 'o' ngắt/nối STM32 | 'a'/'r' duyệt/từ chối 0x13 | 'q' thoát...")

    def stop_speaker_sync() -> None:
        nonlocal tts_active, drain_task
        tts_active = False
        if drain_task is not None and not drain_task.done():
            drain_task.cancel()
        drain_task = None
        speaker.stop()

    async def _finish_playback_and_prompt() -> None:
        nonlocal tts_active, drain_task
        try:
            await speaker.drain()
        except asyncio.CancelledError:
            return
        tts_active = False
        speaker.stop()
        drain_task = None
        if mode == DeviceMode.IDLE and not quit_requested:
            print_idle_prompt()

    def enter_idle(reason: str, show_prompt: bool = True) -> None:
        nonlocal mode
        if mode == DeviceMode.IDLE:
            return
        mode = DeviceMode.IDLE
        mic.stop()
        print(f"\n[ESP32] {reason} -> Đang ở mode THƯỜNG (IDLE).")
        if show_prompt:
            print_idle_prompt()

    async def enter_listening() -> None:
        nonlocal mode
        if mode == DeviceMode.LISTENING:
            return
        stop_speaker_sync()
        mode = DeviceMode.LISTENING
        await client.start_listening(mode="auto")
        mic.start(loop)
        print("\n[ESP32] -> Mode NGHE (LISTENING): Hãy đặt câu hỏi... (xong 1 câu hoặc im lặng lâu sẽ tự về mode thường)")

    def _handle_audio_pcm(pcm_bytes: bytes) -> None:
        if tts_active and mode != DeviceMode.LISTENING:
            speaker.write_pcm(pcm_bytes)

    def _handle_server_msg(msg: dict) -> None:
        nonlocal tts_active, drain_task
        msg_type = msg.get("type")
        if msg_type == "stt":
            spoken = msg.get("text", "")
            if spoken:
                print(f"\n[Bạn nói] {spoken}")
            else:
                print("\n[ESP32] Không nghe rõ câu hỏi.")
                if mode == DeviceMode.IDLE:
                    print_idle_prompt()
        elif msg_type == "tts":
            state = msg.get("state")
            if state == "start":
                if mode != DeviceMode.LISTENING:
                    if drain_task is not None and not drain_task.done():
                        drain_task.cancel()
                        drain_task = None
                    tts_active = True
                    speaker.start()
            elif state == "sentence_start":
                print(f"[AI trả lời] {msg.get('text', '')}")
            elif state == "stop":
                if tts_active:
                    drain_task = loop.create_task(_finish_playback_and_prompt())
                elif mode == DeviceMode.IDLE:
                    print_idle_prompt()
        elif msg_type == "listen" and msg.get("state") == "stop":
            reason = msg.get("reason")
            if reason == "utterance_completed":
                enter_idle("Đã gửi câu hỏi lên server (đang chờ AI trả lời)", show_prompt=False)
            else:
                enter_idle("Khoảng lặng lớn từ server")
        elif msg_type == "mcp":
            payload = msg.get("payload")
            if isinstance(payload, dict):
                resp_payload = mcp_sim.handle_request(payload)
                if resp_payload is not None:
                    loop.create_task(client.send_mcp_payload(resp_payload))
        elif msg_type == "error":
            print(f"\n[Server ERROR] {msg.get('message', '')}")
            if mode == DeviceMode.IDLE:
                print_idle_prompt()
        else:
            print(f"[Server MSG] {msg}")

    async def input_watcher() -> None:
        nonlocal quit_requested
        while not quit_requested:
            line = await loop.run_in_executor(None, sys.stdin.readline)
            cmd = line.strip().lower() if line else "q"
            if not line or cmd in ("q", "quit", "exit"):
                quit_requested = True
                enter_event.set()
                mic.stop()
                stop_speaker_sync()
                break
            if mode == DeviceMode.IDLE and cmd == "s":
                print(f"[ESP32 STATE] {mcp_sim.format_state_summary()}")
                print_idle_prompt()
                continue
            if mode == DeviceMode.IDLE and cmd == "f":
                mcp_sim.toggle_simulated_fault()
                print_idle_prompt()
                continue
            if mode == DeviceMode.IDLE and cmd == "o":
                mcp_sim.online = not mcp_sim.online
                print(f"STM32 online={mcp_sim.online}")
                print_idle_prompt()
                continue
            if mode == DeviceMode.IDLE and cmd in ("a", "r"):
                proposal_payload = mcp_sim.resolve_pending_proposal(accepted=(cmd == "a"))
                if proposal_payload and enable_mcp:
                    await client.send_mcp_payload(proposal_payload)
                print_idle_prompt()
                continue
            enter_event.set()

    async def audio_sender() -> None:
        while not quit_requested:
            if mode != DeviceMode.LISTENING:
                await asyncio.sleep(0.05)
                continue
            pcm_frame = await mic.read_frame()
            if pcm_frame is None or mode != DeviceMode.LISTENING:
                continue
            await client.send_pcm_frame(pcm_frame)

    async def proposal_watcher():
        while not quit_requested:
            await asyncio.sleep(0.25)
            event = mcp_sim.poll_event()
            if event and enable_mcp:
                await client.send_mcp_payload(event)

    proposal_task = asyncio.create_task(proposal_watcher())
    recv_task = asyncio.create_task(client.receive_loop(_handle_server_msg, _handle_audio_pcm))
    input_task = asyncio.create_task(input_watcher())
    sender_task = asyncio.create_task(audio_sender())

    print_idle_prompt()

    try:
        while not quit_requested:
            await enter_event.wait()
            enter_event.clear()
            if quit_requested:
                break
            if mode == DeviceMode.IDLE:
                await enter_listening()
            else:
                await client.stop_listening()
                enter_idle("Người dùng nhấn Enter dừng nghe")
    finally:
        mic.stop()
        pending_drain = drain_task
        stop_speaker_sync()
        tasks: list[asyncio.Task] = [recv_task, input_task, sender_task, proposal_task]
        if pending_drain is not None:
            tasks.append(pending_drain)
        for t in tasks:
            t.cancel()
            try:
                await t
            except asyncio.CancelledError:
                pass
        await client.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="ESP32 Audio Capture & WS Client")
    parser.add_argument("--url", default="ws://127.0.0.1:8000/datalogger-host/v1/")
    parser.add_argument("--device-id", default="AA:BB:CC:DD:EE:FF")
    parser.add_argument("--no-mcp", action="store_true", help="Disable Device-Side MCP responder")
    parser.add_argument("--profile", choices=["bkit", "water"], default="bkit")
    parser.add_argument("--seed", type=int)
    args = parser.parse_args()
    try:
        asyncio.run(run_esp32(args.url, args.device_id, enable_mcp=not args.no_mcp, profile=args.profile, seed=args.seed))
    except KeyboardInterrupt:
        print("\n[ESP32] Đã ngắt kết nối.")


if __name__ == "__main__":
    main()
