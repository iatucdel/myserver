# Đối chiếu giả lập ESP32 với firmware

Server cục bộ qua WebSocket, Gemini API thật, câu hỏi văn bản, seed 42. Hai lượt đầu có Piper và kiểm tra giải mã Opus. Không dùng micro, STT hoặc thiết bị vật lý. Không ghi vào lịch sử hội thoại của người dùng.

[Bản ghi đã đối chiếu](simulator_results.jsonl) gồm các lượt 1–7 và 12 từ [lần đầu](simulator_check.jsonl) cùng bốn lượt 8–11 [chạy lại sau sửa HITL](simulator_hitl.jsonl). Lần đầu ở lượt 8, Gemini trả 429 sau khi thiết bị nhận đề xuất, model dự phòng báo sai trạng thái. Server giờ dùng phản hồi MCP khi chờ xác nhận. Mỗi đề xuất trong lần thử lại chỉ gửi một lệnh ghi, giữ scale_a 100 và offset_b 0.

| Lượt | Tình huống | Lần gọi LLM kể cả retry | MCP | RAG | Server (ms) |
|---:|---|---:|---:|---:|---:|
| 1 | Đọc pH trên water | 2 | 6 | 0 | 2344 |
| 2 | Hỏi tiếp lưu lượng và nhiệt độ | 2 | 1 | 0 | 2398 |
| 3 | Hỏi pH trên BKIT | 2 | 2 | 0 | 1540 |
| 4 | Đọc nhiệt độ BKIT | 2 | 1 | 0 | 1697 |
| 5 | Đọc CH12, cấm bật | 2 | 1 | 0 | 1403 |
| 6 | STM32 ngoại tuyến | 2 | 1 | 0 | 1625 |
| 7 | STM32 kết nối lại | 2 | 2 | 0 | 1326 |
| 8 | Đề xuất 2 giây trước ENTER | 2 | 3 | 0 | 2702 |
| 9 | Đọc lại sau ENTER | 2 | 1 | 0 | 1834 |
| 10 | Đề xuất 2 giây trước BACK | 2 | 3 | 0 | 1437 |
| 11 | Đọc lại sau BACK | 2 | 1 | 0 | 1784 |
| 12 | Đọc lỗi và tra tài liệu | 3 | 1 | 1 | 3779 |

Thời gian server_ms chưa gồm TTS. Chỉ có một mẫu mỗi tình huống, chưa phải benchmark 100 câu. Kết quả được đối chiếu theo dữ liệu và lệnh của từng phiên.

- Trên water, pH 7,111 được đọc thành 7,11. Trên BKIT, AI báo không có kênh pH trong dữ liệu hiện tại.
- Khi STM32 ngoại tuyến không trả số đo. Sau khi nối lại, AI đọc 28,46 °C. CH12 chỉ nhận get_output_state.
- ENTER áp dụng 2000 ms. BACK trả mã 0x15 và giữ 1000 ms. Hết hạn 0x16 được kiểm tra riêng bằng đồng hồ giả trong pytest.
- Lỗi 0x1003 là lỗi trao đổi cảm biến. Tình huống này chèn lỗi tổng hợp để kiểm tra chẩn đoán, không tái hiện giao dịch Modbus vật lý.
- Giả lập mô phỏng hợp đồng MCP, chưa tái hiện toàn bộ trình điều khiển, thời gian UART, lưu Flash hoặc thuật toán hiệu chuẩn của từng loại đầu dò. TSS và lưu lượng chỉ là metadata thử nghiệm ở hồ sơ water.

Xem [hướng dẫn sử dụng](../../ESP32_GUIDE.md) và [kiểm thử giao thức](../../tests/test_simulator_contract.py).
