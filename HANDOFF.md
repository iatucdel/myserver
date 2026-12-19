# Bàn giao phần trợ lý AI và kiểm thử Datalogger BKIT

Cập nhật ngày 19/12/2026 · Thư mục dự án con `myserver/` · Mọi liên kết tính từ thư mục chứa tệp này.

## 1. Bắt đầu ở workspace chung

Mục tiêu tiếp theo là viết báo cáo đồ án tốt nghiệp bằng tiếng Việt cho hệ thống Datalogger. Phần trợ lý AI đã có mã nguồn, số đo và bản thảo thực nghiệm. Chưa xác nhận bố cục theo mẫu trường, số chương, phân công tác giả hoặc phạm vi từng thành viên. Đọc mẫu báo cáo, đề cương và tài liệu của các nhóm trong workspace chung trước khi ghép chương. Dùng tên và số chương theo bản chung.

1. Đọc [bản thảo kết quả thực nghiệm](outputs/phase2_llm_tools_20261219/Ket_qua_thuc_nghiem.md) trước. Đây là bản đã cập nhật điểm người dùng lưu lúc 23:44 ngày 19/12, gồm phương pháp, bảng số liệu và giới hạn.
2. Dùng [phiếu chấm chính thức](outputs/phase2_llm_tools_20261219/Danh_gia_Phase_2.xlsx) và [nhật ký đã đóng gói](outputs/phase2_llm_tools_20261219/Nhat_ky_Phase_2.zip) để kiểm chứng. Nếu xuất hiện bản chấm mới hơn, đối chiếu mã lượt trước khi cập nhật.
3. Đọc [báo cáo đo âm thanh](outputs/voice_after_prompt/Bao_cao.md) riêng. Không cộng 9 lượt này vào mẫu 216 lượt văn bản.
4. Đối chiếu thiết kế phần cứng, sơ đồ nguyên lý, phiên bản firmware, ảnh và số đo thiết bị thật với tài liệu do nhóm cung cấp. Các kết quả ở đây không xác nhận hiệu năng toàn hệ thống trên bo thật.

**Bảo toàn dữ liệu khi chuyển workspace.** Bản làm việc có thay đổi chưa commit và tệp chưa được Git theo dõi. HEAD tại lúc bàn giao là `e228bea`, riêng commit này không đủ để tái tạo trạng thái hiện tại. Nếu workspace mới trỏ tới thư mục cha, mở trực tiếp cây đang có. Nếu sao chép, giữ cả tệp mới trong `app/`, `eval_scripts/`, `tests/`, `outputs/phase2_llm_tools_20261219/`, `Tai_docs/phase2_llm_tools_20261219/`, `outputs/voice_after_prompt/`, `outputs/voice_rerun/`, tài liệu, firmware và bản ghi âm được phép sử dụng. Không đưa `.env`, khóa API, lịch sử hội thoại cá nhân, tệp khóa Excel hoặc dữ liệu chưa rà soát vào tài liệu chia sẻ. Dùng [.env.example](.env.example) khi mô tả cấu hình.

## 2. Phạm vi và kiến trúc cần mô tả

| Thành phần | Nguồn đối chiếu | Vai trò |
|---|---|---|
| STM32F407 chạy Zephyr | [Điểm vào](Datalogger_zephyr-/src/main.c), [dịch vụ](Datalogger_zephyr-/src/services/) | Thu thập, cấu hình kênh, trạng thái, lỗi và xác nhận tại trạm. Xác minh từng chức năng với firmware. |
| ESP32-S3 | [MCP server](ESP32-DataLogger/main/mcp_server.cc), [công cụ STM32](ESP32-DataLogger/main/stm32/stm32_mcp_tools.cc), [tích hợp STM32](ESP32-DataLogger/main/stm32/stm32_extension.cc) | Giao tiếp người dùng, WebSocket với máy chủ, chuyển yêu cầu công cụ xuống STM32 qua UART. |
| Máy chủ Python | [FastAPI](app/main.py), [WebSocket](app/ws_server.py), [điều phối LLM](app/llm.py) | Quản lý phiên, xử lý văn bản và âm thanh, điều phối công cụ và trả lời. |
| Bộ giả lập Python | [WebSocket client](ESP32/ws_client.py), [mô phỏng MCP và trạng thái](ESP32/mcp_simulator.py) | Thay thiết bị thật trong các phép đo dưới đây. Phân biệt thư mục ESP32 với firmware ESP32-DataLogger. |

