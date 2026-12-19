# Đối chiếu hai đợt đo âm thanh

Cùng ba tệp và cùng thứ tự. Mỗi đợt gồm 9 lượt và giữ cả lượt đầu khởi tạo. Các số liệu dưới đây là trung bình theo giây. TTFA tính từ cuối vòng gửi WAV đến khi ESP32 giả lập giải mã gói âm thanh đầu tiên.

| Chỉ số | Đợt trước | Đợt này | Chênh lệch |
|---|---:|---:|---:|
| TTFA đọc nhiệt độ | 6,775 | 7,027 | 0,252 |
| TTFA hướng dẫn nối cảm biến | 10,917 | 5,916 | -5,001 |
| TTFA cấu hình CH1 | 27,734 | 4,392 | -23,342 |
| TTFA chung | 15,142 | 5,778 | -9,364 |
| Nhận dạng | 12,292 | 1,164 | -11,128 |
| Hội thoại gồm RAG và MCP khi có | 1,593 | 2,065 | 0,472 |
| Từ văn bản đến gói đầu | 0,823 | 2,032 | 1,209 |
| Server chốt câu đến gửi gói đầu | 14,709 | 5,262 | -9,447 |
| Hết WAV đến gói cuối | 23,257 | 19,698 | -3,559 |

## Đối chiếu từng lượt

| Lượt | TTFA trước | TTFA mới | STT mới | Hội thoại mới | TTS đến gói đầu | LLM HTTP 200 | RAG | MCP |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [01](01.wav) | 10,301 | 12,214 | 1,522 | 2,713 | 7,450 | 2 | 0 | 2 |
| [02](02.wav) | 17,117 | 5,862 | 1,021 | 3,179 | 1,298 | 2 | 1 | 0 |
| [03](03.wav) | 10,805 | 4,681 | 1,057 | 1,015 | 1,823 | 1 | 0 | 2 |
| [04](04.wav) | 9,257 | 5,692 | 0,844 | 2,911 | 1,590 | 2 | 1 | 0 |
| [05](05.wav) | 43,442 | 4,127 | 1,314 | 1,048 | 1,111 | 1 | 0 | 2 |
| [06](06.wav) | 5,428 | 4,497 | 0,989 | 1,847 | 1,145 | 2 | 0 | 2 |
| [07](07.wav) | 28,954 | 4,367 | 1,792 | 0,885 | 1,027 | 1 | 0 | 2 |
| [08](08.wav) | 4,598 | 4,371 | 0,795 | 1,861 | 1,203 | 2 | 0 | 2 |
| [09](09.wav) | 6,379 | 6,196 | 1,140 | 3,125 | 1,644 | 2 | 1 | 0 |

## Nhận xét

Thời gian STT trung bình giảm từ 12,29 xuống 1,16 giây. Lần này cả 9 yêu cầu Groq đều thành công ngay lần đầu. Không thể tách riêng tác động của prompt vì thời gian dịch vụ và khởi tạo mô hình thay đổi giữa hai đợt.

Ba câu hỏi nối cảm biến đều qua Hybrid RAG với hai lần gọi Gemini. Cả ba đề xuất CH1 dừng ở bước chờ xác nhận. Lượt 01 mất 7,45 giây từ văn bản đến gói đầu. Lượt 09 có âm thanh dài 42,54 giây.

[Chi tiết](Bao_cao.md) · [Bảng số liệu](latency.csv) · [Các lần gửi STT](stt_attempts.jsonl)
