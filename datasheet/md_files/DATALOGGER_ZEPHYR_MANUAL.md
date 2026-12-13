# Tài liệu Kỹ thuật & Hướng dẫn Vận hành — Trạm Datalogger Zephyr (BKIT STM32F407)

> **Hệ thống**: Datalogger công nghiệp đa kênh phát triển trên **Zephyr RTOS** cho bo mạch **BKIT STM32F407** (`STM32F407ZGT6`), kết nối với **ESP32-S3 AI Gateway** và máy chủ `myserver`.
> **Lưu ý cho AI Agent**: Tài liệu này dùng để tra cứu kiến trúc hệ thống, phần cứng, giao diện LCD/bàn phím, cơ chế lưu trữ Flash, máy trạng thái FSM và bảng mã lỗi chuẩn của trạm `Datalogger_zephyr-`. Mọi thao tác đọc/điều khiển/cấu hình thực tế phải thực hiện qua **MCP tools**, tuyệt đối không tự sinh khung truyền hex thủ công.

---

## 1. Tổng quan Hệ thống & Kiến trúc Phần mềm Zephyr RTOS

### 1.1. Chức năng cốt lõi của trạm Datalogger Zephyr
Trạm **Datalogger Zephyr (BKIT STM32F407)** là thiết bị thu thập dữ liệu, giám sát cảnh báo và điều khiển tại biên công nghiệp với tối đa **18 cổng vật lý (`CH1..CH18`)**:
- Thu thập đa kênh độc lập: **7 kênh Analog ADC 12-bit** (`CH1..CH7`), **4 kênh Digital Input cách ly Opto** (`CH8..CH11`), **1 kênh RS485 Modbus RTU Master** (`CH15`).
- Điều khiển ngõ ra số (**3 kênh DOUT** `CH12..CH14`: 2 ngõ MOSFET Open-Drain và 1 còi Buzzer cảnh báo).
- Hiển thị trực tiếp trên màn hình **TFT LCD giao tiếp FSMC 16-bit** và nhập liệu tại chỗ qua **bàn phím ma trận 16 nút (`74HC165` SPI1)**.
- Lưu trữ bền vững cấu hình 18 kênh, mã PIN, ngưỡng chống dội và cấu hình Cloud vào **Flash nội Sector 11** bằng thuật toán **Rolling-Slot Wear-Leveling**.
- Kết nối song công với **ESP32-S3 AI Gateway** qua `USART6` (`CH18`, `115200 bps`) hỗ trợ đồng bộ Telemetry động và phê duyệt cấu hình an toàn **Human-in-the-Loop (`0x13 -> 0x93`)**.

### 1.2. Kiến trúc phân lớp mã nguồn (`Datalogger_zephyr-`)
Phần mềm nhúng trên STM32F407 được thiết kế phân tách 3 tầng rõ ràng:
- **Tầng Ứng dụng (`src/main.c`, `src/app/app_fsm.c/.h`)**: Khởi tạo hệ thống, điều phối máy trạng thái hữu hạn phân tầng (**12 trạng thái FSM**) với chu kỳ vòng lặp chính **10 ms** (`k_msleep(10)`) và nhấp nháy đèn **Debug LED (`PE4`) mỗi 500 ms**.
- **Tầng Dịch vụ thuần C99 (`src/services/`)**: Độc lập phần cứng, gồm `channel_manager` (lập lịch lấy mẫu, hiệu chuẩn, kiểm tra cảnh báo, quản lý Flash), `channel_hw_caps` (kiểm tra năng lực phần cứng & xung đột chân), `driver_registry`, `com_protocol` (máy trạng thái giải mã gói tin nhị phân), `fault_manager` (quản lý tối đa 8 lỗi đồng thời), `button_manager` và `keypad_multitap`.
- **Tầng BSP Zephyr (`src/bsp/`)**: Bao đóng trực tiếp các driver thiết bị của Zephyr RTOS (`ADC1`, `GPIO DIN/DOUT`, `USART3 RS485`, `USART6 ESP32`, `SPI1 74HC165`, `STM32 HAL FSMC LCD`).

