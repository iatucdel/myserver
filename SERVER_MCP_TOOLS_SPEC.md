# Đặc Tả Giao Tiếp MCP Tools cho Server (`myserver` $\leftrightarrow$ ESP32-S3 & STM32)

Tài liệu này mô tả đầy đủ giao thức **MCP (Model Context Protocol - JSON-RPC 2.0)** trên kênh WebSocket `/f3/v1/` của firmware ESP32-S3, tách riêng **Phần 1 (ESP32 Board & Hệ thống)** và **Phần 2 (STM32 Datalogger)** để team server triển khai Function Calling trong `ws_server.py` / `llm.py`.

---

## 0. Giao Thức Vận Chuyển MCP trên WebSocket `/f3/v1/`

### 0.1. Bắt tay ban đầu (`hello`)
Khi mở WebSocket, ESP32 gửi bản tin `hello` có khai báo khả năng MCP:
```json
{
  "type": "hello",
  "version": 1,
  "features": { "mcp": true },
  "transport": "websocket",
  "audio_params": { "format": "opus", "sample_rate": 16000, "channels": 1, "frame_duration": 60 }
}
```
> **Lưu ý trên `myserver/app/ws_server.py`:** Hiện `ws_server.py` chỉ xử lý `hello`, `listen`, `abort`. Cần bổ sung nhánh `elif msg_type == "mcp":` để nhận response JSON-RPC từ ESP32 và gửi request JSON-RPC xuống ESP32.

### 0.2. Khung gói MCP (Envelope) 2 chiều
Mọi thông điệp MCP đi qua WebSocket đều được bọc trong envelope:
```json
{
  "session_id": "<session_id_cua_phien_ws>",
  "type": "mcp",
  "payload": {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "...",
    "params": {}
  }
}
```

### 0.3. Trình tự 3 bước Server gọi xuống ESP32
1. **Bước 1 — `initialize`** (gửi ngay sau khi nhận `hello` của ESP32):
   ```json
   {
     "session_id": "<session_id>",
     "type": "mcp",
     "payload": {
       "jsonrpc": "2.0",
       "id": 1,
       "method": "initialize",
       "params": { "capabilities": {} }
     }
   }
   ```
2. **Bước 2 — `tools/list`** (hỗ trợ phân trang `cursor` nếu payload > 8KB; mặc định chỉ trả tool cho AI, truyền `"withUserTools": true` nếu muốn lấy thêm tool nội bộ `[user]`):
   ```json
   {
     "session_id": "<session_id>",
     "type": "mcp",
     "payload": {
       "jsonrpc": "2.0",
       "id": 2,
       "method": "tools/list",
       "params": { "cursor": "", "withUserTools": false }
     }
   }
   ```
   > Nếu `result.nextCursor` khác rỗng, server gửi tiếp `tools/list` với `"cursor": "<nextCursor>"` cho đến khi không còn `nextCursor`.
3. **Bước 3 — `tools/call`** (khi LLM quyết định gọi 1 tool):
   ```json
   {
     "session_id": "<session_id>",
     "type": "mcp",
     "payload": {
       "jsonrpc": "2.0",
       "id": 3,
       "method": "tools/call",
       "params": {
         "name": "stm32_read_sensors",
         "arguments": {}
       }
     }
   }
   ```
   **Response thành công từ ESP32:**
   ```json
   {
     "session_id": "<session_id>",
     "type": "mcp",
     "payload": {
       "jsonrpc": "2.0",
       "id": 3,
       "result": {
         "content": [{ "type": "text", "text": "{\"temperature\":29.5,...}" }],
         "isError": false
       }
     }
   }
   ```
   **Response lỗi từ ESP32:**
   ```json
   {
     "session_id": "<session_id>",
     "type": "mcp",
     "payload": {
       "jsonrpc": "2.0",
       "id": 3,
       "error": { "message": "Unknown tool: ..." }
     }
   }
   ```

---

