import asyncio
import json
import logging
import os
import time
import uuid
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.llm import chat_with_memory
from app.turn import last_metrics, voice_output
from app.mcp_client import DeviceMCPClient, MCPCallError
from app.opus_codec import OpusDecoder
from app.runtime import ActiveSession, session_registry
from app.stt import transcribe_pcm16
from app.tts import split_sentences_for_tts, text_to_opus_packets
from app.voice_stream import DataloggerHostVADSegmenter

logger = logging.getLogger(__name__)
router = APIRouter(tags=["esp32-ws"])

DEFAULT_IDLE_TIMEOUT_MS = int(os.getenv("IDLE_TIMEOUT_MS", "5000"))
DEFAULT_TTS_ENABLED = os.getenv("TTS_ENABLED", "true").strip().lower() not in (
    "0",
    "false",
    "no",
    "off",
)
TTS_SAMPLE_RATE = 24000
TTS_FRAME_DURATION_MS = 60
TTS_PRE_BUFFER_COUNT = 2


def normalize_device_id(raw: str | None) -> str | None:
    """Normalize Device-Id header/query value; return None if missing or unknown."""
    if not raw:
        return None
    cleaned = raw.strip().lower()
    if not cleaned or cleaned == "unknown":
        return None
    return cleaned


class TurnController:
    """Monotonic turn tracker eliminating barge-in race conditions across STT/LLM/TTS."""

    def __init__(self) -> None:
        self._turn_id: int = 0
        self._cancel_events: dict[int, asyncio.Event] = {}

    @property
    def current_turn_id(self) -> int:
        return self._turn_id

    def bump(self) -> int:
        """Invalidate the active turn, signal its cancel event, and advance turn_id."""
        prev = self._cancel_events.pop(self._turn_id, None)
        if prev is not None:
            prev.set()
        self._turn_id += 1
        return self._turn_id

    def is_current(self, turn_id: int) -> bool:
        return turn_id == self._turn_id

    def get_cancel_event(self, turn_id: int) -> asyncio.Event:
        ev = self._cancel_events.get(turn_id)
        if ev is None:
            ev = asyncio.Event()
            if turn_id != self._turn_id:
                ev.set()
            else:
                self._cancel_events[turn_id] = ev
        return ev

    def cleanup(self, turn_id: int) -> None:
        self._cancel_events.pop(turn_id, None)


async def _wait_abortable(abort_event: asyncio.Event, delay_s: float) -> bool:
    """Sleep up to delay_s; return True if abort_event fired early."""
    if delay_s <= 0:
        return abort_event.is_set()
    try:
        await asyncio.wait_for(abort_event.wait(), timeout=delay_s)
        return True
    except asyncio.TimeoutError:
        return False


async def _synthesize_tts_abortable(text: str, abort_event: asyncio.Event) -> list[bytes]:
    """Synthesize TTS Opus packets unless abort_event is triggered first."""
    tts_task = asyncio.create_task(
        text_to_opus_packets(
            text,
            target_sample_rate=TTS_SAMPLE_RATE,
            frame_duration_ms=TTS_FRAME_DURATION_MS,
        )
    )
    abort_task = asyncio.create_task(abort_event.wait())
    done, pending = await asyncio.wait(
        {tts_task, abort_task},
        return_when=asyncio.FIRST_COMPLETED,
    )
    for task in pending:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    if abort_task in done and abort_event.is_set():
        return []
    return await tts_task


async def send_opus_audio_stream(
    websocket: WebSocket,
    opus_packets: list[bytes],
    abort_event: asyncio.Event,
    frame_duration_ms: int = TTS_FRAME_DURATION_MS,
    pre_buffer_count: int = TTS_PRE_BUFFER_COUNT,
    drain_tail: bool = True,
) -> bool:
    """Send 60ms Opus packets with initial pre-buffer + monotonic rate pacing."""
    if not opus_packets or abort_event.is_set():
        return not abort_event.is_set()

    interval_s = frame_duration_ms / 1000.0
    pace_origin: float | None = None

    for idx, packet in enumerate(opus_packets):
        if abort_event.is_set():
            return False

        if idx >= pre_buffer_count:
            if pace_origin is None:
                pace_origin = time.monotonic()
            target_time = pace_origin + (idx - pre_buffer_count + 1) * interval_s
            wait_s = target_time - time.monotonic()
            if await _wait_abortable(abort_event, wait_s):
                return False

        await websocket.send_bytes(packet)

    if drain_tail:
        drain_frames = min(len(opus_packets), pre_buffer_count + 1)
        if await _wait_abortable(abort_event, drain_frames * interval_s):
            return False
    return True