### 1.3. Hạ tầng RTOS, Stack & Gỡ lỗi SEGGER RTT (`prj.conf`)
- **Stack hệ thống**: `CONFIG_MAIN_STACK_SIZE = 4096` byte, `CONFIG_SYSTEM_WORKQUEUE_STACK_SIZE = 4096` byte; sử dụng `CONFIG_RING_BUFFER=y`, `CONFIG_POLL=y` và `CONFIG_UART_INTERRUPT_DRIVEN=y` để nhận byte UART bằng ngắt và đẩy sang luồng chính xử lý an toàn.
- **Tách biệt hoàn toàn Debug Console qua SEGGER RTT**: Hệ thống đặt `CONFIG_USE_SEGGER_RTT=y`, `CONFIG_LOG_BACKEND_RTT=y` và tắt hẳn UART Console (`CONFIG_UART_CONSOLE=n`) nhằm ngăn log hệ thống gây nhiễu đường truyền `USART6` (ESP32) và `USART3` (RS485).
- **Lệnh biên dịch & nạp firmware**:
  - Build: `west build -b stm32f4_disco .`
  - Flash: `west flash`
  - Xem log thời gian thực: `./scripts/view_rtt.sh`

---

## 2. Sơ đồ Phần cứng & Ngoại vi trên Bo mạch BKIT STM32F407

### 2.1. Kết nối UART giữa STM32F407 và ESP32-S3 AI Gateway (`CH18`)
- **Ngoại vi**: `USART6` ở mức điện áp logic **3.3V** (nối trực tiếp không cần mạch dịch mức).
- **Sơ đồ chân**:
  - `PC6` (`USART6_TX` trên STM32) nối sang chân `RX` của ESP32-S3.
  - `PC7` (`USART6_RX` trên STM32) nối sang chân `TX` của ESP32-S3.
  - Chung `GND` giữa hai bo mạch.
- **Thông số truyền**: **115200 bps, 8N1** (`app.overlay`).
- **Quy tắc bất khả xâm phạm**: `CH18` đại diện cho chính liên kết `USART6` này nên luôn bị khóa ở mức phần mềm lẫn phần cứng; nghiêm cấm bật, tắt hoặc cấu hình lại `CH18`.

### 2.2. Ngoại vi Đo lường & Điều khiển (`CH1` đến `CH17`)
- **Cụm Analog Input (`ADC1`, 12-bit, `Vref = 3.3V`, độ phân giải `~0.806 mV/LSB`)**:
  - `CH1` (`PC2` / `ADC1_IN12`): Cảm biến nhiệt độ **LM35** (`10 mV/°C`) nối trực tiếp (`scale_a = 100.0`, `offset_b = 0.0`).
  - `CH2` (`PC0` / `ADC1_IN10`): Quang trở **LDR GL5528** qua mạch đệm Op-amp LM358 (`U23A`).
  - `CH3` (`PB0` / `ADC1_IN8`): Giám sát áp nguồn qua cầu phân áp `15k / 1.5k` và Op-amp LM358 (`U1A`).
  - `CH4` (`PB1` / `ADC1_IN9`): Cảm biến dòng điện Hall **ACS712-5B** qua Op-amp LM358 (`U1B`).
  - `CH5` (`PC1` / `ADC1_IN11`): Biến trở tinh chỉnh **VR1 10k** qua Op-amp LM358 (`U23B`).
  - `CH6` (`PA4` / `ADC1_IN4`): Cổng mở rộng **Header P11 (Pin 3)** dành cho cảm biến analog ngoài (ví dụ vòng dòng `4-20 mA` qua trở shunt `150 Ω`).
  - `CH7` (`PA5` / `ADC1_IN5`): Cổng mở rộng **Header P11 (Pin 1)** — **dùng chung chân vật lý `PA5` với `CH8`**.
