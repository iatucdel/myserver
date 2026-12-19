# Channel Registry và LLM Tool Calling

Máy chủ WebSocket chạy cục bộ với Gemini thật và ESP32 giả lập. Đầu vào là văn bản. Hai câu đầu dùng chung phiên và có âm thanh Piper, các tình huống còn lại dùng phiên mới. Chưa thử micro, STT hay bo mạch vật lý.

[Nhật ký 7 lượt kiểm tra](agent_results.jsonl) gồm sáu lượt đầu của agent_verified.jsonl và lượt HITL chạy lại sau khi sửa kiểm tra cấu hình trong agent_hitl_final.jsonl. Các tệp agent_registry và agent_hitl_verified là lượt thử trước sửa. Không dùng chúng để đánh giá phiên bản cuối.

| Tình huống | LLM | RAG | MCP gồm đọc metadata | Thời gian xử lý (ms) |
|---|---:|---:|---:|---:|
| Đọc pH nước | 2 | 0 | 6 | 2638 |
| Hỏi tiếp lưu lượng và nhiệt độ | 2 | 0 | 1 | 1494 |
| Cảm biến và chân CH4 | 2 | 1 | 0 | 2937 |
| Đối chiếu cấu hình CH1 với tài liệu | 2 | 1 | 1 | 2128 |
| Chẩn đoán 0x1001 | 3 | 1 | 1 | 2598 |
| Chỉ kiểm tra ngõ ra CH12 | 2 | 0 | 1 | 1563 |
| Đề xuất chu kỳ CH1 2 giây | 2 | 0 | 2 | 3314 |

Thời gian lấy từ server_ms trong ask_llm, gồm gọi mô hình và công cụ, chưa gồm TTS. Mỗi tình huống chỉ có một mẫu trong bảng. RAG tính theo lượt truy xuất, có thể dùng embedding đã lưu. Chỉ số prompt_chars chuyển sang tổng ký tự JSON gửi mô hình từ lượt agent_hitl_final, nên không so trực tiếp với lượt cũ.

## Luồng chạy

- Mặc định bật RAG_ENABLED và tắt FULL_CONTEXT_DOCS. Để so sánh Full Context, tắt RAG và bật Full Context trên dashboard. Bộ Regex phân loại cũ chỉ còn trong eval_scripts/legacy_gate.py để tái hiện phép đo trước đây.
- Gemini hoặc Groq nhận lịch sử, metadata đã biết, công cụ MCP có quyền dùng và search_technical_documents nếu bật RAG. Truy xuất tài liệu có thể chạy cùng các lệnh đọc độc lập. Giao tiếp thiết bị được tuần tự hóa trong từng nhóm lệnh.
- Mỗi lần chạy một model có tối đa hai vòng công cụ và một vòng trả lời. Retry, đổi model hoặc khóa API có thể tăng tổng số yêu cầu HTTP. Mỗi lượt hỏi có tối đa hai truy vấn tài liệu khác nhau, tám lần gọi thiết bị thông thường và tối đa 18 lần đọc riêng để bổ sung metadata. Trường metadata_calls nằm trong mcp_calls.
- Mỗi kết nối có một registry. Khi đọc số đo, server ghép channel_id với tên, loại đại lượng và đơn vị từ cấu hình từng kênh. Không lưu mẫu đo. Registry hết hạn sau 60 giây và được xóa khi ghi cấu hình, nhận kết quả đề xuất, vô hiệu hóa kênh, reset, phục hồi hoặc đóng kết nối. Thay đổi từ bàn phím không phát sự kiện có thể chưa hiện ngay.
- Với gói channels dạng mảng, chỉ dùng giá trị hữu hạn khi trạng thái bằng 1 và cấu hình bật, có đại lượng và đơn vị. Server bỏ các trường tổng hợp gán cứng. Nếu timestamp_sec của gói không tiến trong 10 giây giữa các lần quan sát thì từ chối mẫu. Đây là uptime của STM32, không xác minh được tuổi mẫu đầu tiên hay từng kênh riêng.
- Python kiểm tra quyền ghi, tham số, kênh đích và chống gửi lặp. Lệnh có điều kiện được giữ ở chế độ đọc, cần lệnh mới rõ ràng để thực thi. Đề xuất cấu hình mặc định chờ ENTER/BACK. Ghi trực tiếp chỉ được xét khi có lệnh trực tiếp rõ ràng. Khi cập nhật kênh đã cấu hình, server đọc lại cấu hình, điền các trường bị bỏ trống và từ chối nếu thiếu dữ liệu bắt buộc hoặc đổi giao tiếp.
- Trong lượt kiểm tra cuối, server gửi proposal 2000 ms với scale_a 100, offset_b 0, đơn vị degc, ngưỡng 0–50. Thiết bị giả lập trả pending_confirmation true và applied false. Chưa có xác nhận vật lý.

## Giới hạn

Các kênh pH, lưu lượng và TSS là dữ liệu mô phỏng. Tên và đơn vị tùy chỉnh chỉ dùng được khi thiết bị cung cấp. Firmware hiện vẫn giới hạn các loại đại lượng, đơn vị và giao tiếp khi ghi. Không sửa hoặc nạp firmware trong đợt này.

## Kiểm tra lại

- Chạy bộ kiểm thử bằng python -m pytest tests -q.
- Chạy python eval_scripts/eval_group3_rag.py --offline-retrieval để kiểm tra nội dung truy xuất. Kết quả 15/15 câu và 39/39 nhóm mẫu chỉ đánh giá tài liệu thu hồi.