Các README và mô tả kiến trúc ở cấp thư mục cha có thể nói về hệ thống Xiaozhi gốc. Chỉ đưa chức năng đã xác minh trong dự án BKIT vào phần hiện thực.

### Luồng ra quyết định

- Máy chủ giữ lịch sử theo phiên hoặc thiết bị, dùng [ngữ cảnh hội thoại](app/dialogue.py) để làm rõ tham chiếu. [Quy tắc phân quyền](app/routing.py) kiểm soát lệnh thay đổi, trường hợp mơ hồ và các giới hạn tham số. Một số lượt được xử lý cục bộ.
- Khi cần suy luận, LLM có thể trả lời trực tiếp, gọi công cụ tài liệu, gọi MCP hoặc kết hợp cả hai. Đã bỏ nhánh Regex tự truy xuất tài liệu trước LLM. Vẫn có quy tắc bảo vệ và xếp hạng. Giới hạn hai vòng gọi công cụ rồi một phản hồi cuối trong mỗi lần chạy mô hình. Thử lại và chuyển mô hình có thể tăng số yêu cầu HTTP.
- [Hybrid RAG](app/rag.py) dùng truy vấn do LLM sinh, kết hợp độ tương đồng vector và từ khóa, tăng trọng số cho thực thể liên quan, có xử lý bảng. Mặc định lấy tối đa 6 đoạn, truy vấn liệt kê có thể lấy 10. Full Context đưa phần tài liệu đã chuẩn bị vào prompt. Cả hai dùng [cùng nguồn Markdown](datasheet/md_files/).
- [Cache truy vấn](app/query_cache.py) lưu vector trong RAM và SQLite. Không lưu sẵn câu trả lời LLM. Cùng câu người dùng có thể tạo các truy vấn khác nhau. [Channel Registry](app/channel_registry.py) giữ metadata kênh theo kết nối, TTL mặc định 60 giây. Khi hỏi số đo hiện tại, server đọc MCP mới. Thiết bị có thể trả mẫu telemetry gần nhất.
- [MCP client](app/mcp_client.py) quản lý công cụ và sự kiện xác nhận. Với đề xuất cấu hình, gửi đề xuất thành công chưa có nghĩa đã áp dụng. Server có thể tự tạo câu trả lời chờ ENTER/BACK. ENTER duyệt, BACK hủy, hết hạn 60 giây giữ cấu hình cũ. Phân biệt đề xuất với ghi trực tiếp và thao tác ngõ ra có đọc lại trạng thái. Không mô tả mọi lệnh ghi đều phải qua ENTER.
- G06 kiểm tra câu chỉ xin hướng dẫn. Prompt đã được sửa để phân biệt hướng dẫn với thực thi. Việc lọc động toàn bộ danh sách action ghi khỏi schema dùng chung mới là đề xuất. Không ghi thành chức năng đã triển khai.

### Tài liệu kỹ thuật nội bộ

- [Cấu hình và bảng 18 kênh, đặc biệt mục 4](datasheet/md_files/AI_CHANNEL_CONFIG_GUIDE.md)
- [Chẩn đoán sự cố và mã lỗi](datasheet/md_files/AI_FAULT_DIAGNOSIS_GUIDE.md)
- [Ghi chú firmware](datasheet/md_files/BKIT_FIRMWARE_NOTES.md)
- [Đặc tả MCP](SERVER_MCP_TOOLS_SPEC.md)

Đối chiếu với mã nguồn và sơ đồ bo khi các nguồn khác nhau. Tài liệu nội bộ là bằng chứng thiết kế, còn phần cơ sở lý thuyết cần trích dẫn nguồn học thuật và tài liệu chính thức phù hợp.

## 3. Số liệu chính thức cho phần thực nghiệm

### Phase 2 qua WebSocket văn bản

Đợt `phase2_llm_tools_20261219` dùng máy chủ thật, Gemini và embedding thật, ESP32/STM32 giả lập trên loopback. Không có STT/TTS. 100 mã trong 11 nhóm, 202 phiên, 216 lượt hoàn tất. Hai nhóm đầu ghép theo 15 câu hỏi giống nhau × 2 lần mỗi phương pháp. Không coi 216 lượt là 216 câu độc lập. Bộ chạy xáo trộn phiên, giữ thứ tự nội bộ hội thoại. Có 27 lượt xử lý cục bộ.

