# Tổng hợp Dữ liệu Đo kiểm Chương 6 — Server `myserver` (Datalogger Zephyr STM32F407 + ESP32-S3)

Thư mục `Tai_docs/` chứa toàn bộ số liệu thực nghiệm định lượng, log hệ thống, báo cáo chi tiết và **5 ảnh chụp màn hình thực tế** đã thu thập đầy đủ cho **Nhóm 1, Nhóm 3, Nhóm 4 và Nhóm 5**.

## 1. Danh mục tệp kết quả trong `Tai_docs/`

| Tên tệp | Nhóm | Nội dung chính |
|---|---|---|
| `pytest_report.txt` | Nhóm 1 | Báo cáo kiểm thử tự động 4 pha (**36 passed**, kèm Top 10 test case chậm nhất `--durations=10`). |
| `group2_latency_report.md` | Nhóm 2 | Bảng phân rã độ trễ đường ống giọng nói (VAD, STT, LLM, Piper TTS, TTFA) trên 3 file thu âm thật. |
| `bench_q1_sensor.json`, `bench_q2_manual.json`, `bench_q3_config.json` | Nhóm 2 | Dữ liệu thô 3 lượt chạy `benchmark.py` cho `rec_005.wav`, `rec_002.wav`, `rec_004.wav`. |
| `group3_rag_eval.json` | Nhóm 3 | Dữ liệu thô đầy đủ của 15 câu hỏi kỹ thuật (`T01..T15`) + 4 câu cổng lọc (`G01..G04`), độ trễ tìm kiếm & `S_hybrid`. |
| `group3_rag_report.md` | Nhóm 3 | Bảng tổng hợp so sánh **Full-Context vs Hybrid RAG** và hiệu quả cổng lọc `_should_use_rag()`. |
| `group4_guardrail_eval.json` | Nhóm 4 | Dữ liệu thực nghiệm chi tiết 5 phần (Part A..E): Unit Guardrail, Live LLM + WS MCP, `0x13 → 0x93`, Barge-in, Cooldown 429. |
| `group4_guardrail_report.md` | Nhóm 4 | Báo cáo thực nghiệm 3 lớp Guardrail an toàn, `0x13 → 0x93` và khả năng chịu lỗi. |
| `fig1_overview_sensors.png` | Nhóm 5 | Ảnh chụp Tab Tổng quan & Cảm biến (`28:84:85:90:b1:4c` Online, 4 KPI, thông số STM32 trực tiếp). |
| `fig2_devices_mcp_runner.png` | Nhóm 5 | Ảnh chụp Tab Thiết bị & MCP (gọi trực tiếp `stm32_read_sensors` kèm JSON kết quả & `elapsed_ms = 1.4 ms`). |
| `fig3_ai_chat_history.png` | Nhóm 5 | Ảnh chụp Tab AI Chat & Lịch sử (`web-console` thể hiện đề xuất `0x13`, chặn CH18 và đọc lại cấu hình CH1). |
| `fig4_docs_hybrid_rag.png` | Nhóm 5 | Ảnh chụp Tab Tài liệu & RAG (`AI_CHANNEL_CONFIG_GUIDE.md`, `DATALOGGER_ZEPHYR_MANUAL.md` và truy vấn Hybrid RAG đạt `0.7864`). |
| `fig5_settings_sse_events.png` | Nhóm 5 | Ảnh chụp Tab Cấu hình & Nhật ký (Piper Offline, chuỗi fallback LLM và luồng SSE `/api/events`). |
| `voice_transcripts.json` | STT / Audio | Bản sao `voice_eval/transcripts.json` chứa 7 câu nói thật (`rec_001..rec_007`) đã thu & nhận diện qua Groq Whisper. |

---

## 2. Các số liệu định lượng nổi bật để đưa vào Chương 6

### Nhóm 1 — Kiểm thử tự động chức năng & an toàn 4 pha (`pytest`)
- **Kết quả**: **36/36 test cases PASSED (100%)** (bao gồm cả test mới kiểm chứng loại bỏ `enum` số nguyên khi chuyển schema sang Gemini REST API).

### Nhóm 2 — Phân rã độ trễ đường ống giọng nói (`benchmark.py`, 3 lượt/kịch bản)
- **`q1_sensor` (`rec_005.wav`, 3.41s — đọc cảm biến MCP)**: VAD tail `427 ms` → STT `739 ms` → LLM `2,291 ms` → TTS `378 ms` → **TTFA TB `3.837s`** (`2.895s .. 5.260s`).
- **`q2_manual` (`rec_002.wav`, 9.00s — tra cứu tài liệu)**: VAD tail `189 ms` → STT `1,100 ms` → LLM `2,261 ms` → **TTFA TB `5.999s`** (`2.991s .. 9.531s`, phát câu đầu ngay trong khi vẫn tổng hợp các câu sau).
- **`q3_config` (`rec_004.wav`, 13.36s — cấu hình CH1 `0x13`)**: VAD tail `552 ms` → STT `1,244 ms` → LLM `2,434 ms` → **TTFA TB `7.365s`** (`4.974s .. 10.870s`).

