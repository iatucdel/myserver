# Kết quả Nhóm 2: Phân rã Độ trễ Đường ống Giọng nói (benchmark.py, 3 lượt/kịch bản)

Cấu hình đo thực tế: **Opus 16kHz/24kHz + Silero VAD CPU + Groq Whisper STT + Gemini LLM (Full-Context + MCP Simulator) + Piper TTS Offline (vi_VN-vais1000-medium)**.

| Kịch bản | Tác vụ | Thời lượng nói | VAD tail wait | STT (Groq) | LLM (+ MCP) | TTS + Opus 24k (tổng) | **TTFA (avg / min / max)** | Toàn chu trình |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| q1_sensor (rec_005.wav) | Đọc cảm biến MCP | 3.41s | 427 ms | 739 ms | 2291 ms | 378 ms | **3.837s** (2.895s / 5.260s) | 10.62s |
| q2_manual (rec_002.wav) | Tra cứu tài liệu | 9.00s | 189 ms | 1100 ms | 2261 ms | 12721 ms | **5.999s** (2.991s / 9.531s) | 65.63s |
| q3_config (rec_004.wav) | Cấu hình CH1 0x13 | 13.36s | 552 ms | 1244 ms | 2434 ms | 4371 ms | **7.365s** (4.974s / 10.870s) | 32.57s |
