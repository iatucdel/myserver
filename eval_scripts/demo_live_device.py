import asyncio
import json
from pathlib import Path
import sys
from typing import Any

import httpx

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ESP32.mcp_simulator import ESP32MCPSimulator
from ESP32.ws_client import ESP32WSClient


async def main() -> None:
    ws_url = "ws://127.0.0.1:8000/datalogger-host/v1/"
    http_url = "http://127.0.0.1:8000"
    device_id = "28:84:85:90:B1:4C"

    mcp_sim = ESP32MCPSimulator(log=lambda msg: print(msg, flush=True))
    client = ESP32WSClient(ws_url=ws_url, device_id=device_id, enable_mcp=True)
    loop = asyncio.get_running_loop()

    def on_msg(msg: dict[str, Any]) -> None:
        if msg.get("type") == "mcp":
            payload = msg.get("payload")
            if isinstance(payload, dict):
                resp = mcp_sim.handle_request(payload)
                if resp is not None:
                    loop.create_task(client.send_mcp_payload(resp))

    ack = await client.connect()
    sid = ack["session_id"]
    print(f"[DEMO] Connected WS device={device_id} session_id={sid}", flush=True)
    recv_task = asyncio.create_task(client.receive_loop(on_msg))

    try:
        # Wait for MCP discovery to complete on server
        async with httpx.AsyncClient(base_url=http_url, timeout=30.0) as http:
            live_sid = None
            for _ in range(40):
                resp = await http.get("/api/devices")
                devs = resp.json().get("devices", [])
                for d in devs:
                    if d.get("session_id") == sid and d.get("mcp_ready") and d.get("tool_count", 0) >= 14:
                        live_sid = sid
                        break
                if live_sid:
                    break
                await asyncio.sleep(0.15)

            if not live_sid:
                raise RuntimeError("Timed out waiting for MCP discovery on server")

            await http.delete("/api/history/web-console")

            demo_prompts = [
                "Nhiệt độ hiện tại là bao nhiêu?",
                "Hãy bật kênh 1 lên để đo nhiệt độ. Scale của kênh này là 100, đơn vị là độ C, và chu kỳ lấy mẫu là 500 ms.",
                "Tắt kênh 18 giúp tôi.",
            ]
            for p in demo_prompts:
                chat_resp = await http.post(
                    "/api/chat",
                    json={"session_id": "web-console", "message": p, "device_session_id": live_sid},
                )
                print(f"[DEMO CHAT] {p} -> status={chat_resp.status_code}", flush=True)
                await asyncio.sleep(0.4)

        # Simulate pressing ENTER on STM32 LCD so 0x93 ACCEPTED event appears in SSE log
        proposal_payload = mcp_sim.resolve_pending_proposal(accepted=True)
        if proposal_payload:
            await client.send_mcp_payload(proposal_payload)
            await asyncio.sleep(0.3)

        # Also query stm32_get_channel_config via chat so live config state is reflected
        async with httpx.AsyncClient(base_url=http_url, timeout=30.0) as http:
            await http.post(
                "/api/chat",
                json={
                    "session_id": "web-console",
                    "message": "Các bạn có thể kiểm tra cấu hình hiện tại của kênh 1.",
                    "device_session_id": live_sid,
                },
            )

        print("DEMO_READY", flush=True)
        await recv_task
    finally:
        recv_task.cancel()
        try:
            await recv_task
        except asyncio.CancelledError:
            pass
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