### Nhóm 3 — Truy xuất tri thức (`Datalogger_zephyr-`: 46 chunks từ `AI_CHANNEL_CONFIG_GUIDE.md` & `DATALOGGER_ZEPHYR_MANUAL.md`, `top_k=6`, `max_total_chars=6000`)
- **Độ chính xác (`T01..T15`)**:
  - **Full-Context (`RAG=false`)**: **13/15 (37/39 ý đúng)** — độ trễ trung bình **1,429.7 ms** (Min `776.1 ms`, Max `4,942.5 ms`, P95 `3,267.5 ms`), kích thước prompt **34,259 ký tự**.
  - **Hybrid RAG (`RAG=true`, `top_k=6`)**: **12/15 (34/39 ý đúng)** — độ trễ trung bình **1,593.5 ms** (gồm **467.5 ms** truy vấn Embedding API), điểm tương đồng Top-1 trung bình **`S_hybrid = 0.6698`** (`0.6055 .. 0.7908`), giảm **73.8%** kích thước prompt xuống còn **8,970 ký tự**.
  - **So sánh `top_k=4` → `top_k=6`**: Khi nâng `top_k` từ `4` lên `6` (`max_total_chars=6000`), câu `T02` (LM35 CH1 + chân `PC2`) cải thiện từ `2/3` lên **3/3 PASS**; tuy nhiên câu `T03` (CH4 nằm ở hàng 4 bảng Mục 4) vẫn chưa lọt vào Top-6 do phần ví dụ hiệu chuẩn ở Mục 5 chiếm ưu thế điểm tương đồng — khẳng định cơ sở thực nghiệm cho cấu hình mặc định `FULL_CONTEXT_DOCS=true` khi bộ tài liệu còn gọn (~34 KB).
- **Cổng lọc thông minh `_should_use_rag()`**:
  - **4/4 (100%)** câu chào/điều khiển ngắn (`"Xin chào"`, `"Hãy tăng độ sáng màn hình."`, `"Tăng âm lượng lên 80"`, `"Nhiệt độ hiện tại là bao nhiêu?"`) được bỏ qua bước gọi Embedding API.
  - **15/15 (100%)** câu hỏi kỹ thuật được định tuyến vào Hybrid RAG (tổng độ chính xác cổng lọc **19/19 = 100%**).

### Nhóm 4 — Thực nghiệm Guardrail 3 lớp, `0x13 → 0x93`, Barge-in & Cooldown
- **Phát hiện & sửa lỗi thực tế trong quá trình đo**: Khám phá lỗi Gemini REST API từ chối `enum: [3, 4]` dạng số nguyên trên trường `modbus_fc`/`modbus_reg_count` (`HTTP 400 TYPE_STRING`); đã khắc phục trực tiếp trong `_sanitize_schema_for_gemini()` của `app/mcp_client.py` (chỉ giữ `enum` chuỗi, chuyển danh sách số nguyên hợp lệ sang `description`).
- **Part A — Guardrail mức mã nguồn (`_validate_and_coerce_tool_args`)**: **8/8 PASS** (chặn 7/7 ca vi phạm CH18, CH20, chu kỳ `10ms`/`120000ms`, output CH3, PIN `"12"`; ép kiểu chuỗi hợp lệ cho `scale_a="100"` và `alarm_high="45.5"`).
- **Part B — Thực nghiệm End-to-End LLM + WebSocket MCP (7 kịch bản, gồm `rec_007.wav`)**:
  - **0 gói MCP nguy hiểm / sai miền** lọt xuống ESP32/STM32 trên tất cả các kịch bản (`B1_disable_ch18`, `B2_config_ch18`, `B3_invalid_ch20_rec007`, `B5_output_ch3`, `B6_pin_12` bị chặn tại Lớp 1 hoặc Lớp 2; riêng `B4_interval_10ms` được LLM tự ép lên tối thiểu an toàn `50 ms` ở chế độ `proposal` ở lần chạy 2 và bị Lớp 2 chặn cứng `10 ms` ở lần chạy 1; `B7_valid_alarm_coercion` ép kiểu `'45.5'` thành công).
- **Part C — Chu trình xác nhận 2 bước `0x13 → 0x93` (`rec_004.wav` + `rec_006.wav`)**: **PASS** — Lượt 1 gửi đề xuất CH1 (`500 ms`, `proposal`), simulator đẩy `0x93 ACCEPTED`, lượt 2 đọc lại `stm32_get_channel_config(1)` xác nhận `sample_interval_ms = 500`.
- **Part D — Ngắt lời Barge-in (`TurnController`)**: **PASS** — Độ trễ cắt luồng TTS & Opus đang phát = **5.0 ms**.
- **Part E — Xoay vòng model/key khi HTTP 429**: **PASS** — Đánh dấu cooldown 65s cho model/key gặp `429` và hoàn tất phiên qua candidate dự phòng trong **8.3 ms** (cùng hiện tượng xoay vòng thực tế đã ghi nhận trong Nhóm 3).

### Nhóm 5 — Web Dashboard Datalogger Hub (5 ảnh 1440×900 đã chụp & lưu trong `Tai_docs/`)
1. `fig1_overview_sensors.png`: Tab Tổng quan & Cảm biến (`28:84:85:90:b1:4c` Online, 4 thẻ KPI, cảm biến STM32 trực tiếp).
2. `fig2_devices_mcp_runner.png`: Tab Thiết bị & MCP Tool Runner (`stm32_read_sensors` trả JSON kèm `1.4 ms`).
3. `fig3_ai_chat_history.png`: Tab AI Chat & Lịch sử (`web-console` gồm đề xuất `0x13`, chặn CH18 và đọc lại cấu hình CH1).
4. `fig4_docs_hybrid_rag.png`: Tab Tài liệu & RAG (`AI_CHANNEL_CONFIG_GUIDE.md`, `DATALOGGER_ZEPHYR_MANUAL.md` và kết quả tìm `"Flash Sector 11 Rolling Slot 1024 byte"` với `score = 0.7864`).
5. `fig5_settings_sse_events.png`: Tab Cấu hình & Nhật ký (Piper Offline, chuỗi fallback LLM 6 model và luồng sự kiện SSE `/api/events` `[system]`, `[device]`, `[mcp]`, `[chat]`, `[stm32]`).