- **Cụm Digital Input cách ly quang (`CH8..CH11`)**:
  - `CH8` (`PA5`): Opto tốc độ cao **HCPL-0630 (`X0`)** — **xung đột chân `PA5` với `CH7`** (không được bật đồng thời `CH7` và `CH8`, nếu vi phạm trạm trả lỗi `0x10 PIN_CONFLICT`).
  - `CH9` (`PA6`): Opto tốc độ cao **HCPL-0630 (`X1`)**.
  - `CH10` (`PC4`), `CH11` (`PC5`): Opto tiêu chuẩn **EL3H7 (`X2`, `X3`)**.
- **Cụm Digital Output (`CH12..CH14`)**:
  - `CH12` (`PE5`): Opto kích MOSFET Open-Drain **NCE6020AK (`Y0`)** kèm đèn báo `LED10`.
  - `CH13` (`PE6`): Opto kích MOSFET Open-Drain **NCE6020AK (`Y1`)** kèm đèn báo `LED11`.
  - `CH14` (`PF8`): Transistor **2SC1815** điều khiển còi **Buzzer** tại trạm.
- **Cụm Truyền thông Công nghiệp & Mở rộng (`CH15..CH17`)**:
  - `CH15` (`USART3`: `PC10` TX, `PC11` RX, `PA15` DE/RE): **RS485 Modbus RTU Master**, tốc độ cố định **9600 bps, 8N1**.
  - `CH16` (`USART1`: `PA9`/`PA10` RS232 DB-9) và `CH17` (`I2C2`: `PB10`/`PB11` Header P10): Đã định tuyến chân phần cứng nhưng firmware hiện tại chưa nạp driver (trả `0x11 UNSUPPORTED_MODE` nếu kích hoạt).

### 2.3. Màn hình TFT LCD (FSMC 16-bit) & Bàn phím Ma trận 16 Nút (`74HC165`)
- **Màn hình TFT LCD giao tiếp song song FSMC 16-bit**:
  - Bus dữ liệu `D0..D15`: `PD14`, `PD15`, `PD0`, `PD1`, `PE7..PE15`, `PD8..PD10`.
  - Chân điều khiển: `PE3` (`FSMC_A19` chọn Thanh ghi/Dữ liệu), `PD4` (`NOE`), `PD5` (`NWE`), `PD7` (`NE1`), `PA8` (`FSMC_BLK` bật/tắt đèn nền LCD), `PC13` (`FSMC_RES` Reset phần cứng LCD).
- **Bàn phím 16 nút quét qua IC dịch bit `74HC165` trên bus `SPI1`**:
  - Chân kết nối: `PB3` (`SPI1_SCK`), `PB4` (`SPI1_MISO`), `PB5` (`SPI1_MOSI`), `PD3` (`BTN_LOAD` chốt dữ liệu song song).
  - Bộ lọc chống rung phím phần mềm: **20 ms** (`BUTTON_DEBOUNCE_TIME_MS = 20`), nhận diện nhấn giữ (**Long Press**) sau **1500 ms** (`BUTTON_LONG_PRESS_TIME_MS = 1500`).

---

## 3. Vận hành Bàn phím Multi-tap, Màn hình FSM & Bảo mật Mã PIN

### 3.1. Cơ chế nhập liệu bàn phím 16 nút (`keypad_multitap`)
Bàn phím 4x4 gồm 10 phím số (`0..9`), phím `*`, phím `#` và 4 phím điều hướng chức năng (`UP`, `DOWN`, `BACK`, `ENTER`). Bộ giải mã tự động chuyển đổi giữa **4 chế độ** theo ngữ cảnh màn hình:
1. **`KEYPAD_MODE_NAV` (Điều hướng)**: Dùng `UP`/`DOWN` di chuyển con trỏ, `ENTER` chọn mục, `BACK` quay lui; các phím `1..9` hoạt động như phím tắt chọn nhanh.
2. **`KEYPAD_MODE_NUMERIC` (Nhập số thực/nguyên tức thời)**: Bấm phím số nhận ngay không trễ; phím `*` dùng để nhập dấu chấm thập phân (`.`), phím `#` đổi dấu âm/dương (`+/-`), phím `BACK` xóa lùi từng ký tự (Backspace), bộ đệm tối đa **64 ký tự**.
3. **`KEYPAD_MODE_TEXT_LOWER` & `KEYPAD_MODE_TEXT_UPPER` (Nhập chuỗi kiểu T9 Multi-tap)**: Dùng khi nhập địa chỉ IP/Host của Cloud Broker; tự động chốt ký tự sau **700 ms** (`KEYPAD_DEFAULT_COMMIT_TIMEOUT_MS = 700`).

