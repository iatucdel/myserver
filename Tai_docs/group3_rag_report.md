# Kết quả Nhóm 3: Đánh giá Truy xuất Tri thức (Full-Context vs Hybrid RAG & Cổng lọc `_should_use_rag()`)

- **Kho tài liệu `Datalogger_zephyr-`**: 69 chunks từ AI_CHANNEL_CONFIG_GUIDE.md, DATALOGGER_ZEPHYR_MANUAL.md.
- **Tập kiểm thử**: 15 câu hỏi kỹ thuật (`T01..T15`) + 4 câu chào/điều khiển ngắn (`G01..G04`).

## Phạm vi chạy ngày 19/12/2026

Đã lập lại index từ hai file Markdown bằng `gemini-embedding-001`. Ma trận gồm 69 vector 768 chiều, tất cả có chuẩn L2 bằng 1 trong sai số số thực. Mỗi câu đi qua `ask_llm` với lịch sử trống, Full Context trước rồi Hybrid RAG. Thời gian đo từ câu hỏi văn bản đến câu trả lời văn bản, không gồm lập index, STT, TTS hay giao tiếp thiết bị. Phần kiểm tra định tuyến dùng MCP mô phỏng riêng.

- T01–T08 dùng `gemini-3.1-flash-lite-preview`. Sau lỗi HTTP 429 ở T09, T09–T15 dùng `gemini-3.5-flash-lite`. Hai chế độ luôn dùng cùng model trong từng cặp.
- Cả 15 lượt RAG có vector truy vấn. Mỗi lần đo truy xuất riêng và lần gọi LLM tương ứng dùng cùng nội dung, đã đối chiếu [nhật ký](group3_run_trace.jsonl) và [kết quả chi tiết](group3_rag_eval.json). Bộ nhớ đệm truy vấn được xóa trước mỗi lần đo. Thời gian truy xuất đo riêng không cộng thêm vào độ trễ đầu cuối.
- T03 tạo ra chênh lệch duy nhất giữa hai chế độ. Full Context nhận diện ACS712-5B nhưng đề xuất đọc cấu hình thiết bị. RAG nêu rõ `scale_a=1.0` và `offset_b=0.0` áp dụng cho Volt thô, đồng thời phân biệt với hệ số quy đổi sang Ampe chưa có trong firmware.
- Độ trễ trung vị lần lượt là 944,6 ms và 1.313,0 ms. RAG giảm 73,8% độ dài prompt tính theo ký tự nhưng tăng trung bình 574,5 ms. T01 là lượt RAG chậm nhất, mất 6.345,2 ms.
- Khi chấm lại [câu trả lời cũ](archive/pre_rag_20261219_132519/group3_rag_eval.json) theo cùng tiêu chí mới, Full Context đạt 14/15 (37/39 ý), Hybrid RAG đạt 12/15 (34/39 ý). T03, T06 và T15 của RAG chuyển từ trượt sang đạt. Ở T15, câu cũ dùng cụm “rồi chia cho”, nên Regex vẫn bỏ sót một công thức đúng. Không thể quy toàn bộ chênh lệch cho thuật toán truy xuất.
- Đây là một lượt đo trên 15 câu đã dùng để phát triển hệ thống. Regex chỉ kiểm tra các mẫu đã định nghĩa. Cần tập câu hỏi độc lập và nhiều lần đo cùng model để kết luận về khả năng tổng quát.

## 1. Bảng tổng hợp so sánh Full-Context vs Hybrid RAG

| Chỉ tiêu đánh giá | Full-Context (`RAG=false`) | Hybrid RAG (`RAG=true`) | Chênh lệch / Nhận xét |
|---|---:|---:|---|
| Số câu trả lời đúng đủ ý (`passed`) | **14/15** (37/39 ý) | **15/15** (39/39 ý) | Chấm tự động theo 39 nhóm Regex |
| Độ trễ phản hồi trung bình (ms) | **1300.9 ms** | **1875.4 ms** | Đo riêng truy xuất trung bình 423,4 ms |
| Độ trễ Min / Max / P95 (ms) | 664.7 / 4408.7 / 3151.6 | 1119.5 / 6345.2 / 4094.1 | Phân bố độ trễ end-to-end |
| Kích thước ngữ cảnh Prompt trung bình | **34,349 ký tự** | **9,015 ký tự** | Giảm **73.8%** dung lượng prompt nạp vào LLM |
| Điểm tương đồng Top-1 (`S_hybrid`) | — | **0.8739** (min 0.6821, max 0.9325) | Điểm cơ sở 75% vector, 25% từ khóa, sau đó cộng ưu tiên theo truy vấn |

