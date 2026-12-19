# Kiểm thử truy xuất RAG cho Datalogger

Bộ [test_rag_scenarios.py](../tests/test_rag_scenarios.py) gồm 15 nhóm với 37 trường hợp. Các nhóm R01–R04 và R08 dùng tài liệu Markdown trong dự án. Các nhóm còn lại dùng dữ liệu giả lập hoặc kiểm tra trực tiếp hàm xử lý. Bộ test chặn kết nối Gemini và chỉ ghi cache thử nghiệm trong thư mục tạm của pytest.

## Cách chạy

Từ thư mục `myserver`, chạy trong PowerShell. Tùy chọn `-v` hiển thị tên từng trường hợp, kể cả số kênh bị lỗi.

```powershell
.venv\Scripts\python.exe -m pytest tests/test_rag_scenarios.py -v
.venv\Scripts\python.exe -m pytest tests/test_rag_scenarios.py -v -k "CH4 or three_turns"
.venv\Scripts\python.exe -m pytest tests -q
```

## Tài liệu và bảng phần cứng

| ID | Hàm test | Đầu vào | Điều kiện đạt |
|---|---|---|---|
| R01 (18 ca) | `test_channel_first_hit` | “Kênh N nối chân nào?” với N từ 1 đến 18 | Kết quả đầu tiên có tiêu đề bảng, số kênh và đúng toàn bộ ô chân theo mục 4 của [hướng dẫn AI](../datasheet/md_files/AI_CHANNEL_CONFIG_GUIDE.md#L83). CH7 và CH8 cùng dùng PA5 nhưng chỉ CH7 ghi ADC1_IN5. |
| R02 | `test_no_accents` | “Kenh 4 noi chan nao?” | Hàng đầu tiên là CH4, PB1 (ADC1_IN9). |
| R03 | `test_shared_pin` | “CH7 và CH8 có xung đột không?” | Ngữ cảnh chứa hai hàng dùng PA5 cùng mã 0x10 và PIN_CONFLICT. |
| R04 | `test_compare_interfaces` | Hỏi ngoại vi CH15 và CH18 | Hai kết quả đầu phải có CH15 dùng USART3/RS485 và CH18 dùng USART6 với cảnh báo KHÔNG BẬT. |
| R05 | `test_table_isolation` | Hai bảng dưới cùng một tiêu đề, yêu cầu liệt kê kênh | Bảng kênh giữ đúng thứ tự PA1, PA2, chỉ một tiêu đề và không lẫn hàng của bảng mã lỗi. |
| R06 | `test_context_exact_boundary` | Cấp đủ ký tự cho hai đoạn rồi giảm một ký tự | Khi đủ chỗ phải giữ cả hai đoạn, kể cả dấu phân cách. Khi thiếu chỗ phải bỏ trọn đoạn cuối. |

## Hội thoại nhiều lượt

| ID | Hàm test | Đầu vào | Điều kiện đạt |
|---|---|---|---|
| R07 (3 ca) | `test_no_stale_channel` | Sau câu hỏi CH2, người dùng so sánh hai kênh, ra lệnh tắt CH4 hoặc đổi sang thời tiết. Sau đó hỏi “Nó nối chân nào?” | Giữ nguyên truy vấn. Không tự chọn kênh từ câu mơ hồ, lệnh điều khiển hay lời trợ lý. |
| R08 | `test_three_turns` | “Kênh 4 dùng cảm biến gì?” → “Nó nối chân nào?” → “Còn kênh 5?” | Truy vấn cuối giữ chủ đề chân kết nối, đổi sang CH5 và trả hàng PC1 đầu tiên. |

## Dự phòng và bộ nhớ đệm

| ID | Hàm test | Tình huống | Điều kiện đạt |
|---|---|---|---|
| R09 | `test_document_outage` | Giả lập lỗi tạo vector tài liệu rồi hỏi PB1 hai lần liên tiếp | Cả hai lần đều tìm được bằng từ khóa. Chỉ thử tạo vector một lần và không ghi cache dở dang. |
| R10 | `test_query_outage` | Vector tài liệu đã có, lần tạo vector truy vấn đầu tiên lỗi | Lượt lỗi vẫn tìm được PB1. Lượt sau thử tạo lại vector truy vấn. |
| R11 | `test_failed_reindex_preserves_cache` | Ép lập lại index khi dịch vụ embedding lỗi | Báo lỗi cho người gọi. Nội dung hai file JSON và NPY giữ nguyên từng byte. |
| R12 | `test_edit_invalidates_cache` | Đổi nội dung và kích thước tài liệu rồi lặp lại câu hỏi | Trả nội dung mới và tạo lại cả vector tài liệu lẫn vector truy vấn. |
| R13 (3 ca) | `test_skip_empty_request` | Câu hỏi chỉ có khoảng trắng, hoặc top_k bằng 0 hay −1 | Trả danh sách rỗng, không gọi hàm embedding. |

## Xếp hạng và giới hạn ngữ cảnh

| ID | Hàm test | Tình huống | Điều kiện đạt |
|---|---|---|---|
| R14 | `test_hybrid_ranking` | Hai vector vuông góc. Truy vấn “alpha” trùng từ khóa với đoạn alpha nhưng vector trùng đoạn beta. | Beta đạt 0,75 và alpha đạt 0,25. Nâng ngưỡng lên 0,26 sẽ loại alpha và dùng lại vector truy vấn đã lưu. |
| R15 (2 ca) | `test_adaptive_context` | Hỏi một kênh hoặc liệt kê toàn bộ kênh, mỗi đoạn giả lập dài 950 ký tự | Câu đơn yêu cầu 6 kết quả trong 6.000 ký tự. Câu liệt kê yêu cầu 10 kết quả và có thể vượt 6.000 nhưng không quá 12.000 ký tự. |

## Cách đọc kết quả

Khi bổ sung các test này, cả 37 trường hợp mới và 45 trường hợp trước đó đều đạt. Đây là kiểm thử hành vi của mã. Vector ở R14 được dựng để biết trước điểm số, nên kết quả không đo độ chính xác thực tế của Gemini. Muốn kiểm tra riêng độ phủ của 15 câu kỹ thuật trong báo cáo Nhóm 3, chạy lệnh sau.

```powershell
.venv\Scripts\python.exe eval_scripts/eval_group3_rag.py --offline-retrieval
```

Lệnh này đếm các mẫu Regex xuất hiện trong ngữ cảnh truy xuất. Một đoạn có đủ từ khóa vẫn có thể được LLM diễn giải sai. Khi phần cứng thay đổi, đối chiếu lại danh sách `PINS` trong R01 với tài liệu phiên bản mới trước khi cập nhật đáp án.
