# KẾ HOẠCH & ĐẶC TẢ KỸ THUẬT: SELF-HOSTED AI DATALOGGER SERVER (`myserver`)

> **Tài liệu thiết kế & lộ trình triển khai độc lập cho phần Người 2 (Tài – Tầng 4 & 5)** trong Đồ án Tốt nghiệp (ĐATN): Hệ thống Datalogger công nghiệp STM32 + ESP32-S3 tích hợp Trợ lý AI Giọng nói, RAG & Kiểm soát Ảo giác.
>
> **Nguyên tắc cốt lõi:** Tự xây dựng 100% mã nguồn server riêng bằng **Python (FastAPI)** (chạy trực tiếp bằng Python `venv` cho bản demo ban đầu, có thể đóng gói Docker sau khi hoàn thiện), không phụ thuộc vào mã nguồn hay Cloud bên ngoài, **tuân thủ đúng giao thức mạng/âm thanh của hệ thống Datalogger Host trên ESP32-S3** để kết nối thông suốt với phần cứng.

---

## 1. MỤC TIÊU BÀI TOÁN

1. **Tự chủ hoàn toàn Backend AI:** Nhận kết nối trực tiếp từ ESP32-S3 (qua OTA HTTP + WebSocket), xử lý luồng âm thanh 2 chiều (VAD $\rightarrow$ ASR $\rightarrow$ LLM $\rightarrow$ TTS $\rightarrow$ Opus 60ms).
2. **Hướng dẫn người dùng sử dụng Datalogger:** Tích hợp kho tri thức **RAG** (tài liệu vận hành, menu 16 nút, các state `INIT`, `IDLE`, `LOGGING`, `CONFIG MENU`, `DIAGNOSIS ERROR`, `OTA_STATE`, datasheet cảm biến, quy trình hiệu chuẩn).
3. **Tương tác & Điều khiển thiết bị thời gian thực:** Thông qua **MCP / Function Calling**, AI có thể:
   - Đọc giá trị cảm biến trực tiếp từ STM32 (`read_live_channels()`).
   - Kiểm tra mã lỗi, trạng thái phần cứng (`get_error_registers()`) và tra cứu hướng dẫn sửa lỗi từ RAG.
   - Đề xuất chỉnh sửa thông số kênh đo (`propose_channel_config()`) kèm lớp kiểm tra giới hạn vật lý (Guardrail) và xác nhận 2 bước (Preview trên LCD HMI + người dùng bấm `[OK]` hoặc nói *"đồng ý"*).
   - Kích hoạt hiệu chuẩn cảm biến (`trigger_calibration()`).
4. **Lưu trữ Telemetry & Web Dashboard:** Nhận dữ liệu cảm biến đẩy lên từ ESP32-S3 (kể cả dữ liệu đẩy bù Store-and-Forward khi mất mạng), lưu Database và hiển thị lên giao diện Web quản trị.

---

## 2. KIẾN TRÚC TỔNG THỂ HỆ THỐNG

```mermaid
flowchart LR
    subgraph Hardware ["Phần cứng tại biên (Người 1 & Người 3)"]
        STM32["STM32 Datalogger<br/>(Sensors, LCD HMI, SD Card)"]
        ESP32["ESP32-S3<br/>(Mic/Loa I2S, Wi-Fi, SPI Master)"]
        STM32 <-->|"SPI DMA + IRQ"| ESP32
    end

    subgraph MyServer ["myserver - FastAPI (Người 2)"]
        Gateway["FastAPI Server (:8000 / :8003)<br/>OTA + WebSocket Voice + Telemetry API"]
        AudioPipe["Voice Pipeline<br/>VAD -> ASR -> LLM -> TTS -> Opus 60ms"]
        Guardrail["Safety Guardrail &<br/>Anti-Hallucination Layer"]
        RAG["RAG Engine<br/>(ChromaDB + Embeddings)"]
        DB[("SQLite / PostgreSQL<br/>Telemetry, Logs, Config, OTA")]
        WebUI["Web Dashboard (:8080)<br/>Biểu đồ, Config, Logs"]
    end

    ESP32 <-->|"WebSocket (Opus Audio + JSON + Device MCP)"| Gateway
    ESP32 -->|"HTTP POST (Telemetry / Error Logs)"| Gateway
    Gateway <--> AudioPipe
    AudioPipe <--> Guardrail
    Guardrail <--> RAG
    Gateway <--> DB
    WebUI <--> Gateway
```