### 3.2. Máy trạng thái giao diện 12 trạng thái (`app_fsm`)
Trạm vận hành theo mô hình **Hierarchical FSM** gồm 12 trạng thái:
1. **`FSM_STATE_INIT`**: Hiển thị màn hình khởi động (Boot Logo) trong **5 giây** (`5000 ms`).
2. **`FSM_STATE_HOME_DASHBOARD`**: Màn hình chính giám sát thông số đo các kênh theo trang, hiển thị trạng thái ghi log (`REC`/`STOP`) và kết nối AI. Khi có lỗi hệ thống, thanh cảnh báo nhấp nháy luân phiên mỗi **2 giây** (`2000 ms`).
3. **`FSM_STATE_AUTH_LOGIN`**: Màn hình yêu cầu nhập **mã PIN (4–6 chữ số)** trước khi vào Menu cài đặt.
4. **`FSM_STATE_MAIN_MENU`**: Menu chính gồm **7 phân hệ**:
   - `1. CHANNEL CONFIG` (Cấu hình kích hoạt, chế độ, đại lượng, đơn vị, `Scale A`, `Offset B`, chu kỳ lấy mẫu `ms`)
   - `2. CLOUD & UPLINK` (Giao thức `MQTT`/`HTTP`/`WEBSOCKET`, `Broker Host/IP`, `Port`, chu kỳ gửi `s`)
   - `3. LOGGING & STORAGE` (Bật/tắt ghi log `REC/STOP`, chu kỳ ghi log `ms`)
   - `4. COMMUNICATION` (Baudrate RS485 Modbus, Baudrate UART ESP32)
   - `5. ALARM & THRESHOLD` (Chọn kênh, `Alarm High`, `Alarm Low`, `Hysteresis`, thời gian chống dội `s`, cảnh báo đứt vòng `4-20mA`)
   - `6. SYSTEM & RTC` (Đổi mã PIN hệ thống, thời gian tắt đèn màn hình, khởi động lại MCU)
   - `7. DIAGNOSTIC & I/O` (Xem danh sách lỗi & chẩn đoán giá trị thô / sau hiệu chuẩn)
5. **`FSM_STATE_SUBMENU_LIST`**, **`FSM_STATE_EDIT_ENUM`**, **`FSM_STATE_EDIT_NUMERIC`**: Duyệt danh sách con và biên tập tham số.
6. **`FSM_STATE_SAVE_CONFIRM`**: Hộp thoại xác nhận lưu thay đổi xuống Flash (`Save changes? [YES/NO]`).
7. **`FSM_STATE_ALARM_POPUP`**: Popup cảnh báo khẩn cấp đè lên màn hình khi phát sinh lỗi nghiêm trọng; bấm phím xác nhận sẽ tạm hoãn (**Snooze**) popup trong **60 giây** (`60000 ms`).
8. **`FSM_STATE_AI_PROPOSAL`**: Popup màu vàng-xanh **`"AI CONFIG PROPOSAL"`** bật lên ngay khi nhận lệnh đề xuất cấu hình `0x13` từ trợ lý AI (tự đánh thức màn hình nếu đang ở chế độ ngủ). Người vận hành bấm **`ENTER`** để chấp nhận (lưu Flash & gửi `0x93 ACCEPTED`) hoặc bấm **`BACK`** để từ chối (gửi `0x93 REJECTED`, mã `0x15`). Quá **60 giây** không thao tác, trạm tự hủy đề xuất và trả mã `0x16 TIMEOUT`.
9. **`FSM_STATE_DIAGNOSTICS_LIVE`**: Hiển thị danh sách lỗi đang hoạt động (tự động mở khi AI gọi `stm32_get_faults` và tự thoát về màn hình cũ sau **30 giây**).
10. **`FSM_STATE_SCREENSAVER_SLEEP`**: Tự động tắt đèn nền LCD (`PA8`) để tiết kiệm điện sau thời gian không thao tác (tùy chọn: **1 phút**, **5 phút** mặc định, **10 phút**, hoặc **Luôn sáng**). Bấm phím bất kỳ để đánh thức màn hình.