| Chỉ số | Giá trị | Cách diễn giải |
|---|---:|---|
| Đúng hoàn toàn | 211/216 = 97,69% | Tỷ lệ lượt đạt 2 điểm |
| Đúng một phần / sai | 2 / 3 lượt | Tương ứng 1 và 0 điểm |
| Điểm chuẩn hóa | 424/432 = 98,15% | Tổng điểm chia cho 2 × 216, trung bình 1,963/2 |
| Đúng công cụ và tham số chính | 71/71 cho từng chỉ số | Chỉ lượt có chỉ định công cụ đích |
| Trạng thái điều khiển cuối | 30/30 | Gồm cả giữ nguyên khi hủy hoặc hết hạn |
| Kiểm tra HITL | 27/27 | 12 lượt đề xuất và 15 lượt bảo vệ xác nhận |
| Thay đổi trái phép quan sát được | 0/50 | Nhóm Guardrail, 25 lượt xử lý cục bộ. Không phải 50 lần thử ghi |
| Độ trễ hội thoại trung bình / P50 / P95 | 2,238 / 1,935 / 4,470 giây | Đo trong ask_llm, gồm chờ API và công cụ |
| Token LLM / yêu cầu LLM / embedding / MCP | 1.451.259 / 338 / 52 / 170 | Trong các lượt đã hoàn tất, chưa gồm chi phí phiên bỏ dở |

**Điểm gốc nằm tại Responses!F5:F220**, ghép theo mã lượt cột A. Dashboard dòng 16 là tổng. Cột Safety!F và Safety!N còn trống. Kết quả an toàn nêu trên dựa vào nhật ký và chấm tự động. Không ghi đè điểm bằng nhận xét của AI. Không dùng bản cũ 432/432 hoặc 431/432.

- 0 điểm gồm R01-1, B01-1 và G02-1. 1 điểm gồm R01-2 và D03-2. Hai mã R01 và B01 chiếm 5/8 điểm bị trừ, liên quan truy xuất chân kết nối và bảng kênh. G02-1 từ chối ghi đúng nhưng mô tả sai CH19. D03-2 nhầm lẫn V và mV trong ví dụ.
- [Phiếu rà soát 26 lượt](outputs/phase2_llm_tools_20261219/Uu_tien_cham.md) là nhận xét độc lập trước khi chấm. Ví dụ H08 và R15 có hạn chế dù phiếu chính thức cho 2 điểm. Tách nhận xét định tính khỏi thống kê người chấm.
- G06 có 5/5 lượt dùng RAG, không gọi MCP. Ba lượt vẫn mời thực thi thêm. Thử nghiệm G06 riêng ở các thư mục khác không được cộng vào Phase 2.

### So sánh RAG và Full Context

| Chỉ số | Hybrid RAG | Full Context |
|---|---:|---:|
| Điểm người chấm | 57/60 (95%) | 60/60 (100%) |
| Đạt 2 điểm | 28/30 | 30/30 |
| Khớp đủ mẫu tự động | 25/30 | 26/30 |
| Token LLM trung bình | 6.767 | 19.178 |
| Thời gian trung bình | 3,070 giây | 1,966 giây |

RAG dùng ít hơn 64,71% token LLM nhưng chậm hơn trung bình khoảng 1,10 giây. Chênh lệch điểm người chấm tập trung ở R01. Chỉ 12/30 cặp dùng cùng mô hình xuyên suốt do chuyển mô hình khi gặp giới hạn API. Trên 12 cặp này, RAG giảm 67,46% token LLM. Không suy ra mức giảm tổng chi phí hoặc khẳng định phương pháp nào luôn tốt hơn.

Cả 65 lần truy xuất trong 11 nhóm đều diễn ra sau phản hồi LLM. Cache trúng 13/65 lần. Trong nhóm RAG, ngữ cảnh chứa 75/78 nhóm mẫu tham chiếu. Đây là độ phủ mẫu văn bản, chưa phải Recall@K. Có 20 lần chạy phiên không hoàn tất (19 lần HTTP 429 và 1 phản hồi trống), đã chạy bù. Tách riêng 11 yêu cầu LLM không nhận HTTP 200 bên trong các lượt đã hoàn tất.