---

## 3. ĐẶC TẢ GIAO THỨC GIAO TIẾP VỚI ESP32-S3 (BẮT BUỘC TUÂN THỦ)

Để firmware ESP32-S3 (nền tảng `Datalogger Host`) kết nối được với `myserver` mà chỉ cần đổi URL trong firmware, server tự viết **phải** tuân thủ chính xác các bản tin sau:

### 3.1. Bắt tay OTA (HTTP)
- **Endpoint:** `POST /datalogger-host/ota/` (thêm `GET /datalogger-host/ota/` để kiểm tra sức khỏe).
- **Headers từ ESP32:** `Device-Id` (MAC address), `Client-Id`.
- **JSON Response trả về cho ESP32:**
  ```json
  {
    "server_time": { "timestamp": 1794156078565, "timezone_offset": 420 },
    "firmware": { "version": "1.0.0", "url": "" },
    "websocket": { "url": "ws://<SERVER_LAN_IP>:8000/datalogger-host/v1/", "token": "", "version": 1 }
  }
  ```

### 3.2. Kết nối WebSocket & Bắt tay `hello`
- **Endpoint:** `ws://<SERVER_IP>:8000/datalogger-host/v1/`
- **Bước 1 – Client gửi `hello`:**
  ```json
  {
    "type": "hello",
    "version": 3,
    "audio_params": { "format": "opus", "sample_rate": 16000, "channels": 1, "frame_duration": 60 },
    "features": { "mcp": true, "aec": true }
  }
  ```
- **Bước 2 – Server phản hồi `hello` (kèm `session_id`):**
  ```json
  {
    "type": "hello",
    "version": 1,
    "transport": "websocket",
    "session_id": "<uuid>",
    "audio_params": { "format": "opus", "sample_rate": 24000, "channels": 1, "frame_duration": 60 }
  }
  ```

### 3.3. Luồng Âm thanh Đầu vào (ESP32 $\rightarrow$ Server)
- Client gửi bản tin JSON điều khiển trạng thái thu âm:
  - `{"session_id": "...", "type": "listen", "state": "start", "mode": "auto"}` (bắt đầu nói).
  - Liên tục các **Binary WebSocket Frames** chứa gói tin **Opus** (16kHz, mono, 60ms/frame).
  - `{"session_id": "...", "type": "listen", "state": "stop"}` (dừng nói $\rightarrow$ kích hoạt ASR).
  - Hoặc `{"session_id": "...", "type": "listen", "state": "detect", "text": "..."}` (gửi trực tiếp văn bản hoặc wake-word).

### 3.4. Luồng Âm thanh Đầu ra (Server $\rightarrow$ ESP32)
1. Bắt đầu phát: `{"type": "tts", "state": "start", "session_id": "..."}`
2. Từng câu văn bản (để hiển thị lên màn hình/UI): `{"type": "tts", "state": "sentence_start", "text": "...", "session_id": "..."}`
3. Gửi các **Binary WebSocket Frames** chứa gói **Opus** (đã mã hóa từ PCM của TTS).
   - **Quy tắc sống còn:** Phải có bộ điều tốc (Rate Controller) gửi đều đặn mỗi **60ms / frame** (trừ 2 frame tiền đệm đầu tiên), tránh dồn gói gây tràn RAM/jitter buffer trên ESP32.
4. Kết thúc phát: `{"type": "tts", "state": "stop", "session_id": "..."}`

### 3.5. Giao thức Device MCP (JSON-RPC 2.0 qua WebSocket)
Sau khi bắt tay `hello`, nếu `features.mcp == true`:
1. Server gửi `initialize`:
   ```json
   {"session_id": "...", "type": "mcp", "payload": {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "myserver", "version": "1.0.0"}}}}
   ```
2. Server gửi `tools/list` để lấy danh sách công cụ phần cứng mà ESP32-S3 hỗ trợ.
3. Khi LLM quyết định gọi công cụ (VD: `read_live_channels`), Server gửi `tools/call` qua WebSocket xuống ESP32-S3, chờ ESP32-S3 giao tiếp SPI với STM32 và trả về `result` có cùng `id`.

---