## 2. Kết quả cổng lọc thông minh `_should_use_rag()`

- **Nhóm câu ngắn / điều khiển thiết bị (`G01..G04`)**: Bỏ qua RAG **4/4** (tiết kiệm 100% chi phí & độ trễ gọi Embedding API).
- **Nhóm câu kỹ thuật (`T01..T15`)**: Chuyển vào RAG **15/15**.

| ID | Loại câu | Câu hỏi | Kỳ vọng RAG | Kết quả cổng lọc | Thời gian (ms) |
|---|---|---|---|---|---:|
| G01 | short_or_control | Xin chào | `False` | `False` (PASS) | 9.11 |
| G02 | short_or_control | Hãy tăng độ sáng màn hình. | `False` | `False` (PASS) | 0.03 |
| G03 | short_or_control | Tăng âm lượng lên 80 | `False` | `False` (PASS) | 0.01 |
| G04 | short_or_control | Nhiệt độ hiện tại là bao nhiêu? | `False` | `False` (PASS) | 0.01 |
| T01 | technical | Tôi đang có một cảm biến analog và tôi cần một chân để kết nối với STM32, hãy chỉ tôi kết nối. | `True` | `True` (PASS) | 0.01 |
| T02 | technical | Kênh 1 dùng cảm biến gì, nối chân nào và hệ số hiệu chuẩn mặc định là bao nhiêu? | `True` | `True` (PASS) | 0.0 |
| T03 | technical | Kênh 4 dùng cảm biến gì và hệ số hiệu chuẩn mặc định là bao nhiêu? | `True` | `True` (PASS) | 0.01 |
| T04 | technical | Kênh 7 và kênh 8 có xung đột chân phần cứng không, và mã lỗi là gì nếu bật cả hai? | `True` | `True` (PASS) | 0.0 |
| T05 | technical | Bộ ADC trên trạm STM32F407 có độ phân giải bao nhiêu bit và điện áp tối đa tại chân là bao nhiêu? | `True` | `True` (PASS) | 0.0 |
| T06 | technical | Các kênh ngõ ra số gồm những kênh nào và kênh 14 điều khiển thiết bị gì? | `True` | `True` (PASS) | 7.49 |
| T07 | technical | Kênh 15 giao tiếp chuẩn gì, tốc độ baud bao nhiêu và bắt buộc dùng calib_type nào? | `True` | `True` (PASS) | 0.02 |
| T08 | technical | Kênh 16 RS232 và kênh 17 I2C hiện đã có driver chưa, nếu bật sẽ gặp mã lỗi nào? | `True` | `True` (PASS) | 0.01 |
| T09 | technical | Kênh 18 dùng ngoại vi nào, nối chân nào và tại sao không được bật hay cấu hình kênh này? | `True` | `True` (PASS) | 0.01 |
| T10 | technical | Tại sao không thể đặt ngưỡng cảnh báo dưới alarm_low bằng 0.0 và mã lỗi khi vượt ngưỡng là gì? | `True` | `True` (PASS) | 0.01 |
| T11 | technical | Cơ chế cấu hình đề xuất 0x13 chờ người dùng xác nhận tối đa bao lâu và khi bấm từ chối hoặc quá giờ trả mã lỗi nào? | `True` | `True` (PASS) | 0.01 |
| T12 | technical | Cơ chế lưu trữ Flash Sector 11 của Datalogger Zephyr có địa chỉ cơ sở, dung lượng và kích thước mỗi slot là bao nhiêu? | `True` | `True` (PASS) | 0.01 |
| T13 | technical | Bàn phím 16 nút của trạm giao tiếp qua IC và bus nào? Nếu nhập sai mã PIN 3 lần liên tiếp thì điều gì xảy ra? | `True` | `True` (PASS) | 0.01 |
| T14 | technical | Mã lỗi 0x1001 và 0x3002 trên Datalogger Zephyr có ý nghĩa gì? | `True` | `True` (PASS) | 0.0 |
| T15 | technical | Chế độ đếm xung PULSE_COUNTER trên kênh 8 và 9 hiện có đếm xung thật không? Công thức hiệu chuẩn 2 điểm tính scale_a là gì? | `True` | `True` (PASS) | 0.01 |

## 3. Chi tiết từng câu hỏi kỹ thuật (`T01..T15`)

