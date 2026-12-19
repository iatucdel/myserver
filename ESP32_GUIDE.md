# HƯỚNG DẪN TÍCH HỢP FIRMWARE ESP32-S3 VỚI SERVER `Datalogger Host` (`myserver`)

Tài liệu này mô tả đầy đủ giao thức mạng, định dạng âm thanh Opus, chuỗi bản tin JSON và máy trạng thái mà firmware **ESP32-S3** cần tuân thủ để kết nối trực tiếp với `myserver`.

> **Tham chiếu code chạy thật:** Có thể xem trực tiếp simulator chuẩn của hệ thống tại [ESP32/ws_client.py](ESP32/ws_client.py) và [ESP32/main.py](ESP32/main.py).

---

## 1. Cấu hình mạng & Khởi động Server trên Laptop

1. **Cùng mạng LAN / Wi-Fi:** ESP32-S3 và laptop chạy `myserver` phải dùng chung router Wi-Fi (hoặc ESP32 nối vào Wi-Fi Mobile Hotspot phát từ laptop). **Không** dùng `127.0.0.1` hay `localhost` trên ESP32.
2. **Chạy server:**
   ```powershell
   .\.venv\Scripts\python.exe -m app.main
   ```
   Server mặc định lắng nghe `0.0.0.0:8000` (cả HTTP OTA lẫn WebSocket).
3. **Mở Windows Firewall cổng `8000` TCP** (chạy PowerShell bằng Administrator nếu ESP32 bị timeout):
   ```powershell
   New-NetFirewallRule -DisplayName "Datalogger Host Server 8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow
   ```
4. **Kiểm tra nhanh từ trình duyệt laptop:** Mở `http://127.0.0.1:8000/datalogger-host/ota/` để xem JSON trả về và IP LAN trong trường `websocket.url`.

---

## 2. Luồng kết nối 2 bước (OTA HTTP $\rightarrow$ WebSocket)

```mermaid
sequenceDiagram
    participant E as ESP32-S3
    participant S as myserver (:8000)

    E->>S: 1. POST http://<IP_LAN>:8000/datalogger-host/ota/ (Device-Id, Client-Id)
    S-->>E: 200 JSON { websocket: { url: "ws://<IP_LAN>:8000/datalogger-host/v1/", version: 1 } }

    E->>S: 2. WebSocket Connect ws://<IP_LAN>:8000/datalogger-host/v1/ (Header: Device-Id)
    E->>S: JSON {"type": "hello", ...}
    S-->>E: JSON {"type": "hello", "session_id": "...", "audio_params": {sample_rate: 24000}}
```

### Bước 1: HTTP OTA Bootstrap (`/datalogger-host/ota/`)

- **URL:** `http://<IP_LAN_LAPTOP>:8000/datalogger-host/ota/` (hỗ trợ `POST`, `GET`, `OPTIONS`, có hoặc không có `/` ở cuối).
- **Headers ESP32 gửi lên:**
  - `Device-Id`: Địa chỉ MAC của ESP32 (ví dụ `AA:BB:CC:DD:EE:FF`) — dùng định danh thiết bị trong log/session.
  - `Client-Id`: UUID của thiết bị.
  - `Content-Type`: `application/json`
- **Body JSON (tùy chọn):**
  ```json
  {
    "application": { "version": "1.6.2" },
    "board": { "type": "esp32-s3" }
  }
  ```
- **JSON Server trả về (`200 OK`):**
  ```json
  {
    "server_time": { "timestamp": 1794156078565, "timezone_offset": 420 },
    "firmware": { "version": "1.6.2", "url": "" },
    "websocket": {
      "url": "ws://192.168.1.11:8000/datalogger-host/v1/",
      "token": "",
      "version": 1
    }
  }
  ```
- **Lưu ý quan trọng cho firmware:**
  - Server luôn đặt `firmware.url = ""` và lặp lại đúng `version` ESP32 gửi lên để tránh kích hoạt tải OTA ngoài ý muốn.
  - Server **không** trả trường `activation` nên ESP32 bỏ qua bước kích hoạt và đi thẳng sang WebSocket.
  - `websocket.version = 1`: **Mọi binary WebSocket frame đều là raw Opus packet thuần**, không bọc header `BinaryProtocol2` (16 byte) hay `BinaryProtocol3` (4 byte).

> **Nếu dùng nền tảng firmware `xiaozhi-esp32`:** Chỉ cần cấu hình `Default OTA URL` trong `idf.py menuconfig` (hoặc nhập `ota_url` trong Captive Portal lúc cài Wi-Fi) thành `http://<IP_LAN_LAPTOP>:8000/datalogger-host/ota/`. Firmware sẽ tự đọc `websocket.url` từ JSON trên để nối vào `/datalogger-host/v1/`.

---

### Bước 2: Kết nối WebSocket & Bắt tay `hello` (`/datalogger-host/v1/`)

