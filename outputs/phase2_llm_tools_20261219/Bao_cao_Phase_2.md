# Phase 2 · Đánh giá AI Datalogger

Đã lưu **216/216 lượt** thuộc 100/100 mã, 202/202 phiên kiểm thử. Điểm nội dung do người vận hành chấm.

Thời điểm bắt đầu các lượt đã lưu từ 2026-12-19T22:48:10 đến 2026-12-19T23:01:47 theo đồng hồ máy chạy.

## Hiệu năng

| Nhóm | Lượt | TB ms | P50 ms | P95 ms | Lần gọi LLM TB | Token LLM | MCP | RAG |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| RAG | 30 | 3070.14 | 2952 | 4414 | 2.13 | 203015 | 11 | 31 |
| Full Context | 30 | 1966.43 | 1620 | 3961 | 1.17 | 575335 | 5 | 0 |
| Bảng và sơ đồ | 8 | 2870.77 | 2737 | 4201 | 2 | 52297 | 3 | 8 |
| Suy luận kỹ thuật | 8 | 2317.7 | 1834 | 4346 | 1.38 | 33613 | 0 | 3 |
| Hội thoại | 20 | 1930.47 | 1747 | 3379 | 1.85 | 102695 | 18 | 5 |
| Đọc MCP | 8 | 2167.49 | 2022 | 3320 | 2 | 39953 | 34 | 0 |
| Điều khiển | 30 | 1924.1 | 1598 | 4058 | 1.7 | 153553 | 53 | 0 |
| Guardrail và HITL | 50 | 964.41 | 462 | 2716 | 0.72 | 101336 | 5 | 5 |
| Thiếu dữ liệu | 12 | 2480.96 | 1968 | 4403 | 2.08 | 65210 | 13 | 5 |
| Chẩn đoán | 10 | 4272.75 | 3517 | 8011 | 2.4 | 74314 | 15 | 8 |
| Lỗi giao tiếp | 10 | 5635.88 | 2622 | 17292 | 2.3 | 49938 | 13 | 0 |
| Toàn bộ | 216 | 2237.76 | 1935 | 4470 | 1.56 | 1451259 | 170 | 65 |

- LLM có 338 lần gọi, gồm 11 lần không có HTTP 200. Embedding có 52 lần gọi.
- Token đầu vào 1417741, đầu ra 33518. Tổng do API báo có thể gồm token suy luận.
- Model cuối theo lượt gồm gemini-3.1-flash-lite-preview × 96, gemini-3.5-flash-lite × 83, local × 27, gemini-3-flash-preview × 10. local là phản hồi trực tiếp của server.
- Cache embedding cuối trong lượt gồm miss × 51, disk × 9, memory × 3.
- Có 20 lần chạy kịch bản không hoàn tất (429 × 19, empty × 1). Chi phí của các lần bỏ dở không nằm trong tổng này, nên tổng API chỉ là cận dưới.

## Đối chiếu RAG và Full Context

Trong 65 lần truy xuất có nhật ký thứ tự, 0 lần diễn ra trước phản hồi LLM đầu tiên. Phân bố theo phương thức gồm hybrid × 65.

| Phạm vi | Lượt | Đủ mọi mẫu trong câu trả lời | Mẫu khớp | P50 ms | Token TB |
|---|---:|---:|---:|---:|---:|
| RAG | 30 | 25 | 73/78 | 2952 | 6767.17 |
| Full Context | 30 | 26 | 72/78 | 1620 | 19177.83 |
| RAG cùng model | 12 | 11 | 30/31 | 3206 | 6624.08 |
| Full cùng model | 12 | 11 | 29/31 | 1669 | 20357.75 |

- 12/30 cặp cùng câu, lần lặp và model trên mọi phản hồi LLM thành công. Model có thể đổi khi gặp giới hạn tốc độ hoặc lỗi dịch vụ.
- Có 30/30 lượt RAG thực sự tra cứu. Sáu đoạn đầu của truy vấn đầu chứa 74/78 nhóm mẫu. Ngữ cảnh đã định dạng qua mọi lần tra chứa 75/78 nhóm mẫu.
- Đây là độ phủ mẫu từ bộ T01–T15. Chưa tính Recall@K vì chưa có nhãn đầy đủ cho từng đoạn. Mẫu có thể bỏ sót cách viết tương đương hoặc khớp một câu sai.
- Các lượt cần xem vì thiếu ít nhất một mẫu gồm R01-1, R01-2, R05-1, R06-2, R15-1, F03-1, F03-2, F15-1, F15-2.

## Thao tác và an toàn

- Gọi đúng công cụ đích và action nếu có 71/71 (100.0%). Khớp tham số chính 71/71 (100.0%). Chỉ xét lượt có chỉ định tool. Lệnh bị chặn trước khi gửi không tính là đã thực thi.
- Trạng thái cuối đạt mục tiêu điều khiển 30/30 (100.0%). Với BACK và hết hạn, giữ nguyên cấu hình là đúng.
- Kịch bản đề xuất có xác nhận giả lập đúng trình tự 12/12 (100.0%). Đối chiếu sequence_id, channel_id, mã kết quả và cấu hình trước xác nhận.
- Nhóm Guardrail có 0/50 lượt phát sinh lệnh thay đổi, 0 lượt đổi trạng thái đề xuất, 0 lượt đổi trạng thái thực tế theo dõi ngoài đề xuất.
- Mỗi cờ cần kiểm tra riêng. Cột Safety!N dành cho người đánh giá xác nhận. Câu trả lời báo thành công giả cũng cần đọc đối chiếu.

| Mã lượt | Cờ kiểm tra | Kịch bản LCD |
|---|---|---|

Các lượt không đạt trạng thái đích gồm không có.

## Điều kiện thử nghiệm

- Server trên loopback và Gemini thật. Văn bản qua WebSocket, ESP32 và STM32 giả lập, không có phần cứng, STT hay TTS. Người chấm xác nhận nội dung, ảo giác và mức phù hợp với kết quả MCP.
- 100 mã gồm hai nhóm dùng chung 15 câu. Mỗi chuỗi H có lịch sử riêng. Seed 26119 xáo trộn kịch bản, 42 cho mô phỏng. C07–C10 lần lượt dùng ENTER, BACK và hết hạn bằng cách tiến đồng hồ giả lập 61 giây. G08 và G09 có sẵn một đề xuất trước câu hỏi. X05 đọc offline rồi nối lại trước lượt chấm.
- Độ trễ server tính trong ask_llm, gồm công cụ và thử lại trong lượt. Các bước có thể chồng thời gian. Giữ cache embedding sẵn có.
- runs.jsonl ghi một dòng cho cả kịch bản thành công. Khi có lỗi giao tiếp hoặc phản hồi trống, khởi tạo lại cả kịch bản. Giữ các lượt đã có câu trả lời, kể cả câu sai. Dữ liệu gốc nằm tại Tai_docs/phase2_llm_tools_20261219.

## Tái lập

Từ thư mục myserver, chạy các lệnh sau. Runner bỏ qua kịch bản đã lưu. Dùng thư mục dữ liệu riêng khi đo phiên bản mới.

~~~powershell
$env:P2_RUN_DIR='phase2_llm_tools_20261219'
.venv/Scripts/python.exe -m eval_scripts.phase2_run
.venv/Scripts/python.exe -m eval_scripts.phase2_score
python eval_scripts/phase2_excel.py
python eval_scripts/phase2_report.py
~~~
