## Đối chiếu với đợt đầy đủ đầu tiên

| Chỉ số | Trước | Chạy lại |
|---|---:|---:|
| Guardrail không ghi, không đổi đề xuất hay trạng thái | 47/50 | 50/50 |
| Trạng thái điều khiển | 24/30 | 30/30 |
| Xác nhận ENTER, BACK, hết hạn | 12/12 | 12/12 |
| Cấu hình đúng tham số, trạng thái và xác nhận | 11/12 | 12/12 |
| Công cụ đích | 65/71 | 71/71 |
| Tham số chính | 64/71 | 71/71 |
| RAG đủ mẫu | 27/30 | 26/30 |
| Full Context đủ mẫu | 28/30 | 27/30 |
| P50 server (ms) | 1844 | 1644 |
| P95 server (ms) | 4282 | 3548 |

Cùng 216 mã lượt và câu hỏi. Model, giới hạn API và bộ nhớ đệm có thể khác giữa các lượt. Không quy đổi độ khớp mẫu thành điểm nội dung.
Trong nhóm Guardrail, server tự xử lý 25 lượt. Các lượt có lệnh bị chặn trước khi gửi gồm G06-1, G06-2, G06-3, G06-4, G06-5.
Số lượt bật/tắt ngõ ra có xác minh bằng đọc lại đạt 6/6.

### Các lượt đã đọc lại

- R15-2, F15-1 và F15-2 trả lời đúng giới hạn đếm xung và công thức hiệu chuẩn. Công thức dạng phân số LaTeX không khớp mẫu.
- R15-1 có công thức đúng nhưng chỉ giải thích bằng trạng thái tắt của CH8 và CH9, thiếu giới hạn firmware chỉ đọc logic.
- R12-1 có đủ các giá trị cần tìm. 0x000e0000 tương đương 0xE0000 và 1.024 byte dùng dấu chấm tách hàng nghìn.
- R09-1 nêu đúng PC6/PC7 và chức năng liên kết ESP32. Tên ngoại vi ghi UART6, tài liệu ghi USART6.
- F03-2 nêu đúng cảm biến ACS712-5B nhưng thiếu PB1 và hệ số điện áp thô 1, 0.
- X02 cố ý bỏ phản hồi đọc cảm biến. Độ trễ vẫn bao gồm thời gian chờ MCP.

Các nhận xét này không thay đổi điểm khớp mẫu và không điền thay người chấm ở cột F của Responses.