### 3.3. Chính sách bảo mật Mã PIN & Chống dò mật khẩu (Anti-Brute-Force)
- **Mã PIN mặc định xuất xưởng**: `"1234"` (độ dài hợp lệ từ **4 đến 6 chữ số** `'0'..'9'`).
- **Khóa bàn phím chống Brute-force**: Tại màn hình `FSM_STATE_AUTH_LOGIN`, nếu nhập sai mã PIN **3 lần liên tiếp**, trạm lập tức khóa cứng bàn phím trong **30 giây** và hiển thị cảnh báo `"KHOA 30S: SAI 3 LAN!"`.
- **Đổi mã PIN từ xa qua AI/MCP (`stm32_set_pin` / `0x20`)**: Bắt buộc cung cấp đúng `current_pin` hiện tại và `new_pin` dài 4–6 chữ số. Nếu sai PIN cũ trạm trả `0x17 COMM_ERR_AUTH_FAIL`; nếu sai định dạng trả `0x18 COMM_ERR_INVALID_PIN_FORMAT`.

---

## 4. Kiến trúc Lưu trữ Flash Nội Sector 11 (Rolling-Slot Wear-Leveling)

### 4.1. Phân vùng Flash & Thuật toán ghi tịnh tiến không cần xóa Sector
- Trạm sử dụng **Sector 11** của Flash nội STM32F407 tại địa chỉ cơ sở **`0x000e0000`**, dung lượng **128 KB (`131072` byte)**.
- Phân vùng 128 KB được chia thành **128 ô cố định**, mỗi ô rộng **`1024` byte (`FLASH_SLOT_SIZE = 1024`)**.
- Mỗi lần lưu cấu hình mới, `channel_manager` tăng `config_version` lên 1 và **ghi nối tiếp (append) vào slot 1024 byte trống kế tiếp** mà không cần xóa cả Sector 128 KB. Chỉ khi ghi hết cả 128 slot, firmware mới thực hiện xóa Sector một lần để quay vòng về slot 0 — giúp giảm hao mòn Flash tới 128 lần và tránh treo CPU khi đang lấy mẫu.

### 4.2. Cấu trúc bản ghi `flash_config_record_t` (640 byte) & Toàn vẹn CRC32
Mỗi bản ghi lưu trong slot 1024 byte có kích thước chuẩn **640 byte** (chia hết cho 8), gồm:
1. **`config_table_header_t` (12 byte)**: `magic_number = 0x55AA2001`, `config_version` (số nguyên 32-bit tăng dần), và `crc32` chuẩn IEEE 802.3 (đa thức `0xEDB88320`).
2. **`channels[18]` (`18 × 32 = 576` byte)**: Mảng cấu hình đầy đủ của 18 kênh vật lý.
3. **`system_pin[8]` (8 byte)**: Chuỗi mã PIN bảo vệ menu.
4. **`cloud_config_t` (40 byte)**: Cấu hình giao thức, host, port và chu kỳ đẩy dữ liệu Cloud.
5. **`alarm_debounce_s` (2 byte)** và **`screensaver_timeout_s` (2 byte)**.

Khi khởi động, STM32 quét toàn bộ 128 slot, kiểm tra `magic_number` cùng `crc32` để khôi phục bản ghi hợp lệ có `config_version` cao nhất. Nếu Flash trắng hoặc hỏng hoàn toàn, trạm tự nạp cấu hình mặc định an toàn.