async def _queue_get_abortable(
    queue: asyncio.Queue[tuple[str, list[bytes]] | None],
    abort_event: asyncio.Event,
) -> tuple[str, list[bytes]] | None:
    """Wait for the next synthesized sentence or return None immediately on abort."""
    if abort_event.is_set():
        return None
    get_task = asyncio.create_task(queue.get())
    abort_task = asyncio.create_task(abort_event.wait())
    done, pending = await asyncio.wait(
        {get_task, abort_task},
        return_when=asyncio.FIRST_COMPLETED,
    )
    for task in pending:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    if abort_task in done and abort_event.is_set():
        return None
    return await get_task


async def stream_reply_as_tts_sentences(
    websocket: WebSocket,
    session_id: str,
    reply: str,
    tts_enabled: bool,
    abort_event: asyncio.Event,
) -> None:
    """Synthesize and stream an LLM reply sentence-by-sentence with background prefetch."""
    sentences = split_sentences_for_tts(reply)
    if not sentences and reply.strip():
        sentences = [reply.strip()]

    await websocket.send_json({"type": "tts", "state": "start", "session_id": session_id})

    if not tts_enabled or not sentences or abort_event.is_set():
        if sentences and not abort_event.is_set():
            await websocket.send_json(
                {
                    "type": "tts",
                    "state": "sentence_start",
                    "text": reply,
                    "session_id": session_id,
                }
            )
        await websocket.send_json({"type": "tts", "state": "stop", "session_id": session_id})
        return

    sentence_queue: asyncio.Queue[tuple[str, list[bytes]] | None] = asyncio.Queue(maxsize=1)

    async def _producer() -> None:
        try:
            for idx, sentence in enumerate(sentences, start=1):
                if abort_event.is_set():
                    break
                try:
                    t_tts = time.perf_counter()
                    opus_packets = await _synthesize_tts_abortable(sentence, abort_event)
                    if opus_packets and not abort_event.is_set():
                        logger.info(
                            "Session %s | TTS sentence %d/%d synthesized %d packets in %.2fs",
                            session_id,
                            idx,
                            len(sentences),
                            len(opus_packets),
                            time.perf_counter() - t_tts,
                        )
                except Exception as tts_err:
                    logger.warning(
                        "TTS error in session %s sentence %d/%d (falling back to text-only): %s",
                        session_id,
                        idx,
                        len(sentences),
                        tts_err,
                    )
                    opus_packets = []

                if abort_event.is_set():
                    break
                await sentence_queue.put((sentence, opus_packets))
        finally:
            if not abort_event.is_set():
                await sentence_queue.put(None)

    producer_task = asyncio.create_task(_producer())
    has_sent_audio = False
    total_packets_sent = 0

    try:
        while not abort_event.is_set():
            item = await _queue_get_abortable(sentence_queue, abort_event)
            if item is None:
                break
            sentence, opus_packets = item
            await websocket.send_json(
                {
                    "type": "tts",
                    "state": "sentence_start",
                    "text": sentence,
                    "session_id": session_id,
                }
            )
            if opus_packets and not abort_event.is_set():
                pre_buf = TTS_PRE_BUFFER_COUNT if not has_sent_audio else 0
                ok = await send_opus_audio_stream(
                    websocket,
                    opus_packets,
                    abort_event,
                    pre_buffer_count=pre_buf,
                    drain_tail=False,
                )
                has_sent_audio = True
                total_packets_sent += len(opus_packets)
                if not ok:
                    break
    finally:
        if not producer_task.done():
            producer_task.cancel()
        try:
            await producer_task
        except asyncio.CancelledError:
            pass

    if has_sent_audio and not abort_event.is_set():
        drain_frames = min(total_packets_sent, TTS_PRE_BUFFER_COUNT + 1)
        await _wait_abortable(abort_event, drain_frames * (TTS_FRAME_DURATION_MS / 1000.0))

    await websocket.send_json({"type": "tts", "state": "stop", "session_id": session_id})