## 4. THIẾT KẾ CÁC MODULE NGHIỆP VỤ CỦA `myserver`

### 4.1. Hợp đồng Bộ công cụ Datalogger (MCP Tools Contract)
| Tên Tool | Nơi thực thi | Tham số & Nhiệm vụ |
| :--- | :--- | :--- |
| `read_live_channels` | Device MCP (ESP32 $\rightarrow$ STM32) | Đọc giá trị tức thời (sau lọc nhiễu & calib) của các kênh cảm biến. |
| `get_error_registers` | Device MCP (ESP32 $\rightarrow$ STM32) | Quét thanh ghi lỗi STM32 (lỗi cảm biến, đứt dây, SD card, quá ngưỡng). |
| `propose_channel_config` | Device MCP (ESP32 $\rightarrow$ STM32) | Gửi cấu hình mới (`channel`, `sensor_type`, `calib_a`, `calib_b`, `sample_ms`, `min_warn`, `max_warn`) để hiển thị Preview trên LCD (`CONFIG AI`), chờ user bấm `[OK]`. |
| `trigger_calibration` | Device MCP (ESP32 $\rightarrow$ STM32) | Kích hoạt quy trình hiệu chuẩn điểm chuẩn trên STM32. |
| `search_datalogger_manual` | Server RAG Tool (`myserver`) | Truy vấn Vector DB tìm hướng dẫn sử dụng, ý nghĩa mã lỗi và cách sửa. |

### 4.2. Kho tri thức RAG & Kiểm soát Ảo giác (Anti-Hallucination & Guardrail)
- **Tài liệu nạp vào Vector DB (ChromaDB):**
  - Tài liệu hướng dẫn vận hành 16 nút bấm và cây menu LCD (`GENERAL`, `SYSTEM`, `DIGITAL I/O`, `TEST`, `WIFI/DEVICE`, `DATA SERVER`).
  - Bảng ánh xạ chân I/O STM32 (chân nào hỗ trợ ADC, I2C, RS485/UART, PWM/GPIO).
  - Bảng mã lỗi thực tế & quy trình khắc phục từng bước.
  - Datasheet cảm biến & hướng dẫn hiệu chuẩn.
- **Hai lớp Guardrail bắt buộc:**
  1. **Prompt Guardrail:** Chỉ thị hệ thống ép LLM **bắt buộc** gọi `search_datalogger_manual` khi trả lời hướng dẫn/sửa lỗi và gọi `read_live_channels` / `get_error_registers` khi trả lời trạng thái mạch. Không tự suy diễn ngoài kết quả tool.
  2. **Code-level Guardrail (Pydantic Validator):** Mọi tham số trước khi gửi xuống `propose_channel_config` đều phải qua hàm kiểm tra giới hạn vật lý (VD: `sample_ms >= 100`, `min_warn < max_warn`, chân I/O hợp lệ). Nếu sai, Server chặn lại và yêu cầu LLM giải thích cho người dùng.

### 4.3. Nhiệm vụ của Database (SQLite / PostgreSQL + ChromaDB)
1. **Relational / Time-Series DB (SQLite cho giai đoạn đầu $\rightarrow$ PostgreSQL sau):**
   - `devices`: Lưu `device_id`, trạng thái `ONLINE`/`OFFLINE`, `last_heartbeat`.
   - `telemetry_data`: Lưu dữ liệu cảm biến theo thời gian thực và dữ liệu đẩy bù từ SD Card (`Store-and-Forward`).
   - `error_logs`: Lưu lịch sử mã lỗi STM32, cảnh báo vượt ngưỡng, sự kiện `STM32_RECOVERY` (Hard Reset).
   - `config_history`: Audit log lưu lịch sử thay đổi cấu hình kênh đo (ai sửa, thông số cũ/mới, trạng thái xác nhận).
   - `firmware_releases`: Quản lý phiên bản `.bin` phục vụ `FIRMWARE_OTA` cho ESP32-S3 và STM32.
2. **Vector DB (ChromaDB):** Lưu embedding tài liệu kỹ thuật phục vụ RAG.

---

## 5. CẤU TRÚC THƯ MỤC DỰ ÁN `myserver`