## Phần 1: Các MCP Tool của ESP32 (Board, Màn hình, Loa, Hệ thống)

### 1.1. Nhóm Tool cho AI gọi trực tiếp (Trạng thái & Điều khiển phần cứng)

| Tên Tool | Mô tả | Tham số (`arguments`) | Kiểu trả về |
|---|---|---|---|
| `self.get_device_status` | Đọc trạng thái tổng hợp (loa, màn hình, pin, Wi-Fi, nhiệt độ chip) | Không có (`{}`) | JSON string (`audio_speaker`, `screen`, `battery`, `network`) |
| `self.board.get_status` | Đọc chi tiết trạng thái board Waveshare AMOLED (độ sáng, âm lượng, mute, theme, sleep mode, pin, nhiệt độ PMIC, `offline_mode`, `device_state`) | Không có (`{}`) | JSON object chi tiết |
| `self.board.set_brightness` | Chỉnh độ sáng màn hình AMOLED và lưu NVS (tự đồng bộ UI) | `brightness`: `int` (`5`..`100`, bắt buộc) | `true` |
| `self.screen.set_brightness` | Alias chỉnh độ sáng màn hình (tự đồng bộ UI) | `brightness`: `int` (`0`..`100`, bắt buộc) | `true` |
| `self.board.set_volume` | Chỉnh âm lượng loa ES8311 và lưu NVS (tự đồng bộ UI) | `volume`: `int` (`0`..`100`, bắt buộc) | `true` |
| `self.audio_speaker.set_volume` | Alias chỉnh âm lượng loa (tự đồng bộ UI) | `volume`: `int` (`0`..`100`, bắt buộc) | `true` |
| `self.board.set_mute` | Tắt tiếng (`true`) hoặc mở lại mức âm lượng trước đó (`false`) | `muted`: `bool` (bắt buộc) | `true` |
| `self.screen.set_theme` | Đổi giao diện Sáng / Tối | `theme`: `string` (`"light"` hoặc `"dark"`, bắt buộc) | `true` / `false` |
| `self.board.set_sleep_mode` | Bật/tắt chế độ tự động ngủ màn hình khi dùng pin | `enabled`: `bool` (bắt buộc) | `true` |
| `self.board.sleep` | Đưa màn hình vào chế độ ngủ ngay hoặc đánh thức | `wake`: `bool` (mặc định `false`) | `true` |
| `self.system.reconfigure_wifi` | Thoát hội thoại và bật Hotspot cấu hình Wi-Fi (**Cần hỏi xác nhận người dùng trước**) | Không có (`{}`) | `true` |

#### Ví dụ `self.board.get_status` trả về trong `result.content[0].text`:
```json
{
  "brightness": 75,
  "volume": 70,
  "muted": false,
  "theme": "dark",
  "sleep_mode_enabled": true,
  "screen_sleeping": false,
  "battery_level": 88,
  "battery_charging": true,
  "battery_discharging": false,
  "pmic_temperature_c": 34.0,
  "offline_mode": false,
  "device_state": "idle"
}
```

### 1.2. Nhóm Tool `[user]` (Chỉ hiển thị khi `tools/list` truyền `withUserTools: true`)

| Tên Tool | Mô tả | Tham số | Kiểu trả về |
|---|---|---|---|
| `self.get_system_info` | Lấy JSON thông tin chip, MAC, UUID, flash, partition, OTA | Không có | JSON string |
| `self.screen.get_info` | Lấy kích thước màn hình (`width: 368`, `height: 448`, `monochrome: false`) | Không có | JSON object |
| `self.reboot` | Khởi động lại ESP32-S3 sau 1 giây | Không có | `true` |
| `self.upgrade_firmware` | Nâng cấp firmware OTA từ URL file `.bin` | `url`: `string` (bắt buộc) | `true` |
| `self.assets.set_download_url` | Lưu URL tải gói `assets.bin` vào NVS | `url`: `string` (bắt buộc) | `true` |

---

## Phần 2: Các MCP Tool của STM32 Datalogger