@router.websocket("/datalogger-host/v1/")
async def datalogger_host_ws_endpoint(websocket: WebSocket) -> None:
    """Server-side WebSocket communication layer for ESP32 audio streaming."""
    await websocket.accept()
    session_id = str(uuid.uuid4())
    raw_device_id = websocket.headers.get("device-id") or websocket.query_params.get("device-id")
    device_id = normalize_device_id(raw_device_id)
    memory_key = device_id or session_id
    logger.info(
        "ESP32 connected: session=%s device=%s memory_key=%s",
        session_id,
        device_id or "unknown",
        memory_key,
    )

    sample_rate_in = 16000
    frame_duration_ms = 60
    idle_timeout_ms = DEFAULT_IDLE_TIMEOUT_MS

    decoder = OpusDecoder(sample_rate=sample_rate_in)
    segmenter = DataloggerHostVADSegmenter()
    utterance_queue: asyncio.Queue[tuple[int, bytes]] = asyncio.Queue()
    turn_ctrl = TurnController()

    async def _on_stm32_recovery(msg: str) -> None:
        session_registry.emit(
            "stm32",
            f"Cảnh báo STM32 recovery: {msg}",
            level="warning",
            session_id=session_id,
            device_id=device_id or "unknown",
        )

    async def _on_stm32_proposal_result(result: dict[str, object]) -> None:
        ch_id = result.get("channel_id")
        accepted = bool(result.get("accepted"))
        msg = str(result.get("message") or ("ACCEPTED" if accepted else "REJECTED"))
        level = "info" if accepted else "warning"
        status_text = "được chấp nhận" if accepted else "bị từ chối/hết hạn"
        session_registry.emit(
            "stm32",
            f"STM32 0x93 đề xuất cấu hình CH{ch_id} {status_text} ({msg})",
            level=level,
            session_id=session_id,
            device_id=device_id or "unknown",
            data=dict(result),
        )

    mcp_client = DeviceMCPClient(
        session_id=session_id,
        send_json=websocket.send_json,
        on_stm32_recovery=_on_stm32_recovery,
        on_stm32_proposal_result=_on_stm32_proposal_result,
    )
    client_ip = websocket.client.host if websocket.client else "unknown"
    active_session = ActiveSession(
        session_id=session_id,
        device_id=device_id or "unknown",
        memory_key=memory_key,
        client_ip=client_ip,
        mcp_client=mcp_client,
    )
    session_registry.register(active_session)
    session_registry.emit(
        "device",
        f"ESP32 kết nối ({device_id or 'unknown'} @ {client_ip})",
        session_id=session_id,
        device_id=device_id or "unknown",
    )
    discovery_task: asyncio.Task[None] | None = None

    async def _run_mcp_discovery() -> None:
        try:
            tools = await mcp_client.discover_tools(with_user_tools=False)
            active_session.touch()
            session_registry.emit(
                "mcp",
                f"Khám phá {len(tools)} MCP tools từ ESP32",
                session_id=session_id,
                device_id=device_id or "unknown",
                data={"tools": [t.original_name for t in tools]},
            )
        except asyncio.CancelledError:
            raise
        except MCPCallError as exc:
            logger.warning("Session %s | MCP discovery failed: %s", session_id, exc)
            session_registry.emit(
                "mcp",
                f"MCP discovery thất bại: {exc}",
                level="warning",
                session_id=session_id,
                device_id=device_id or "unknown",
            )
        except Exception as exc:
            logger.error("Session %s | Unexpected MCP discovery error: %s", session_id, exc)

    is_listening = False
    listen_mode = "auto"
    manual_buffer = bytearray()
    idle_silence_ms = 0
    processing_count = 0
    tts_enabled = DEFAULT_TTS_ENABLED

    async def stop_listening_from_server(reason: str) -> None:
        """Return server listening state to idle and notify ESP32 to stop mic."""
        nonlocal is_listening, idle_silence_ms
        is_listening = False
        active_session.is_listening = False
        idle_silence_ms = 0
        segmenter.reset_audio_states()
        await websocket.send_json(
            {
                "type": "listen",
                "state": "stop",
                "reason": reason,
                "session_id": session_id,
            }
        )

    async def _run_chat_with_mcp(turn_id: int, text: str, spoken: bool) -> tuple[str, int]:
        token = voice_output.set(spoken)
        try:
            return await _chat_after_discovery(turn_id, text)
        finally:
            voice_output.reset(token)

    async def _chat_after_discovery(turn_id: int, text: str) -> tuple[str, int]:
        if discovery_task is not None and not discovery_task.done():
            try:
                await asyncio.wait_for(asyncio.shield(discovery_task), timeout=5.0)
            except (asyncio.TimeoutError, Exception):
                pass

        if mcp_client.tools or mcp_client.stm32_degraded or mcp_client.has_unseen_proposal_result:
            return await chat_with_memory(
                memory_key,
                text,
                mcp_client=mcp_client,
            )

        logger.warning(
            "Session %s | No MCP tools available for turn=%d (discovery_task_done=%s)",
            session_id,
            turn_id,
            discovery_task.done() if discovery_task is not None else "none",
        )
        return await chat_with_memory(memory_key, text)

    async def stt_worker() -> None:
        """Process completed utterances asynchronously so WebSocket receive never blocks."""
        nonlocal processing_count, idle_silence_ms
        while True:
            turn_id, utterance_pcm = await utterance_queue.get()
            cancel_event = turn_ctrl.get_cancel_event(turn_id)
            try:
                if not turn_ctrl.is_current(turn_id):
                    logger.info(
                        "Session %s | Skipping stale utterance before STT (turn=%d, current=%d)",
                        session_id,
                        turn_id,
                        turn_ctrl.current_turn_id,
                    )
                    continue

                duration_s = len(utterance_pcm) / (sample_rate_in * 2)
                t0 = time.perf_counter()
                text = await transcribe_pcm16(utterance_pcm, sample_rate=sample_rate_in)
                elapsed = time.perf_counter() - t0
                logger.info(
                    "Session %s | turn=%d | %.2fs audio | STT %.2fs | text=%r",
                    session_id,
                    turn_id,
                    duration_s,
                    elapsed,
                    text,
                )

                if not turn_ctrl.is_current(turn_id):
                    logger.info(
                        "Session %s | Discarding stale STT result (turn=%d, current=%d)",
                        session_id,
                        turn_id,
                        turn_ctrl.current_turn_id,
                    )
                    continue

                if text:
                    active_session.last_stt = text
                    active_session.touch()
                    session_registry.emit(
                        "voice",
                        f"STT: {text}",
                        session_id=session_id,
                        device_id=device_id or "unknown",
                    )
                    await websocket.send_json(
                        {
                            "type": "stt",
                            "text": text,
                            "session_id": session_id,
                        }
                    )

                    reply, history_len = await _run_chat_with_mcp(turn_id, text, True)
                    active_session.last_metrics = last_metrics.get() or {}
                    active_session.last_reply = reply
                    active_session.turn_count += 1
                    active_session.touch()
                    session_registry.emit(
                        "voice",
                        f"AI: {reply}",
                        session_id=session_id,
                        device_id=device_id or "unknown",
                    )
                    logger.info(
                        "Session %s | turn=%d | LLM reply (memory=%s, history=%d): %r",
                        session_id,
                        turn_id,
                        memory_key,
                        history_len,
                        reply,
                    )

                    if not turn_ctrl.is_current(turn_id):
                        logger.info(
                            "Session %s | Discarding stale LLM reply before TTS (turn=%d, current=%d)",
                            session_id,
                            turn_id,
                            turn_ctrl.current_turn_id,
                        )
                        continue

                    await stream_reply_as_tts_sentences(
                        websocket=websocket,
                        session_id=session_id,
                        reply=reply,
                        tts_enabled=tts_enabled,
                        abort_event=cancel_event,
                    )
                else:
                    await websocket.send_json(
                        {"type": "stt", "text": "", "session_id": session_id}
                    )
            except Exception as e:
                err_msg = f"{type(e).__name__}: {e}" if str(e) else type(e).__name__
                logger.error("STT/LLM error in session %s (turn=%d): %s", session_id, turn_id, err_msg)
                session_registry.emit(
                    "voice",
                    f"Lỗi STT/LLM: {err_msg}",
                    level="error",
                    session_id=session_id,
                    device_id=device_id or "unknown",
                )
                if turn_ctrl.is_current(turn_id):
                    try:
                        await websocket.send_json(
                            {"type": "error", "message": err_msg, "session_id": session_id}
                        )
                    except Exception:
                        pass
            finally:
                turn_ctrl.cleanup(turn_id)
                processing_count = max(0, processing_count - 1)
                idle_silence_ms = 0
                utterance_queue.task_done()

    worker_task = asyncio.create_task(stt_worker())
    text_tasks: set[asyncio.Task[None]] = set()

    async def _handle_text_turn(turn_id: int, text: str, reply_tts: bool) -> None:
        cancel_event = turn_ctrl.get_cancel_event(turn_id)
        try:
            active_session.last_stt = text
            active_session.touch()
            session_registry.emit(
                "voice",
                f"Text: {text}",
                session_id=session_id,
                device_id=device_id or "unknown",
            )
            reply, history_len = await _run_chat_with_mcp(turn_id, text, reply_tts)
            active_session.last_metrics = last_metrics.get() or {}
            active_session.last_reply = reply
            active_session.turn_count += 1
            active_session.touch()
            session_registry.emit(
                "voice",
                f"AI: {reply}",
                session_id=session_id,
                device_id=device_id or "unknown",
            )

            logger.info(
                "Session %s | text turn=%d | LLM reply (memory=%s, history=%d): %r",
                session_id,
                turn_id,
                memory_key,
                history_len,
                reply,
            )

            if not turn_ctrl.is_current(turn_id):
                return

            await stream_reply_as_tts_sentences(
                websocket=websocket,
                session_id=session_id,
                reply=reply,
                tts_enabled=reply_tts,
                abort_event=cancel_event,
            )
        except Exception as e:
            err_msg = f"{type(e).__name__}: {e}" if str(e) else type(e).__name__
            logger.error("Text chat error in session %s (turn=%d): %s", session_id, turn_id, err_msg)
            session_registry.emit(
                "voice",
                f"Lỗi Text Chat: {err_msg}",
                level="error",
                session_id=session_id,
                device_id=device_id or "unknown",
            )
            if turn_ctrl.is_current(turn_id):
                try:
                    await websocket.send_json(
                        {"type": "error", "message": err_msg, "session_id": session_id}
                    )
                except Exception:
                    pass
        finally:
            turn_ctrl.cleanup(turn_id)

    try:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                break

            if "text" in message and message["text"] is not None:
                try:
                    data = json.loads(message["text"])
                except json.JSONDecodeError as exc:
                    logger.warning("Session %s | Invalid JSON frame: %s", session_id, exc)
                    await websocket.send_json(
                        {
                            "type": "error",
                            "message": "Invalid JSON payload",
                            "session_id": session_id,
                        }
                    )
                    continue

                if not isinstance(data, dict):
                    logger.warning("Session %s | Non-object JSON frame ignored", session_id)
                    await websocket.send_json(
                        {
                            "type": "error",
                            "message": "JSON payload must be an object",
                            "session_id": session_id,
                        }
                    )
                    continue

                msg_type = data.get("type")

                if msg_type == "hello":
                    client_audio = data.get("audio_params", {})
                    sample_rate_in = int(client_audio.get("sample_rate", 16000))
                    frame_duration_ms = int(client_audio.get("frame_duration", 60))
                    decoder = OpusDecoder(sample_rate=sample_rate_in)

                    await websocket.send_json(
                        {
                            "type": "hello",
                            "version": 1,
                            "transport": "websocket",
                            "session_id": session_id,
                            "audio_params": {
                                "format": "opus",
                                "sample_rate": 24000,
                                "channels": 1,
                                "frame_duration": 60,
                            },
                        }
                    )
                    logger.info("Sent hello ACK to session=%s", session_id)

                    features = data.get("features")
                    if isinstance(features, dict) and features.get("mcp") is True:
                        active_session.mcp_enabled = True
                        if discovery_task is not None and not discovery_task.done():
                            discovery_task.cancel()
                        discovery_task = asyncio.create_task(_run_mcp_discovery())
                        logger.info("Session %s | Started MCP tool discovery", session_id)

                elif msg_type == "mcp":
                    active_session.touch()
                    payload = data.get("payload")
                    if isinstance(payload, dict):
                        await mcp_client.handle_incoming(payload)
                    else:
                        logger.warning("Session %s | Ignoring malformed mcp payload", session_id)

                elif msg_type == "ping":
                    await websocket.send_json(
                        {
                            "type": "pong",
                            "timestamp": int(time.time() * 1000),
                            "session_id": session_id,
                        }
                    )

                elif msg_type == "listen":
                    state = data.get("state")
                    listen_mode = data.get("mode", listen_mode)
                    if state == "start":
                        new_turn = turn_ctrl.bump()
                        segmenter.reset_audio_states()
                        manual_buffer.clear()
                        idle_silence_ms = 0
                        is_listening = True
                        active_session.is_listening = True
                        active_session.touch()
                        logger.info(
                            "Session %s | Listening started (mode=%s, turn=%d)",
                            session_id,
                            listen_mode,
                            new_turn,
                        )
                    elif state == "stop":
                        is_listening = False
                        active_session.is_listening = False
                        idle_silence_ms = 0
                        if listen_mode == "manual" and manual_buffer:
                            processing_count += 1
                            await utterance_queue.put(
                                (turn_ctrl.current_turn_id, bytes(manual_buffer))
                            )
                            manual_buffer.clear()
                        logger.info("Session %s | Listening stopped by client", session_id)
                    elif state == "detect":
                        logger.info("Wake word detected: %r", data.get("text", ""))

                elif msg_type == "abort":
                    new_turn = turn_ctrl.bump()
                    logger.info(
                        "Session %s | Turn aborted by client (next turn=%d)",
                        session_id,
                        new_turn,
                    )

                elif msg_type == "config":
                    if "tts_enabled" in data:
                        tts_enabled = bool(data.get("tts_enabled"))
                        logger.info("Session %s | Updated tts_enabled=%s", session_id, tts_enabled)

                elif msg_type == "text":
                    text_msg = str(data.get("text", "")).strip()
                    if text_msg:
                        reply_tts = bool(data.get("tts_enabled", tts_enabled))
                        tts_enabled = reply_tts
                        is_listening = False
                        active_session.is_listening = False
                        idle_silence_ms = 0
                        segmenter.reset_audio_states()
                        manual_buffer.clear()
                        new_turn = turn_ctrl.bump()
                        logger.info(
                            "Session %s | Text chat (turn=%d, tts=%s): %r",
                            session_id,
                            new_turn,
                            reply_tts,
                            text_msg,
                        )
                        task = asyncio.create_task(_handle_text_turn(new_turn, text_msg, reply_tts))
                        text_tasks.add(task)
                        task.add_done_callback(text_tasks.discard)

            elif "bytes" in message and message["bytes"] is not None and is_listening:
                pcm_frame = decoder.decode_packet(message["bytes"])
                if not pcm_frame:
                    continue
                if listen_mode == "manual":
                    manual_buffer.extend(pcm_frame)
                else:
                    completed = segmenter.process_frame(pcm_frame)
                    if completed:
                        captured_turn = turn_ctrl.current_turn_id
                        processing_count += 1
                        logger.info(
                            "Session %s | Utterance captured (turn=%d) -> stop listening",
                            session_id,
                            captured_turn,
                        )
                        await stop_listening_from_server("utterance_completed")
                        await utterance_queue.put((captured_turn, completed))
                    elif segmenter.is_active or processing_count > 0:
                        idle_silence_ms = 0
                    else:
                        idle_silence_ms += frame_duration_ms
                        if idle_silence_ms >= idle_timeout_ms:
                            logger.info(
                                "Session %s | Long silence (>=%dms) -> stop listening",
                                session_id,
                                idle_timeout_ms,
                            )
                            await stop_listening_from_server("idle_timeout")

    except WebSocketDisconnect:
        logger.info("ESP32 disconnected: session=%s device=%s", session_id, device_id or "unknown")
    finally:
        turn_ctrl.bump()
        mcp_client.close("WebSocket disconnected")
        session_registry.unregister(session_id)
        session_registry.emit(
            "device",
            f"ESP32 ngắt kết nối ({device_id or 'unknown'})",
            session_id=session_id,
            device_id=device_id or "unknown",
        )
        if discovery_task is not None and not discovery_task.done():
            discovery_task.cancel()
            try:
                await discovery_task
            except asyncio.CancelledError:
                pass
        for task in list(text_tasks):
            if not task.done():
                task.cancel()
        for task in list(text_tasks):
            try:
                await task
            except asyncio.CancelledError:
                pass
        worker_task.cancel()
        try:
            await worker_task
        except asyncio.CancelledError:
            pass
