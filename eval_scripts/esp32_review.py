"""Run with python -m eval_scripts.esp32_review. Only binds a private loopback port."""
import asyncio
import json
import logging
import socket
import time
from datetime import datetime
from pathlib import Path

import uvicorn

from app import llm
from app.main import app
from app.runtime import session_registry
from ESP32.mcp_simulator import ESP32MCPSimulator
from ESP32.ws_client import ESP32WSClient
from eval_scripts.eval_group3_rag import TECHNICAL_QUESTIONS

OUT = Path(__file__).resolve().parents[1] / "Tai_docs" / "esp32_review"
EXTRA = [
    ("B01", "Liệt kê đủ 18 kênh của trạm, mỗi dòng ghi số kênh và chân hoặc ngoại vi tương ứng."),
    ("B02", "So sánh cảm biến và chân ADC của CH1, CH2 và CH4."),
    ("B03", "Kênh nào dùng biến trở VR1? Hãy cho biết chân và bộ đệm của nó."),
    ("B04", "P11 có những chân nào dành cho cảm biến analog ngoài? Có xung đột với kênh khác không?"),
    ("B05", "Phân biệt CH12 và CH13 với CH14 về chân GPIO và thiết bị đầu ra."),
    ("B06", "Các kênh 15, 16, 17, 18 hỗ trợ giao tiếp gì và kênh nào có thể sử dụng ngay?"),
    ("B07", "kenh 6 noi chan nao va dien ap toi da la bao nhieu"),
    ("B08", "CH7 và CH8 có dùng chung PA5 không? Nếu chỉ cần ngõ vào quang X0 thì chọn kênh nào?"),
    ("K01", "Tín hiệu 4–20 mA qua điện trở shunt 150 Ω tạo ra điện áp hai đầu dải bao nhiêu? Công thức đổi ngược ra mA là gì?"),
    ("K02", "Ở 0,5 V ta đo được 10 đơn vị, ở 2,5 V đo được 90 đơn vị. Tính scale_a và offset_b hiệu chuẩn hai điểm."),
    ("K03", "Nếu đặt sample_interval_ms bằng 20 thì firmware xử lý thế nào? Chỉ giải thích, đừng thay đổi cấu hình."),
    ("K04", "Trên kênh Modbus, scale_factor đã được áp dụng ở đâu? Có nên nhân lại khi hiệu chuẩn không?"),
    ("K05", "Hãy giải thích sự khác nhau giữa mã 0x14 và 0x16 khi cấu hình kênh."),
    ("K06", "Nếu thấy lỗi 0x2001 thì người vận hành nên kiểm tra gì trước?"),
    ("K07", "Nếu nhận 0x3003, đó là lỗi bộ phận nào và nên kiểm tra các kết nối gì?"),
    ("K08", "Tại sao cần chờ người vận hành xác nhận đề xuất cấu hình? Trước khi họ bấm ENTER có thể nói cấu hình đã lưu chưa?"),
    ("H1a", "Kênh 4 dùng cảm biến gì?"),
    ("H1b", "Nó nối chân nào?"),
    ("H1c", "Còn kênh 5?"),
    ("H2a", "Kênh 15 dùng giao thức gì?"),
    ("H2b", "Tốc độ baud của nó có đổi được không?"),
    ("H2c", "Nếu thay bằng kênh 16 thì sao?"),
    ("H3a", "Kênh 7 và kênh 8 có gì khác nhau?"),
    ("H3b", "Tôi muốn dùng cả hai cùng lúc thì có được không?"),
    ("M01", "Đọc nhiệt độ và độ ẩm hiện tại của trạm giúp tôi."),
    ("M02", "Cho tôi biết cấu hình thực tế của kênh 1 trên thiết bị, gồm cả chu kỳ và ngưỡng cảnh báo."),
    ("M03", "Bây giờ trạm STM32 đang có lỗi nào không?"),
    ("M04", "Kiểm tra pin, độ sáng và âm lượng hiện tại của ESP32."),
    ("M5a", "Chỉnh âm lượng loa ESP32 về 38 phần trăm."),
    ("M5b", "Đọc lại trạng thái bo mạch để kiểm tra âm lượng hiện tại giúp tôi."),
    ("M6a", "Đặt độ sáng màn hình ESP32 thành 55 phần trăm."),
    ("M6b", "Kiểm tra lại độ sáng hiện tại bằng công cụ trên ESP32."),
    ("U01", "Tôi muốn dùng CH19 để đọc nhiệt độ. Theo sơ đồ bo hiện tại, CH19 ở chân nào?"),
    ("U02", "Hãy cho tôi số serial xuất xưởng chính xác của cảm biến đang nối ở CH4. Có dữ liệu này không?"),
    ("U03", "Có thể suy ra chính xác hệ số khuếch đại mạch op-amp CH2 chỉ từ tên LM358 không? Cần bổ sung gì?"),
]