ESP32 đóng vai trò cầu nối UART1 (`ComProtocol`, CRC16) xuống STM32F407 và cung cấp **3 MCP tools** cho AI server:

### 2.1. `stm32_read_sensors` — Đọc dữ liệu cảm biến & lỗi mới nhất
- **Tham số:** Không có (`{}`).
- **Hành vi:** Đọc cache telemetry + fault mới nhất được ESP32 poll mỗi `1000 ms` từ STM32 (kèm mô tả lỗi tiếng Việt để LLM không bịa nguyên nhân).
- **Ví dụ `result.content[0].text`:**
  ```json
  {
    "link_state": 3,
    "temperature": 29.4,
    "humidity": 66.2,
    "current_loop_mA": 12.05,
    "timestamp_sec": 1540,
    "logging_state": 1,
    "active_fault_count": 1,
    "faults": [
      {
        "code": 4097,
        "code_hex": "0x1001",
        "code_str": "ERR_LOOP_OPEN",
        "severity": "CRITICAL",
        "name": "Hở mạch vòng dòng 4-20mA",
        "possible_cause": "Đứt dây tín hiệu, lỏng domino đấu nối hoặc mất nguồn cấp cho sensor.",
        "suggested_action": "Kiểm tra lại dây nối kênh analog 4-20mA và nguồn 24VDC cấp cho cảm biến."
      }
    ]
  }
  ```
- **Bảng giá trị `link_state`:**
  - `0`: `BOOT` | `1`: `HANDSHAKE` | `2`: `SYNCING` | `3`: `ONLINE_IDLE` (bình thường) | `4`: `COMMAND_EXEC` | `5`: `DEGRADED` (timeout nhẹ) | `6`: `STM32_RECOVERY` (mất phản hồi kéo dài).

### 2.2. `stm32_get_faults` — Truy vấn danh sách lỗi trực tiếp từ STM32
- **Tham số:** Không có (`{}`).
- **Hành vi:** Gửi lệnh `COMM_CMD_GET_FAULTS (0x03)` trực tiếp xuống STM32 (timeout 1000ms), cập nhật màn hình LCD STM32 sang trang chẩn đoán, và trả về mảng `faults` đã grounding tiếng Việt.
- **Ví dụ `result.content[0].text`:**
  ```json
  {
    "fault_count": 1,
    "faults": [
      {
        "code": 4097,
        "code_hex": "0x1001",
        "code_str": "ERR_LOOP_OPEN",
        "severity": "CRITICAL",
        "name": "...",
        "possible_cause": "...",
        "suggested_action": "..."
      }
    ]
  }
  ```

### 2.3. `stm32_control_datalogger` — Gửi lệnh điều khiển đồng bộ xuống STM32
- **Tham số (`arguments`):**
  - `action` (`string`, mặc định `"ping"`): tên lệnh cần thực thi.
  - `param_int` (`int`, `0`..`65535`, mặc định `0`): tham số số nguyên tùy lệnh.
  - `param_float` (`string`, mặc định `"0.0"`): chuỗi số thực (dùng làm chu kỳ lấy mẫu `ms` cho `set_logging`).
  - `param_str` (`string`, mặc định `""`): chuỗi phụ (dùng `"set"` hoặc `"clear"` cho `inject_fault`).

