# Kiểm tra kiến trúc giai đoạn 1

Ngày 19/12/2026, bộ test cục bộ đạt 94/94. Khi chạy truy xuất ngoại tuyến trên ba tài liệu, 15/15 câu có đủ 39 nhóm mẫu Regex. Phép đo này chỉ kiểm tra nội dung ngữ cảnh. Báo cáo Nhóm 3 trước đây dùng bộ tài liệu khác.

## Kiến trúc

1. WebSocket và HTTP chuyển câu hỏi cùng lịch sử theo thiết bị hoặc phiên vào `ask_llm`. `app/dialogue.py` dựng ngữ cảnh từ tối đa bốn tin nhắn gần nhất của người dùng. Các quy tắc giải quyết một số tham chiếu đến kênh, giao thức, cảm biến và mã lỗi. Khi nhận diện lệnh ghi mơ hồ giữa nhiều kênh, server hỏi lại. Đây là quy tắc theo mẫu câu, chưa bao phủ mọi cách diễn đạt.
2. Full Context và RAG dùng chung bước chuẩn hóa xuống dòng và loại mục tích hợp UART 1, 2, 8, 9 trong tài liệu cấu hình. Thông tin bàn phím và Flash dùng nguồn firmware BKIT ghi trong `BKIT_FIRMWARE_NOTES.md`. Không suy rộng cho bo mạch khác.
3. `app/rag.py` xếp hạng theo vector, từ khóa và thực thể. Cache RAM và SQLite giữ tối đa 128 vector mỗi tầng. SQLite dùng khóa băm từ truy vấn đã bổ sung ngữ cảnh, model, số chiều và metadata tài liệu. Không lưu câu trả lời trong cache này. Có thể đặt `RAG_DISK_CACHE=false` để bỏ qua đọc và ghi cache đĩa. File `data/rag_chunks.queries.sqlite3` là dữ liệu cục bộ, không đưa vào Git. Xóa cache RAM riêng chưa đủ để đo lượt lạnh.
4. Trong một lượt LLM, các lần thử lại cùng lệnh ghi và tham số chuẩn hóa dùng lại kết quả trước. Đọc trạng thái vẫn gọi lại thiết bị. Phạm vi chống lặp kết thúc khi lượt chat kết thúc. Không bảo đảm thực thi đúng một lần sau khi mất kết nối. Lệnh cấu hình trực tiếp từ LLM cần mẫu yêu cầu rõ ràng. Các lời gọi trực tiếp tới MCP ngoài luồng LLM không qua bộ phân tích ý định này.
5. Mỗi kết nối MCP chỉ cho phép một đề xuất cấu hình chờ xác nhận. Trong 60 giây, phản hồi phải khớp kênh và số thứ tự nếu có. Hết thời gian chờ cục bộ chỉ gỡ khóa, không chứng minh trạng thái cấu hình. Cần kiểm tra lại thiết bị khi chưa có kết quả. Firmware vẫn chịu trách nhiệm xác nhận vật lý.
6. `app/turn.py` ghi số liệu theo lượt vào log `turn_metrics`. Phiên WebSocket có `last_metrics`. `server_ms` đo trong `ask_llm`, không bao gồm STT, TTS hay thời gian truyền WebSocket. `retrieval_ms` bao gồm các bước con, không cộng lặp với `embedding_ms`. `api_calls` chứa từng lần thử. Chỉ ghi số token khi API cung cấp.

## Kiểm tra trực tuyến

[Nhật ký gốc](responses.jsonl) ghi bốn lượt chat chữ qua WebSocket với ESP32 mô phỏng, MCP và Gemini thật, không dùng thiết bị vật lý. Lịch sử chỉ nằm trong RAM của tiến trình thử. Các giá trị thời gian là từng mẫu riêng lẻ.

| Mã | Nội dung | Quan sát | Đầu cuối (ms) |
|---|---|---|---:|
| S1a | Cảm biến CH4 | Truy xuất 6 đoạn | 3938 |
| S1b | Nó nối chân nào? | Truy vấn được bổ sung CH4, phản hồi PB1 | 2086 |
| S02 | Chẩn đoán 0x1001 | Trả về lỗi vòng dòng 4–20 mA | 1958 |
| S03 | Đặt độ sáng 55% | Bỏ qua RAG, gọi MCP một lần | 1771 |

Trong tiến trình mới, ba truy vấn đầu dùng cache SQLite, trả về đúng cùng ngữ cảnh và không gọi API. Không dùng bốn lượt này để suy ra độ chính xác của cả hệ thống.

## Kiểm tra lại từ thư mục myserver

```powershell
.venv/Scripts/python.exe -m pytest tests -q
.venv/Scripts/python.exe eval_scripts/eval_group3_rag.py --offline-retrieval
```

Index mới có 93 đoạn và 768 chiều. Bản 80 đoạn được sao lưu tại [thư mục trước khi cập nhật](../archive/pre_phase1_20261219_155818/). Chế độ chat vẫn theo cấu hình server. Bật RAG trong Dashboard để dùng truy xuất thay vì Full Context.