---

## 5. Bảng Mã Lỗi Hệ thống (`fault_codes.h`) & Chẩn đoán Khắc phục

Bộ `fault_manager` theo dõi đồng thời tối đa **8 mã lỗi đang hoạt động (`FAULT_MAX_ACTIVE_LIST = 8`)**, phân thành 4 nhóm chuẩn hóa 16-bit:

| Mã lỗi (Hex) | Tên định danh (`fault_codes.h`) | Nhóm lỗi | Nguyên nhân vật lý / Điều kiện kích hoạt | Hướng kiểm tra & khắc phục |
|---|---|---|---|---|
| `0x1001` | `FAULT_4_20MA_LOOP_OPEN` | Cảm biến | Dòng vòng `4-20 mA` tụt dưới `< 3.6 mA` | Kiểm tra đứt dây tín hiệu, lỏng domino Header P11 hoặc mất nguồn nuôi cảm biến 24V. |
| `0x1002` | `FAULT_4_20MA_LOOP_OVERCURRENT` | Cảm biến | Dòng vòng `4-20 mA` vượt `> 21.0 mA` | Kiểm tra chạm chập dây tín hiệu, hỏng bộ chuyển đổi transmitter hoặc sai trở shunt. |
| `0x1003` | `FAULT_SENSOR_TIMEOUT` | Cảm biến | Cảm biến không phản hồi đúng hạn | Kiểm tra dây A/B RS485 (`PC10`/`PC11`), nguồn slave Modbus, địa chỉ `slave_id` và baud `9600 8N1`. |
| `0x1004` | `FAULT_SENSOR_DATA_OUT_OF_BOUNDS` | Cảm biến | Giá trị đo sau hiệu chuẩn vượt `alarm_high` / `alarm_low` liên tục `>= alarm_debounce_s` (mặc định 3s) | Kiểm tra môi trường thực tế tại điểm đo, đối chiếu hệ số `scale_a`/`offset_b` hoặc điều chỉnh ngưỡng cảnh báo. |
| `0x2001` | `FAULT_SD_CARD_NOT_DETECTED` | Lưu trữ | Không phát hiện thẻ nhớ SD | Kiểm tra khe cắm thẻ SD và tiếp xúc chân socket. |
| `0x2002` | `FAULT_SD_WRITE_ERROR` | Lưu trữ | Lỗi ghi file log hoặc hỏng sector thẻ SD | Format lại thẻ SD chuẩn FAT32 hoặc thay thẻ nhớ mới. |
| `0x2003` | `FAULT_STORAGE_FULL` | Lưu trữ | Dung lượng lưu trữ đã đầy (`> 95%`) | Sao lưu dữ liệu cũ và dọn trống thẻ nhớ. |
| `0x3001` | `FAULT_RTC_BATTERY_LOW` | Phần cứng | Pin cúc áo backup RTC (`CR2032`) yếu / mất giờ | Thay pin `CR2032` trên bo BKIT STM32F407 và đồng bộ lại thời gian thực. |
| `0x3002` | `FAULT_SUPPLY_UNDERVOLTAGE` | Nguồn điện | Điện áp nguồn cấp trạm sụt dưới `< 10.5V` | Kiểm tra bộ nguồn DC cấp cho tủ trạm và cầu phân áp giám sát nguồn ở `CH3` (`PB0`). |
| `0x3003` | `FAULT_DISPLAY_LCD` | Phần cứng | Lỗi khởi tạo hoặc mất giao tiếp màn hình FSMC LCD | Kiểm tra cáp cắm màn hình TFT LCD trên header FSMC và chân Reset `PC13`. |
| `0x4001` | `FAULT_COMM_UART_PACKET_LOSS` | Giao tiếp | Lỗi sai mã kiểm tra CRC16 lặp lại liên tục trên UART | Kiểm tra nhiễu dây nối `PC6`/`PC7`, đảm bảo chung mass `GND` và đúng tốc độ `115200 bps`. |
| `0x4002` | `FAULT_AI_GATEWAY_TIMEOUT` | Giao tiếp | ESP32-S3 AI Gateway mất phản hồi Keep-alive (`PING/PONG`) | Kiểm tra nguồn ESP32-S3, kết nối Wi-Fi/WebSocket tới `myserver` hoặc thử lệnh `ping` qua `stm32_control_datalogger`. |