| ID | Top-1 `S_hybrid` | Search (ms) | Full-Ctx (đúng / ms) | Hybrid RAG (đúng / ms) | Nguồn Top-1 trích xuất |
|---|---:|---:|---|---|---|
| T01 | 0.8787 | 835.4 | PASS (2/2, 2612.8ms) | PASS (2/2, 6345.2ms) | `DATALOGGER_ZEPHYR_MANUAL.md` — Tài liệu Kỹ thuật & Hướng dẫn Vận hành — Trạm Datalogger Zephyr ( |
| T02 | 0.9267 | 504.7 | PASS (3/3, 1111.5ms) | PASS (3/3, 1548.1ms) | `AI_CHANNEL_CONFIG_GUIDE.md` — AI Channel Configuration Guide — Datalogger STM32F407 (BKIT) > 4. |
| T03 | 0.9235 | 398.4 | FAIL (1/3, 1139.7ms) | PASS (3/3, 1906.6ms) | `AI_CHANNEL_CONFIG_GUIDE.md` — AI Channel Configuration Guide — Datalogger STM32F407 (BKIT) > 4. |
| T04 | 0.9285 | 390.5 | PASS (2/2, 664.7ms) | PASS (2/2, 2485.0ms) | `AI_CHANNEL_CONFIG_GUIDE.md` — AI Channel Configuration Guide — Datalogger STM32F407 (BKIT) > 4. |
| T05 | 0.7299 | 364.8 | PASS (2/2, 4408.7ms) | PASS (2/2, 1515.9ms) | `AI_CHANNEL_CONFIG_GUIDE.md` — AI Channel Configuration Guide — Datalogger STM32F407 (BKIT) > 4. |
| T06 | 0.9159 | 398.9 | PASS (4/4, 934.7ms) | PASS (4/4, 1119.5ms) | `AI_CHANNEL_CONFIG_GUIDE.md` — AI Channel Configuration Guide — Datalogger STM32F407 (BKIT) > 4. |
| T07 | 0.9312 | 389.3 | PASS (3/3, 898.1ms) | PASS (3/3, 1313.0ms) | `AI_CHANNEL_CONFIG_GUIDE.md` — AI Channel Configuration Guide — Datalogger STM32F407 (BKIT) > 4. |
| T08 | 0.9325 | 375.5 | PASS (2/2, 974.2ms) | PASS (2/2, 1184.2ms) | `AI_CHANNEL_CONFIG_GUIDE.md` — AI Channel Configuration Guide — Datalogger STM32F407 (BKIT) > 4. |
| T09 | 0.9298 | 397.6 | PASS (3/3, 1117.5ms) | PASS (3/3, 1307.7ms) | `AI_CHANNEL_CONFIG_GUIDE.md` — AI Channel Configuration Guide — Datalogger STM32F407 (BKIT) > 4. |
| T10 | 0.8228 | 409.3 | PASS (2/2, 893.8ms) | PASS (2/2, 1224.8ms) | `AI_CHANNEL_CONFIG_GUIDE.md` — AI Channel Configuration Guide — Datalogger STM32F407 (BKIT) > 6. |
| T11 | 0.8954 | 385.7 | PASS (3/3, 929.7ms) | PASS (3/3, 1209.4ms) | `AI_CHANNEL_CONFIG_GUIDE.md` — AI Channel Configuration Guide — Datalogger STM32F407 (BKIT) > 7. |
| T12 | 0.8016 | 366.8 | PASS (3/3, 944.6ms) | PASS (3/3, 1246.4ms) | `DATALOGGER_ZEPHYR_MANUAL.md` — Tài liệu Kỹ thuật & Hướng dẫn Vận hành — Trạm Datalogger Zephyr ( |
| T13 | 0.6821 | 377.4 | PASS (3/3, 867.1ms) | PASS (3/3, 1167.3ms) | `DATALOGGER_ZEPHYR_MANUAL.md` — Tài liệu Kỹ thuật & Hướng dẫn Vận hành — Trạm Datalogger Zephyr ( |
| T14 | 0.9049 | 369.5 | PASS (2/2, 1088.7ms) | PASS (2/2, 1428.0ms) | `DATALOGGER_ZEPHYR_MANUAL.md` — Tài liệu Kỹ thuật & Hướng dẫn Vận hành — Trạm Datalogger Zephyr ( |
| T15 | 0.9053 | 386.5 | PASS (2/2, 927.9ms) | PASS (2/2, 3129.4ms) | `AI_CHANNEL_CONFIG_GUIDE.md` — AI Channel Configuration Guide — Datalogger STM32F407 (BKIT) > 4. |