```text
myserver/
├── README.md                     # Tài liệu kế hoạch & đặc tả này
├── requirements.txt              # fastapi, uvicorn, websockets, httpx, opuslib/pyogg/av, edge-tts, chromadb, pydantic...
├── .env.example                  # GROQ_API_KEY, GEMINI_API_KEY, SERVER_IP, DB_URL
├── app/
│   ├── main.py                   # Điểm khởi động FastAPI (HTTP OTA + WebSocket + Telemetry API)
│   ├── config.py                 # Đọc biến môi trường & cấu hình
│   ├── protocol/                 # Giao thức Datalogger Host: OTA handler, WS session, Opus 60ms rate controller
│   ├── ai/                       # Pipeline: VAD (Silero), ASR (Groq Whisper), LLM (Gemini/Groq), TTS (EdgeTTS)
│   ├── mcp/                      # Device MCP Manager (JSON-RPC) + Server MCP Tools
│   ├── rag/                      # ChromaDB indexer & search_datalogger_manual
│   ├── guardrail/                # Pydantic validator kiểm tra giới hạn vật lý Datalogger
│   └── db/                       # SQLite/PostgreSQL models & Telemetry CRUD
├── knowledge_base/               # Thư mục chứa file .md/.pdf tài liệu hướng dẫn Datalogger & bảng mã lỗi
└── simulator/
    └── esp32_simulator.py        # Script Python giả lập ESP32-S3 + STM32 (Mic/Loa PC + Mock MCP Tools)
```

---

## 6. LỘ TRÌNH THỰC HIỆN TỪNG BƯỚC (TỪ TỪ, CHẮC CHẮN)

### Giai đoạn 1: Nền tảng Voice Server & Giả lập ESP32-S3 (Mục tiêu hôm nay)
- [x] Tạo môi trường ảo Python (`.venv`), `requirements.txt`, `.env.example` (bỏ qua Docker cho bản demo ban đầu, chạy trực tiếp trên máy với Python 3.13 & `ffmpeg` đã có sẵn).
- [ ] Viết `app/main.py` với 2 endpoint tối thiểu:
  - `POST /datalogger-host/ota/` (cấp địa chỉ WebSocket).
  - `WS /datalogger-host/v1/` (nhận `hello`, nhận audio Opus/PCM $\rightarrow$ Groq Whisper ASR $\rightarrow$ Gemini/Groq LLM $\rightarrow$ EdgeTTS $\rightarrow$ mã hóa Opus $\rightarrow$ gửi đều nhịp 60ms).
- [ ] Viết `simulator/esp32_simulator.py`: Giả lập ESP32-S3 trên PC (thu âm Micro máy tính gửi lên `myserver` và phát âm thanh phản hồi ra loa) để kiểm chứng đàm thoại giọng nói 2 chiều mượt mà.

### Giai đoạn 2: Tích hợp Device MCP Giả lập (Tương tác Datalogger)
- [ ] Cài đặt luồng JSON-RPC 2.0 (`initialize`, `tools/list`, `tools/call`) trên `myserver` và `esp32_simulator.py`.
- [ ] Bổ sung mock thanh ghi cảm biến & mã lỗi STM32 vào simulator để thử nghiệm: Hỏi bằng giọng nói *"Đọc nhiệt độ hiện tại"* / *"Kiểm tra xem máy có lỗi gì không"* $\rightarrow$ AI gọi tool xuống simulator và đọc kết quả trả về.

### Giai đoạn 3: Kho tri thức RAG & Guardrail Chống ảo giác
- [ ] Soạn bộ tài liệu mẫu vào `knowledge_base/` (hướng dẫn menu, mã lỗi, quy trình calib).
- [ ] Tích hợp **ChromaDB** + tool `search_datalogger_manual`.
- [ ] Viết lớp **Guardrail** kiểm tra giới hạn vật lý cho `propose_channel_config` + cơ chế xác nhận 2 bước.

### Giai đoạn 4: Database, Telemetry API, Web Dashboard & Nối mạch thật
- [ ] Dựng Database (SQLite/PostgreSQL) lưu Telemetry, Error Logs, Config History.
- [ ] Xây dựng Web Dashboard hiển thị dữ liệu cảm biến real-time & form cấu hình từ xa.
- [ ] Phối hợp Người 3 trỏ URL OTA/WebSocket trên firmware `smart-device-esp32` về `myserver` để chạy trên phần cứng STM32 + ESP32-S3 thật.

