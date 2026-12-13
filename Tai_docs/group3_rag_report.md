# Kết quả Nhóm 3: Đánh giá Truy xuất Tri thức (Full-Context vs Hybrid RAG & Cổng lọc `_should_use_rag()`)

- **Kho tài liệu `Datalogger_zephyr-`**: 46 chunks từ AI_CHANNEL_CONFIG_GUIDE.md, DATALOGGER_ZEPHYR_MANUAL.md.
- **Tập kiểm thử**: 15 câu hỏi kỹ thuật (`T01..T15`) + 4 câu chào/điều khiển ngắn (`G01..G04`).

## 1. Bảng tổng hợp so sánh Full-Context vs Hybrid RAG

| Chỉ tiêu đánh giá | Full-Context (`RAG=false`) | Hybrid RAG (`RAG=true`) | Chênh lệch / Nhận xét |
|---|---:|---:|---|
| Số câu trả lời đúng đủ ý (`passed`) | **13/15** (37/39 ý) | **12/15** (34/39 ý) | Độ chính xác thực nghiệm trên tập 15 câu |
| Độ trễ phản hồi trung bình (ms) | **1429.7 ms** | **1593.5 ms** | Gồm 467.5 ms tra cứu Embedding |
| Độ trễ Min / Max / P95 (ms) | 776.1 / 4942.5 / 3267.5 | 1087.4 / 5302.9 / 2855.8 | Phân bố độ trễ end-to-end |
| Kích thước ngữ cảnh Prompt trung bình | **34,259 ký tự** | **8,970 ký tự** | Giảm **73.8%** dung lượng prompt nạp vào LLM |
| Điểm tương đồng Top-1 (`S_hybrid`) | — | **0.6698** (min 0.6055, max 0.7908) | Trọng số 0.75 Dense + 0.25 Lexical |

## 2. Kết quả cổng lọc thông minh `_should_use_rag()`

- **Nhóm câu ngắn / điều khiển thiết bị (`G01..G04`)**: Bỏ qua RAG **4/4** (tiết kiệm 100% chi phí & độ trễ gọi Embedding API).
- **Nhóm câu kỹ thuật (`T01..T15`)**: Chuyển vào RAG **15/15**.

| ID | Loại câu | Câu hỏi | Kỳ vọng RAG | Kết quả cổng lọc | Thời gian (ms) |
|---|---|---|---|---|---:|
| G01 | short_or_control | Xin chào | `False` | `False` (PASS) | 15.22 |
| G02 | short_or_control | Hãy tăng độ sáng màn hình. | `False` | `False` (PASS) | 0.14 |
| G03 | short_or_control | Tăng âm lượng lên 80 | `False` | `False` (PASS) | 0.02 |
| G04 | short_or_control | Nhiệt độ hiện tại là bao nhiêu? | `False` | `False` (PASS) | 0.02 |
| T01 | technical | Tôi đang có một cảm biến analog và tôi cần một chân để kết nối với STM32, hãy chỉ tôi kết nối. | `True` | `True` (PASS) | 0.02 |
| T02 | technical | Kênh 1 dùng cảm biến gì, nối chân nào và hệ số hiệu chuẩn mặc định là bao nhiêu? | `True` | `True` (PASS) | 0.02 |
| T03 | technical | Kênh 4 dùng cảm biến gì và hệ số hiệu chuẩn mặc định là bao nhiêu? | `True` | `True` (PASS) | 0.02 |
| T04 | technical | Kênh 7 và kênh 8 có xung đột chân phần cứng không, và mã lỗi là gì nếu bật cả hai? | `True` | `True` (PASS) | 0.01 |
| T05 | technical | Bộ ADC trên trạm STM32F407 có độ phân giải bao nhiêu bit và điện áp tối đa tại chân là bao nhiêu? | `True` | `True` (PASS) | 0.01 |
| T06 | technical | Các kênh ngõ ra số gồm những kênh nào và kênh 14 điều khiển thiết bị gì? | `True` | `True` (PASS) | 13.6 |
| T07 | technical | Kênh 15 giao tiếp chuẩn gì, tốc độ baud bao nhiêu và bắt buộc dùng calib_type nào? | `True` | `True` (PASS) | 0.11 |
| T08 | technical | Kênh 16 RS232 và kênh 17 I2C hiện đã có driver chưa, nếu bật sẽ gặp mã lỗi nào? | `True` | `True` (PASS) | 0.02 |
| T09 | technical | Kênh 18 dùng ngoại vi nào, nối chân nào và tại sao không được bật hay cấu hình kênh này? | `True` | `True` (PASS) | 0.01 |
| T10 | technical | Tại sao không thể đặt ngưỡng cảnh báo dưới alarm_low bằng 0.0 và mã lỗi khi vượt ngưỡng là gì? | `True` | `True` (PASS) | 0.01 |
| T11 | technical | Cơ chế cấu hình đề xuất 0x13 chờ người dùng xác nhận tối đa bao lâu và khi bấm từ chối hoặc quá giờ trả mã lỗi nào? | `True` | `True` (PASS) | 0.01 |
| T12 | technical | Cơ chế lưu trữ Flash Sector 11 của Datalogger Zephyr có địa chỉ cơ sở, dung lượng và kích thước mỗi slot là bao nhiêu? | `True` | `True` (PASS) | 0.01 |
| T13 | technical | Bàn phím 16 nút của trạm giao tiếp qua IC và bus nào? Nếu nhập sai mã PIN 3 lần liên tiếp thì điều gì xảy ra? | `True` | `True` (PASS) | 0.03 |
| T14 | technical | Mã lỗi 0x1001 và 0x3002 trên Datalogger Zephyr có ý nghĩa gì? | `True` | `True` (PASS) | 0.01 |
| T15 | technical | Chế độ đếm xung PULSE_COUNTER trên kênh 8 và 9 hiện có đếm xung thật không? Công thức hiệu chuẩn 2 điểm tính scale_a là gì? | `True` | `True` (PASS) | 0.02 |