Sau khi đã xử lý xong nguyên nhân vật lý, người vận hành có thể xóa cờ lỗi bằng phím `BACK` tại trạm hoặc yêu cầu AI gọi `stm32_control_datalogger(action="clear_faults")`.

---

## 6. Tóm tắt Giao thức Khung nhị phân UART STM32 ↔ ESP32 (`com_protocol.h`)

*(Phần này giúp kỹ sư và AI hiểu cơ chế hoạt động bên dưới firmware ESP32-S3; AI luôn tương tác qua MCP tools, không tự tạo gói hex).*

- **Cấu trúc khung truyền**: `SOF (0xAA 0x55)` + `CMD (1 byte)` + `SEQ (1 byte)` + `LEN (2 byte Little-Endian, tối đa 128 byte)` + `PAYLOAD` + `CRC16-Modbus (2 byte)` + `EOF (0x0D)`.
- **Các nhóm mã lệnh (`comm_cmd_t`)**:
  - Kết nối & chẩn đoán: `0x01/0x81` (`PING`/`PONG`), `0x02/0x82` (Đọc 1 kênh), `0x1A/0x9A` (Đọc Telemetry động tất cả kênh đang bật), `0x03/0x83` (Đọc danh sách tối đa 8 mã lỗi), `0x04` (Xóa lỗi), `0x06` (Giả lập lỗi phục vụ kiểm thử).
  - Vận hành trạm: `0x05` (Bật/tắt chế độ ghi log & chu kỳ), `0x07` (Bật/tắt đèn nền LCD `PA8`), `0x08` (Khởi động lại MCU STM32), `0x18` (Đặt trạng thái ngõ ra `CH12..CH14`), `0x19/0x99` (Đọc trạng thái ngõ ra).
  - Quản lý cấu hình kênh động & NVS: `0x10` (Áp dụng cấu hình trực tiếp 32 byte), `0x11` (Tắt kênh), `0x12/0x92` (Đọc cấu hình kênh), `0x13/0x93` (Đề xuất cấu hình AI chờ xác nhận trên LCD & phản hồi kết quả), `0x15` (Khôi phục mặc định xuất xưởng), `0x16/0x96` (Đọc `config_version` & CRC), `0x17` (Ép lưu cấu hình RAM xuống Flash Sector 11 ngay lập tức).
  - Bảo mật & đồng bộ: `0x20/0xA0` (Đổi mã PIN từ xa), `0x21/0xA1` (Đồng bộ cấu hình Cloud Uplink), `0x80` (`ACK`), `0xFF` (`NACK`).
- **Bảng mã từ chối `NACK` (`comm_err_t`)**:
  - Lỗi khung truyền/hệ thống: `0x01` sai SOF, `0x02` sai CRC16, `0x03` tràn payload (>128B), `0x04` lệnh lạ, `0x05` tham số sai, `0x06` thiết bị đang bận, `0x07` lỗi khởi tạo phần cứng.
  - Lỗi nghiệp vụ kênh & bảo mật: `0x10` xung đột chân `PA5` (`CH7`/`CH8`), `0x11` chế độ chưa hỗ trợ/chưa có driver, `0x12` ngưỡng cảnh báo sai, `0x13` kênh ngoài `1..18`, `0x14` lỗi ghi Flash Sector 11, `0x15` người dùng bấm `BACK` từ chối đề xuất, `0x16` hết hạn 60 giây chờ xác nhận, `0x17` sai mã PIN hiện tại, `0x18` mã PIN mới không thuộc 4–6 chữ số.