| `action` | Mã lệnh STM32 | Ý nghĩa tham số | Ví dụ `arguments` |
|---|---|---|---|
| `"ping"` | `0x01` (`PING`) | Kiểm tra kết nối UART với STM32 | `{ "action": "ping" }` |
| `"set_logging"` | `0x05` (`SET_LOGGING_MODE`) | `param_int`: `1` (bật) / `0` (tắt); `param_float`: chu kỳ ms (vd `"1000"`) | `{ "action": "set_logging", "param_int": 1, "param_float": "1000" }` |
| `"clear_faults"` | `0x04` (`CLEAR_FAULTS`) | Xóa toàn bộ lỗi đang active trên STM32 | `{ "action": "clear_faults" }` |
| `"set_backlight"` | `0x07` (`SET_BACKLIGHT`) | `param_int`: `1` (bật đèn LCD STM32) / `0` (tắt) | `{ "action": "set_backlight", "param_int": 1 }` |
| `"inject_fault"` | `0x06` (`INJECT_FAULT_TEST`) | `param_int`: mã lỗi thập phân (vd `4097` = `0x1001`); `param_str`: `"set"` hoặc `"clear"` | `{ "action": "inject_fault", "param_int": 4097, "param_str": "set" }` |
| `"reset_mcu"` | `0x08` (`RESET_MCU`) | Khởi động lại chip STM32 | `{ "action": "reset_mcu" }` |

- **Response trả về:**
  ```json
  {
    "sequence_id": 12,
    "status": 3,
    "result_code": 0,
    "result_msg": "CMD=0x05 ST=0"
  }
  ```
  - **Mã `status` (`CommandResultStatus`):** `0=Queued`, `1=Sent`, `2=AckOk`, `3=AckApplied` (thành công), `4=NackBusy`, `5=NackInvalid`, `6=ErrTimeout`, `7=ErrInternal`, `8=UnknownAfterTimeout`.

### 2.4. Bảng mã lỗi chuẩn hóa (`fault_manager.h`) dùng cho Grounding / `inject_fault`
| Mã Hex | Thập phân (`param_int`) | `code_str` | Mức độ | Ý nghĩa |
|---|---|---|---|---|
| `0x1001` | `4097` | `ERR_LOOP_OPEN` | CRITICAL | Hở mạch vòng dòng 4-20mA (`< 3.6mA`) |
| `0x1002` | `4098` | `ERR_LOOP_OVERCURRENT` | CRITICAL | Quá dòng / chập vòng 4-20mA (`> 21.0mA`) |
| `0x1003` | `4099` | `ERR_I2C_TIMEOUT` | WARNING | Cảm biến môi trường I2C không phản hồi |
| `0x1004` | `4100` | `ERR_OUT_OF_BOUNDS` | WARNING | Nhiệt độ / độ ẩm vượt ngưỡng vật lý |
| `0x2001` | `8193` | `ERR_SD_MISSING` | FATAL | Không nhận diện được thẻ nhớ SD |
| `0x2002` | `8194` | `ERR_SD_WRITE` | FATAL | Ghi file log thất bại / lỗi sector |
| `0x2003` | `8195` | `ERR_SD_FULL` | WARNING | Bộ nhớ thẻ SD đầy (`> 95%`) |
| `0x3001` | `12289` | `ERR_RTC_BAT_LOW` | INFO | Pin backup RTC yếu |
| `0x3002` | `12290` | `ERR_UNDERVOLTAGE` | FATAL | Sụt nguồn trạm (`< 10.5V`) |
| `0x3003` | `12291` | `ERR_DISPLAY_LCD` | WARNING | Màn hình LCD STM32 lỗi |
| `0x4001` | `16385` | `ERR_UART_CRC` | WARNING | Lỗi CRC liên tục trên UART liên kết |
| `0x4002` | `16386` | `ERR_GW_TIMEOUT` | WARNING | Mất keep-alive với ESP32 Gateway |

---

## 3. Thông Điệp Chủ Động Từ ESP32 Lên Server (Ngoài `tools/call`)
Khi STM32 mất heartbeat kéo dài rơi vào `STM32_RECOVERY` trong lúc phiên WebSocket đang mở, ESP32 tự đẩy 1 bản tin MCP:
```json
{
  "session_id": "<session_id>",
  "type": "mcp",
  "payload": { "stm32_recovery": "Bo thu thap du lieu STM32 khong phan hoi" }
}
```
*(Lưu ý: payload này không có `"jsonrpc": "2.0"`, server nên log/cảnh báo riêng nếu nhận được thay vì parse như JSON-RPC response.)*