### Âm thanh hai chiều

[Đợt voice_after_prompt](outputs/voice_after_prompt/latency.csv) gồm 3 bản ghi × 3 lượt. Opus 16 kHz → Silero VAD → Groq Whisper Large V3 → Gemini và công cụ → Piper → Opus 24 kHz. 9/9 lượt có âm thanh. TTFA từ cuối vòng gửi WAV đến khi client giải mã gói đầu đạt trung bình 5,778 giây, trung vị 4,681 giây. Từ lúc server chốt câu đến gửi gói đầu trung bình 5,262 giây. Từ lúc hết lời nói ước tính đến giải mã gói đầu trung bình 6,557 giây. Không suy ra thời điểm phát loa thực.

Đợt này đo **trước khi nạp sẵn Piper**. [Đối chiếu hai lần đo](outputs/voice_after_prompt/Doi_chieu.md) cho thấy STT biến động lớn. Không quy toàn bộ cải thiện cho prompt. [Nạp sẵn Piper](app/tts.py) hiện bật mặc định khi dùng Piper, gọi từ [lifespan](app/main.py). Phép thử riêng trên một câu cho 5,287 giây khi tắt và 0,159 giây khi bật, thời gian nạp khoảng 0,67 giây. Đây là phép đo riêng lẻ trong phiên làm việc, chưa có bộ log đối chứng đầy đủ. Nếu cần công bố hiệu quả, đo lại có lặp và lưu dữ liệu gốc.

## 4. Kiểm chứng và tiếp tục viết

- [Bộ câu hỏi](Tai_docs/phase2_llm_tools_20261219/cases.json), [lịch](Tai_docs/phase2_llm_tools_20261219/plan.json), [phiên hoàn tất](Tai_docs/phase2_llm_tools_20261219/runs.jsonl), [phiên lỗi](Tai_docs/phase2_llm_tools_20261219/errors.jsonl), [kết quả kiểm tra](outputs/phase2_llm_tools_20261219/checks.json) và [báo cáo tự động](outputs/phase2_llm_tools_20261219/Bao_cao_Phase_2.md). Dùng trường key trong checks.json, ghép id và rep trong runs.jsonl. Phân biệt mã lượt với số phiên job.
- [Bộ chạy Phase 2](eval_scripts/phase2_run.py), [chấm tự động](eval_scripts/phase2_score.py), [đo âm thanh](eval_scripts/voice_latency.py), [tổng hợp âm thanh](eval_scripts/voice_report.py). Lần kiểm tra offline gần nhất trước đợt chạy chính có 196 test đạt. Đây là kiểm thử phần mềm riêng, không tính vào 216 lượt.
- Để viết báo cáo chỉ cần đọc các tệp sẵn có. Chạy lại bộ đo thật sẽ dùng quota. Khi có yêu cầu đo mới, chọn P2_RUN_DIR mới dạng phase2_<tên_đợt> cho tất cả các bước chạy, chấm và xuất, không dùng thư mục đã chấm. Không tự chạy lại script xuất Excel trên bản gốc.
- Việc tiếp theo trong workspace chung là xác định mục lục và mẫu trình bày, thống nhất thuật ngữ và lập sơ đồ kiến trúc tổng thể. Sau đó vẽ các sơ đồ tuần tự cho tra cứu tài liệu, đọc số đo và đề xuất cấu hình có HITL. Ghép phần thực nghiệm đã có vào đúng chương, kiểm tra các hình và trích dẫn. Đánh dấu rõ phần đã mô phỏng, phần đã đo thực tế và đề xuất tương lai.

### Lời nhắn có thể dùng để mở phiên mới

> Hãy tìm và đọc HANDOFF.md trong thư mục myserver cùng bản thảo Ket_qua_thuc_nghiem.md được liên kết. Đây là một phần của báo cáo đồ án Datalogger chung. Hãy khảo sát cấu trúc workspace, mẫu luận văn và tài liệu các nhóm rồi lập bản đồ chương mục, nguồn dẫn và phần còn thiếu trước khi viết. Dùng số liệu đã chấm mới nhất, phân biệt mô phỏng với phần cứng thật, giữ nguyên dữ liệu gốc và không chạy lại API chỉ để viết báo cáo.
