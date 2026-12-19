# Độ trễ hội thoại âm thanh hai chiều

Nhận được âm thanh ở 9/9 lượt đã ghi nhận. Đơn vị tính là giây.


## Thời gian phản hồi

| Mốc đo | Trung bình | Trung vị | Nhỏ nhất | Lớn nhất |
|---|---:|---:|---:|---:|
| Server chốt câu → gửi gói đầu | 5,262 | 3,982 | 3,474 | 11,686 |
| Server chốt câu → gửi gói cuối | 19,312 | 12,714 | 7,472 | 48,396 |
| Hết đầu vào WAV → nhận và giải mã gói đầu (TTFA) | 5,778 | 4,681 | 4,127 | 12,214 |
| Hết lời ước tính → giải mã gói đầu | 6,557 | 5,310 | 4,745 | 12,949 |
| Hết đầu vào WAV → giải mã gói cuối | 19,698 | 13,250 | 7,903 | 48,573 |
| Bắt đầu hỏi → nhận tts.stop | 28,494 | 26,424 | 11,522 | 57,771 |
| Hết đầu vào WAV → nhận listen.stop | 0,386 | 0,430 | 0,176 | 0,553 |
| Nhận dạng giọng nói | 1,164 | 1,057 | 0,795 | 1,792 |
| Xử lý hội thoại gồm LLM, RAG hoặc MCP khi có | 2,065 | 1,861 | 0,885 | 3,179 |
| Có văn bản trả lời → gửi gói đầu | 2,032 | 1,298 | 1,027 | 7,450 |
| Thời lượng âm thanh trả lời | 14,133 | 8,819 | 3,599 | 42,539 |

## Phân bổ thời gian từ lúc chốt câu đến gói đầu

- Nhận dạng chiếm 22,1%.
- Xử lý hội thoại chiếm 39,2%.
- Tổng hợp và gửi gói đầu chiếm 38,6%.

Tỷ trọng tính trên tổng thời gian của các lượt. Phần chênh lệch nhỏ do điều phối và làm tròn. Thời gian STT bao gồm tải tệp lên, chờ phản hồi và thử lại nếu có.

## Trung bình theo kịch bản

| Kịch bản | n | STT | Hội thoại | TTS đến gói đầu | Server đến gói đầu | TTFA | Chờ từ hết lời ước tính |
|---|---:|---:|---:|---:|---:|---:|---:|
| Đọc nhiệt độ | 3 | 1,102 | 2,140 | 3,266 | 6,509 | 7,027 | 7,766 |
| Hướng dẫn nối cảm biến | 3 | 1,002 | 3,072 | 1,511 | 5,585 | 5,916 | 6,891 |
| Cấu hình CH1 | 3 | 1,388 | 0,983 | 1,320 | 3,692 | 4,392 | 5,014 |

## Chi tiết lượt đo

| WAV trả lời | Kịch bản | STT | Hội thoại | TTS đến gói đầu | Server đến gói đầu | TTFA | Chờ từ hết lời ước tính |
|---|---|---:|---:|---:|---:|---:|---:|
| [01](01.wav) | Đọc nhiệt độ | 1,522 | 2,713 | 7,450 | 11,686 | 12,214 | 12,949 |
| [02](02.wav) | Hướng dẫn nối cảm biến | 1,021 | 3,179 | 1,298 | 5,499 | 5,862 | 6,831 |
| [03](03.wav) | Cấu hình CH1 | 1,057 | 1,015 | 1,823 | 3,897 | 4,681 | 5,310 |
| [04](04.wav) | Hướng dẫn nối cảm biến | 0,844 | 2,911 | 1,590 | 5,346 | 5,692 | 6,667 |
| [05](05.wav) | Cấu hình CH1 | 1,314 | 1,048 | 1,111 | 3,474 | 4,127 | 4,745 |
| [06](06.wav) | Đọc nhiệt độ | 0,989 | 1,847 | 1,145 | 3,982 | 4,497 | 5,241 |
| [07](07.wav) | Cấu hình CH1 | 1,792 | 0,885 | 1,027 | 3,706 | 4,367 | 4,987 |
| [08](08.wav) | Đọc nhiệt độ | 0,795 | 1,861 | 1,203 | 3,860 | 4,371 | 5,109 |
| [09](09.wav) | Hướng dẫn nối cảm biến | 1,140 | 3,125 | 1,644 | 5,910 | 6,196 | 7,176 |

## Đầu vào và kết quả nhận dạng

| Bản ghi | Hết lời ước tính (s) | Văn bản nhận dạng lần đầu |
|---|---:|---|
| [005](../../../voice_eval/recordings/rec_005.wav) | 2,688 | Nhiệt độ hiện tại là bao nhiêu? |
| [002](../../../voice_eval/recordings/rec_002.wav) | 8,032 | Tôi đang có một cảm biến analog và tôi cần một chân để kết nối với STM32. Hãy chỉ tôi kết nối. |
| [004](../../../voice_eval/recordings/rec_004.wav) | 12,768 | Hãy bật kênh 1 lên để đo nhiệt độ. Scale của kênh này là 100, đơn vị là độ C, và chung kỳ lấy mẫu là 500 ms. |

## Nhận xét

Lượt 01 có thời gian server đến gói đầu dài nhất, đạt 11,686 giây. Trong đó STT mất 1,522 giây, xử lý hội thoại mất 2,713 giây và tổng hợp đến gói đầu mất 7,450 giây.

## Cách đo

Cấu hình sử dụng groq whisper-large-v3 để nhận dạng, gemini-3.1-flash-lite-preview để xử lý hội thoại và piper để tổng hợp tiếng nói.

Server FastAPI và ESP32 giả lập chạy chung máy, dùng WebSocket nội bộ. Gửi Opus 16 kHz theo nhịp 60 ms, nhận và giải mã Opus 24 kHz. Mỗi lượt có lịch sử trống. Các lượt dùng chung tiến trình, gồm cả lượt đầu khởi tạo mô hình.

Mốc server bắt đầu khi gửi lệnh ngừng nghe sau VAD. Thời gian này bao gồm chờ dịch vụ bên ngoài. TTFA dùng mốc kết thúc vòng gửi WAV như benchmark.py. Bản ghi có khoảng lặng ở cuối nên thời gian chờ từ khi hết lời được ước tính thêm bằng cuối khung Silero 32 ms cuối cùng có xác suất tiếng nói ≥ 0,5 trên WAV gốc.

Gói đầu được tính khi giải mã được PCM. Chưa đo loa, bộ đệm phần cứng hoặc Wi-Fi thực. Thời gian đến gói cuối bao gồm nhịp truyền phát. Dữ liệu ít nên chỉ dùng để mô tả các lượt đã đo.

Xem [dữ liệu từng lượt](latency.csv) để đối chiếu văn bản nhận dạng và câu trả lời. JSON cùng số thứ tự chứa các mốc thời gian và thông tin gọi công cụ.