## 3. Chi tiết từng câu hỏi kỹ thuật (`T01..T15`)

| ID | Top-1 `S_hybrid` | Search (ms) | Full-Ctx (đúng / ms) | Hybrid RAG (đúng / ms) | Nguồn Top-1 trích xuất |
|---|---:|---:|---|---|---|
| T01 | 0.6703 | 1531.8 | PASS (2/2, 2549.7ms) | PASS (2/2, 1807.1ms) | `AI_CHANNEL_CONFIG_GUIDE.md` — AI Channel Configuration Guide — Datalogger STM32F407 (BKIT) > 0. |
| T02 | 0.6786 | 375.2 | PASS (3/3, 1985.6ms) | PASS (3/3, 1369.6ms) | `AI_CHANNEL_CONFIG_GUIDE.md` — AI Channel Configuration Guide — Datalogger STM32F407 (BKIT) > 5. |
| T03 | 0.6953 | 392.1 | FAIL (2/3, 1168.9ms) | FAIL (0/3, 1348.6ms) | `AI_CHANNEL_CONFIG_GUIDE.md` — AI Channel Configuration Guide — Datalogger STM32F407 (BKIT) > 5. |
| T04 | 0.6680 | 411.8 | PASS (2/2, 957.1ms) | PASS (2/2, 1110.7ms) | `AI_CHANNEL_CONFIG_GUIDE.md` — AI Channel Configuration Guide — Datalogger STM32F407 (BKIT) > 7. |
| T05 | 0.6817 | 362.7 | PASS (2/2, 776.1ms) | PASS (2/2, 1087.4ms) | `AI_CHANNEL_CONFIG_GUIDE.md` — AI Channel Configuration Guide — Datalogger STM32F407 (BKIT) > 4. |
| T06 | 0.6055 | 382.4 | PASS (4/4, 938.5ms) | FAIL (3/4, 1325.1ms) | `DATALOGGER_ZEPHYR_MANUAL.md` — Tài liệu Kỹ thuật & Hướng dẫn Vận hành — Trạm Datalogger Zephyr ( |
| T07 | 0.6415 | 390.7 | PASS (3/3, 876.7ms) | PASS (3/3, 1576.8ms) | `AI_CHANNEL_CONFIG_GUIDE.md` — AI Channel Configuration Guide — Datalogger STM32F407 (BKIT) > 5. |
| T08 | 0.6950 | 406.9 | PASS (2/2, 1077.7ms) | PASS (2/2, 1620.4ms) | `AI_CHANNEL_CONFIG_GUIDE.md` — AI Channel Configuration Guide — Datalogger STM32F407 (BKIT) > 4. |
| T09 | 0.6468 | 404.3 | PASS (3/3, 959.8ms) | PASS (3/3, 1199.9ms) | `DATALOGGER_ZEPHYR_MANUAL.md` — Tài liệu Kỹ thuật & Hướng dẫn Vận hành — Trạm Datalogger Zephyr ( |
| T10 | 0.6992 | 388.2 | PASS (2/2, 1150.3ms) | PASS (2/2, 1261.7ms) | `AI_CHANNEL_CONFIG_GUIDE.md` — AI Channel Configuration Guide — Datalogger STM32F407 (BKIT) > 6. |
| T11 | 0.6384 | 413.7 | PASS (3/3, 911.4ms) | PASS (3/3, 1177.1ms) | `AI_CHANNEL_CONFIG_GUIDE.md` — AI Channel Configuration Guide — Datalogger STM32F407 (BKIT) > 7. |
| T12 | 0.7908 | 389.7 | PASS (3/3, 1002.8ms) | PASS (3/3, 1203.3ms) | `DATALOGGER_ZEPHYR_MANUAL.md` — Tài liệu Kỹ thuật & Hướng dẫn Vận hành — Trạm Datalogger Zephyr ( |
| T13 | 0.6583 | 388.7 | PASS (3/3, 981.5ms) | PASS (3/3, 1098.3ms) | `DATALOGGER_ZEPHYR_MANUAL.md` — Tài liệu Kỹ thuật & Hướng dẫn Vận hành — Trạm Datalogger Zephyr ( |
| T14 | 0.6568 | 367.7 | PASS (2/2, 1166.4ms) | PASS (2/2, 1414.3ms) | `DATALOGGER_ZEPHYR_MANUAL.md` — Tài liệu Kỹ thuật & Hướng dẫn Vận hành — Trạm Datalogger Zephyr ( |
| T15 | 0.6214 | 406.8 | FAIL (1/2, 4942.5ms) | FAIL (1/2, 5302.9ms) | `AI_CHANNEL_CONFIG_GUIDE.md` — AI Channel Configuration Guide — Datalogger STM32F407 (BKIT) > 0. |