- **URL:** Lấy từ `websocket.url` (`ws://<IP_LAN_LAPTOP>:8000/datalogger-host/v1/`).
- **Header:** `Device-Id: <MAC_ADDRESS>`
- **ESP32 gửi ngay sau khi mở socket:**
  ```json
  {
    "type": "hello",
    "version": 3,
    "audio_params": {
      "format": "opus",
      "sample_rate": 16000,
      "channels": 1,
      "frame_duration": 60
    },
    "features": { "mcp": false, "aec": false }
  }
  ```
- **Server phản hồi `hello` ACK:**
  ```json
  {
    "type": "hello",
    "version": 1,
    "transport": "websocket",
    "session_id": "<uuid>",
    "audio_params": {
      "format": "opus",
      "sample_rate": 24000,
      "channels": 1,
      "frame_duration": 60
    }
  }
  ```
  ESP32 lưu `session_id` để gắn vào các bản tin điều khiển tiếp theo.

---

## 3. Đặc tả thông số âm thanh Opus (Bắt buộc khớp)

| Chiều truyền | Định dạng | Sample Rate | Kênh | Frame Duration | Ghi chú |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **Uplink (ESP32 $\rightarrow$ Server)** | Raw Opus (Binary WS) | `16000 Hz` | `1` (Mono) | `60 ms` (`960` mẫu / frame) | Nén từ PCM16 I2S Mic |
| **Downlink (Server $\rightarrow$ ESP32)** | Raw Opus (Binary WS) | `24000 Hz` | `1` (Mono) | `60 ms` (`1440` mẫu / frame) | 2 frame tiền đệm đầu gửi liền, sau đó đều nhịp `60 ms/frame` |

---

## 4. Máy trạng thái & Chuỗi bản tin giao tiếp

Hệ thống hoạt động theo cơ chế **1 lượt hỏi / 1 lần kích hoạt (`IDLE` $\leftrightarrow$ `LISTENING`)**:

```
[IDLE: Tắt Mic] ──(Nút nhấn / Wake-word)──▶ Gửi listen start + Bật Mic (stream Opus 16kHz)
       ▲                                                      │
       │  (1) Hỏi xong 1 câu (~1s im lặng sau nói):           │
       │      Server gửi listen stop (utterance_completed)    │
       ├──────────────────────────────────────────────────────┤
       │  (2) Im lặng quá lâu (>= 5000ms chưa nói):           │
       │      Server gửi listen stop (idle_timeout)           │
       ├──────────────────────────────────────────────────────┤
       │  (3) Người dùng bấm dừng tay: gửi listen stop        │
       └──────────────────────────────────────────────────────┘
  * Sau (1), ESP32 TẮT MIC ngay để về IDLE nhưng VẪN GIỮ WebSocket mở
    để nhận bản tin stt + tts (chữ + âm thanh AI trả lời).
```

### 4.1. Bản tin ESP32 gửi lên Server (`Text Frame JSON`)

| Hành động | JSON gửi lên | Ghi chú |
| :--- | :--- | :--- |
| **Bắt đầu nghe** | `{"session_id":"<id>","type":"listen","state":"start","mode":"auto"}` | `mode`: `"auto"` (VAD server tự chốt câu) hoặc `"manual"` (nhấn giữ nút, thả ra mới gửi `stop`). Gửi `start` khi AI đang nói sẽ tự động ngắt phát TTS cũ (barge-in). |
| **Dừng nghe (bằng tay)** | `{"session_id":"<id>","type":"listen","state":"stop"}` | Nếu đang ở `mode: "manual"`, server đẩy toàn bộ buffer đã thu sang STT. |
| **Báo wake-word** *(tùy chọn)* | `{"session_id":"<id>","type":"listen","state":"detect","text":"<từ khóa>"}` | Ghi log sự kiện wake-word; vẫn cần gửi `listen start` để server nhận frame âm thanh. |
| **Ngắt AI đang nói** | `{"session_id":"<id>","type":"abort"}` | Server dừng tổng hợp và ngừng gửi các frame Opus TTS còn lại của lượt hiện tại. |

### 4.2. Bản tin Server gửi xuống ESP32

