# Độ trễ hội thoại âm thanh hai chiều

Nhận được âm thanh ở 9/9 lượt đã ghi nhận. Đơn vị tính là giây.


## Thời gian phản hồi

| Mốc đo | Trung bình | Trung vị | Nhỏ nhất | Lớn nhất |
|---|---:|---:|---:|---:|
| Server chốt câu → gửi gói đầu | 14,709 | 9,761 | 4,170 | 42,882 |
| Server chốt câu → gửi gói cuối | 22,867 | 19,805 | 7,003 | 51,540 |
| Hết đầu vào WAV → nhận và giải mã gói đầu (TTFA) | 15,142 | 10,301 | 4,598 | 43,442 |
| Hết lời ước tính → giải mã gói đầu | 15,920 | 11,048 | 5,337 | 44,065 |
| Hết đầu vào WAV → giải mã gói cuối | 23,257 | 20,000 | 7,427 | 52,096 |
| Bắt đầu hỏi → nhận tts.stop | 32,051 | 32,933 | 11,042 | 65,673 |
| Hết đầu vào WAV → nhận listen.stop | 0,391 | 0,423 | 0,192 | 0,557 |
| Nhận dạng giọng nói | 12,292 | 7,787 | 2,565 | 41,553 |
| Xử lý hội thoại gồm LLM, RAG hoặc MCP khi có | 1,593 | 1,313 | 0,998 | 2,971 |
| Có văn bản trả lời → gửi gói đầu | 0,823 | 0,188 | 0,124 | 3,394 |
| Thời lượng âm thanh trả lời | 8,259 | 8,759 | 2,939 | 14,579 |

## Phân bổ thời gian từ lúc chốt câu đến gói đầu

- Nhận dạng chiếm 83,6%.
- Xử lý hội thoại chiếm 10,8%.
- Tổng hợp và gửi gói đầu chiếm 5,6%.

Tỷ trọng tính trên tổng thời gian của các lượt. Phần chênh lệch nhỏ do điều phối và làm tròn. Thời gian STT bao gồm tải tệp lên, chờ phản hồi và thử lại nếu có.

## Trung bình theo kịch bản

| Kịch bản | n | STT | Hội thoại | TTS đến gói đầu | Server đến gói đầu | TTFA | Chờ từ hết lời ước tính |
|---|---:|---:|---:|---:|---:|---:|---:|
| Đọc nhiệt độ | 3 | 3,138 | 1,937 | 1,236 | 6,311 | 6,775 | 7,517 |
| Hướng dẫn nối cảm biến | 3 | 7,897 | 1,657 | 1,082 | 10,637 | 10,917 | 11,893 |
| Cấu hình CH1 | 3 | 25,840 | 1,186 | 0,152 | 27,178 | 27,734 | 28,351 |

## Chi tiết lượt đo

| WAV trả lời | Kịch bản | STT | Hội thoại | TTS đến gói đầu | Server đến gói đầu | TTFA | Chờ từ hết lời ước tính |
|---|---|---:|---:|---:|---:|---:|---:|
| [01](01.wav) | Đọc nhiệt độ | 3,747 | 2,619 | 3,394 | 9,761 | 10,301 | 11,048 |
| [02](02.wav) | Hướng dẫn nối cảm biến | 12,475 | 2,971 | 1,359 | 16,807 | 17,117 | 18,092 |
| [03](03.wav) | Cấu hình CH1 | 9,051 | 1,060 | 0,139 | 10,252 | 10,805 | 11,421 |
| [04](04.wav) | Hướng dẫn nối cảm biến | 7,787 | 0,998 | 0,274 | 9,060 | 9,257 | 10,231 |
| [05](05.wav) | Cấu hình CH1 | 41,553 | 1,184 | 0,145 | 42,882 | 43,442 | 44,065 |
| [06](06.wav) | Đọc nhiệt độ | 3,101 | 1,713 | 0,188 | 5,004 | 5,428 | 6,167 |
| [07](07.wav) | Cấu hình CH1 | 26,915 | 1,313 | 0,173 | 28,401 | 28,954 | 29,566 |
| [08](08.wav) | Đọc nhiệt độ | 2,565 | 1,480 | 0,124 | 4,170 | 4,598 | 5,337 |
| [09](09.wav) | Hướng dẫn nối cảm biến | 3,429 | 1,002 | 1,613 | 6,045 | 6,379 | 7,356 |

## Đầu vào và kết quả nhận dạng

| Bản ghi | Hết lời ước tính (s) | Văn bản nhận dạng lần đầu |
|---|---:|---|
| [005](../../../voice_eval/recordings/rec_005.wav) | 2,688 | Nhiệt độ hiện tại là bao nhiêu? |
| [002](../../../voice_eval/recordings/rec_002.wav) | 8,032 | Tôi đang có một cảm biến analog và tôi cần một chân để kết nối với STM32. Hãy chỉ tôi kết nối. |
| [004](../../../voice_eval/recordings/rec_004.wav) | 12,768 | Hãy bật kênh 1 lên để đo nhiệt độ. Scale của kênh này là 100, đơn vị là độ C, và chung kỳ lấy mẫu là 500 ms. |

## Nhận xét

Lượt 05 có thời gian server đến gói đầu dài nhất, đạt 42,882 giây. Trong đó STT mất 41,553 giây, xử lý hội thoại mất 1,184 giây và tổng hợp đến gói đầu mất 0,145 giây.

## Cách đo

Cấu hình sử dụng groq whisper-large-v3 để nhận dạng, gemini-3.1-flash-lite-preview để xử lý hội thoại và piper để tổng hợp tiếng nói.

Server FastAPI và ESP32 giả lập chạy chung máy, dùng WebSocket nội bộ. Gửi Opus 16 kHz theo nhịp 60 ms, nhận và giải mã Opus 24 kHz. Mỗi lượt có lịch sử trống. Các lượt dùng chung tiến trình, gồm cả lượt đầu khởi tạo mô hình.

Mốc server bắt đầu khi gửi lệnh ngừng nghe sau VAD. Thời gian này bao gồm chờ dịch vụ bên ngoài. TTFA dùng mốc kết thúc vòng gửi WAV như benchmark.py. Bản ghi có khoảng lặng ở cuối nên thời gian chờ từ khi hết lời được ước tính thêm bằng cuối khung Silero 32 ms cuối cùng có xác suất tiếng nói ≥ 0,5 trên WAV gốc.

Gói đầu được tính khi giải mã được PCM. Chưa đo loa, bộ đệm phần cứng hoặc Wi-Fi thực. Thời gian đến gói cuối bao gồm nhịp truyền phát. Dữ liệu ít nên chỉ dùng để mô tả các lượt đã đo.

Xem [dữ liệu từng lượt](latency.csv) để đối chiếu văn bản nhận dạng và câu trả lời. JSON cùng số thứ tự chứa các mốc thời gian và thông tin gọi công cụ.