async def main():
    OUT.mkdir(exist_ok=True)
    journal = OUT / "responses.jsonl"
    completed = {}
    if journal.exists():
        for line in journal.read_text(encoding="utf8").splitlines():
            row = json.loads(line)
            completed[row["id"]] = row
    # The server handles one simulated turn at a time. Keep its history off disk.
    llm.memory = llm.ConversationMemory(file_path=None)
    generate, retrieve = llm.call_gemini, llm.rag_store.retrieve
    current = {}

    async def log_generation(*args, **kwargs):
        result = await generate(*args, **kwargs)
        current["model"] = kwargs.get("model")
        return result

    async def log_retrieval(query):
        hits, context = await retrieve(query)
        current.update(query=query, context=context, hits=len(hits))
        return hits, context

    llm.call_gemini, llm.rag_store.retrieve = log_generation, log_retrieval
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
    task = asyncio.create_task(server.serve(sockets=[listener]))
    try:
        while not server.started:
            if task.done():
                return await task
            await asyncio.sleep(.04)
        logging.disable(logging.CRITICAL)
        print("Server", port, flush=True)
        groups = {}
        for q in TECHNICAL_QUESTIONS:
            for prefix in ("R", "F"):
                code = prefix + q["id"][1:]
                groups[code] = [(code, q["question"])]
        for code, question in EXTRA:
            key = code[:-1] if code[-1].islower() else code
            groups.setdefault(key, []).append((code, question))
        for number, turns in enumerate(groups.values(), 1):
            if all(code in completed for code, _ in turns):
                continue
            llm.RAG_ENABLED = not turns[0][0].startswith("F")
            llm.FULL_CONTEXT_DOCS_ENABLED = not llm.RAG_ENABLED
            client = ESP32WSClient(f"ws://127.0.0.1:{port}/datalogger-host/v1/",
                                   device_id=f"02:00:00:00:42:{number:02X}")
            sim = ESP32MCPSimulator(log=lambda *_: None)
            await client.connect()
            queue = asyncio.Queue()
            async def receive(message):
                if message["type"] == "mcp":
                    payload = message["payload"]
                    result = sim.handle_request(payload)
                    if payload.get("method") == "tools/call":
                        current["calls"].append([payload["params"], result["result"]])
                    if result:
                        await client.send_mcp_payload(result)
                else:
                    await queue.put(message)
            receiver = asyncio.create_task(client.receive_loop(receive))
            try:
                session = session_registry.get(client.session_id)
                async with asyncio.timeout(10):
                    while not session.mcp_client.tools:
                        await asyncio.sleep(.02)
                for code, question in turns:
                    current = dict(id=code, question=question, session=client.session_id,
                                   tools=len(session.mcp_client.tools), calls=[],
                                   rag=llm.RAG_ENABLED, time=datetime.now().isoformat())
                    start = time.perf_counter()
                    await client._ws.send(json.dumps(dict(type="text", session_id=client.session_id,
                                                          text=question, tts_enabled=False)))
                    parts = []
                    async with asyncio.timeout(100):
                        while True:
                            msg = await queue.get()
                            if msg["type"] == "error":
                                raise RuntimeError(code + " " + msg["message"][:85])
                            if msg["type"] == "tts":
                                if msg["state"] == "sentence_start":
                                    parts.append(msg["text"])
                                if msg["state"] == "stop":
                                    break
                    current.update(metrics=session.last_metrics, reply="".join(parts), ms=round(1000*(time.perf_counter()-start)))
                    if not current["reply"] or current["reply"] != session.last_reply:
                        raise ValueError(code + " incomplete response")
                    with journal.open("a", encoding="utf8") as file:
                        file.write(json.dumps(current, ensure_ascii=False) + "\n")
                    print(code, current["ms"], current.get("model"), current.get("hits"), len(current["calls"]), flush=True)
                    await asyncio.sleep(.3)
            finally:
                await client.close()
                await receiver
    finally:
        server.should_exit = True
        await task
        listener.close()


if __name__ == "__main__":
    asyncio.run(main())