| Giai đoạn | JSON / Binary nhận về | Hành động khuyến nghị trên ESP32 |
| :--- | :--- | :--- |
| **Chốt xong 1 câu hỏi** | `{"type":"listen","state":"stop","reason":"utterance_completed","session_id":"<id>"}` | **Tắt mic I2S ngay** (về `IDLE`), tiếp tục chờ nhận `stt` và `tts`. |
| **Im lặng quá lâu (`5s`)** | `{"type":"listen","state":"stop","reason":"idle_timeout","session_id":"<id>"}` | **Tắt mic I2S ngay** (về `IDLE`). |
| **Kết quả STT** | `{"type":"stt","text":"...","session_id":"<id>"}` | Hiển thị câu người dùng vừa nói lên LCD/Serial. Nếu `text == ""` là không nghe rõ giọng nói. |
| **Bắt đầu phát TTS** | `{"type":"tts","state":"start","session_id":"<id>"}` | Reset `OpusDecoder(24000 Hz, mono)` và mở loa I2S. |
| **Nội dung AI trả lời** | `{"type":"tts","state":"sentence_start","text":"...","session_id":"<id>"}` | Hiển thị text trả lời của AI lên LCD. |
| **Âm thanh AI** | **Binary WebSocket Frame** (`raw Opus 24kHz, 60ms`) | Giải mã sang PCM16 (`1440` mẫu/frame) đẩy vào FIFO/DMA phát ra loa I2S. |
| **Kết thúc phát TTS** | `{"type":"tts","state":"stop","session_id":"<id>"}` | Chờ xả hết FIFO đệm loa (~100–200ms) rồi tắt loa I2S, giữ ở `IDLE` chờ lượt hỏi tiếp theo. |
| **Lỗi xử lý** | `{"type":"error","message":"...","session_id":"<id>"}` | Hiển thị thông báo lỗi ngắn và giữ trạng thái `IDLE`. |

---

## 5. Lưu ý thực tế khi code firmware ESP32-S3

1. **Không gửi Binary Audio khi server đã báo `listen stop`:** Khi ở trạng thái `IDLE`, mọi binary frame gửi lên đều bị server bỏ qua. Tắt task đọc I2S Mic ngay khi nhận `listen stop` giúp tiết kiệm Wi-Fi và RAM.
2. **Xử lý Barge-in (Ngắt lời AI):** Nếu người dùng bấm nút nói trong lúc loa đang phát TTS, firmware cần:
   - Xóa FIFO loa và tắt I2S Output ngay.
   - Gửi `{"session_id":"<id>","type":"listen","state":"start","mode":"auto"}` (server sẽ tự hủy luồng TTS cũ).
   - Bỏ qua các gói binary audio cũ có thể còn trên đường truyền trước khi nhận `tts start` mới.
3. **Timeout WebSocket trên ESP32:** Thời gian STT + LLM + tổng hợp Gemini TTS cho câu trả lời dài có thể mất `10–25 giây` trước khi frame TTS đầu tiên được gửi xuống; nên đặt timeout nhận WebSocket trên ESP32 tối thiểu `>= 45–60 giây` để tránh tự ngắt kết nối giữa chừng.
4. **Cấu hình trên server (`.env`):**
   - `IDLE_TIMEOUT_MS=5000`: Thời gian im lặng tối đa ở chế độ `auto` trước khi tự về `IDLE`.
   - `TTS_ENABLED=true`: Bật/tắt gửi luồng âm thanh Opus (nếu đặt `false` server chỉ gửi chữ `sentence_start`).
   - `SERVER_PUBLIC_IP=auto`: Tự động lấy IP LAN theo header `Host` mà ESP32 gọi tới, hoặc điền cứng IP LAN nếu máy có nhiều card mạng ảo (VPN/Docker).


## Kiểm thử với ESP32 giả lập

Khi server đang chạy trên máy cục bộ, mở một terminal ở thư mục myserver và chọn một trong hai lệnh.

~~~powershell
.venv/Scripts/python.exe -m ESP32.main --profile bkit --seed 42
.venv/Scripts/python.exe -m ESP32.main --profile water --seed 42
~~~

- bkit là mặc định, chỉ kích hoạt CH1 LM35 khi khởi tạo. Dùng hồ sơ này để thử hỏi dữ liệu không có, ví dụ pH.
- water có năm kênh mô phỏng gồm CH1 nhiệt độ, CH2 độ ẩm, CH3 pH, CH5 TSS và CH6 lưu lượng. Đây là dữ liệu tổng hợp. TSS và lưu lượng không phải các enum cho phép ghi vào firmware.
- Seed cố định chuỗi biến thiên theo lần lấy mẫu. Thời gian hỏi vẫn ảnh hưởng số mẫu và LLM có thể trả lời khác nhau.
- Khi đang chờ, dùng s để xem trạng thái, f để bật hoặc xóa lỗi 0x1003 và o để ngắt hoặc nối lại STM32. ESP32 vẫn duy trì WebSocket khi STM32 ngoại tuyến.
- Dùng a để mô phỏng ENTER, r để mô phỏng BACK. Sau 60 giây, đề xuất hết hạn. Nhấn Enter ở terminal chỉ để bắt đầu hoặc dừng nghe. Dùng q để thoát.

Chạy bộ kiểm thử không cần API bằng lệnh `.venv/Scripts/python.exe -m pytest tests/test_simulator_contract.py -q`. Xem [kết quả WebSocket](Tai_docs/phase1_check/SIMULATOR.md).
