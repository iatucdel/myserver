# AI Channel Configuration Guide — Datalogger STM32F407 (BKIT)

> **Đối tượng đọc**: AI agent & kỹ sư tích hợp trên `myserver`.
> **Mục tiêu**: Từ **datasheet cảm biến** + **tài liệu này** $\Rightarrow$ xác định đúng kênh phần cứng, mode, hệ số hiệu chuẩn và ngưỡng cảnh báo để gọi **MCP tools** (`stm32_config_channel`, `stm32_get_channel_config`, `stm32_control_datalogger`, `stm32_read_sensors`, `stm32_set_pin`).
> **Đóng gói giao thức UART**: Firmware **ESP32-S3** thực hiện tự động việc đóng gói cấu trúc `ChannelConfig_t` (32 byte), tính **CRC16-Modbus** và đóng khung UART (`AA 55 ... 0D`) xuống STM32. **AI tuyệt đối không tự ghép frame hex hay tự tính CRC16 bằng chữ.**

---

## 0. Quy trình chuẩn cho AI (đọc trước tiên)

```text
[1] Đọc datasheet cảm biến  →  xác định: loại tín hiệu (analog V / digital / pulse / Modbus RTU), dải đo, công thức chuyển đổi
[2] Chọn channel_id phù hợp (Bảng §4)  →  kiểm tra mode hỗ trợ + có driver + xung đột chân (CH7/CH8) + cấm CH18
[3] Chọn interface_mode, metric_type, unit_type, calib_type (Bảng §3)
[4] Tính tham số calib (§5): ADC → scale_a / offset_b ;  RS485 → slave_id / function_code / register_addr / scale_factor...
[5] Chọn ngưỡng alarm (§6) và lưu ý quy tắc alarm_low = 0.0
[6] Gọi MCP tool `stm32_config_channel`:
    - Mặc định `apply_mode="proposal"` (0x13: hiện popup trên màn hình STM32 chờ người dùng bấm ENTER/BACK, tối đa 60s)
    - Chỉ dùng `apply_mode="direct"` (0x10) khi người dùng yêu cầu áp dụng trực tiếp
[7] Kiểm tra kết quả tool:
    - Nếu `pending_confirmation=true` / `applied=false`: thông báo người dùng bấm xác nhận trên trạm STM32 (không khẳng định đã áp dụng xong)
    - Sau khi xác nhận hoặc dùng `direct`: kiểm chứng lại bằng `stm32_get_channel_config` và `stm32_control_datalogger(action="read_channel", param_int=channel_id)`
[8] Nếu dùng `apply_mode="direct"` với `flush_nvs=false`: gọi `stm32_control_datalogger(action="flush_config_nvs")` để ghi Flash ngay
```

**Quy tắc an toàn cho AI**
- Nếu datasheet **không đủ** để xác định hệ số (ví dụ không biết hệ số khuếch đại op-amp trên bo) $\Rightarrow$ **hỏi người dùng**, không bịa.
- Mặc định dùng `apply_mode="proposal"` (có người duyệt trên trạm STM32). Chỉ dùng `apply_mode="direct"` khi người dùng yêu cầu tường minh.
- Không bao giờ bật, tắt hay cấu hình **CH18** (đó là đường UART tới chính ESP32).
- Nếu phiên kết nối chưa có tool `stm32_config_channel` trong danh sách MCP tools $\Rightarrow$ báo rõ firmware ESP32 hiện tại chưa hỗ trợ, tuyệt đối không gọi nhầm `set_logging` hay in chuỗi hex giả lập.

---

## 3. Tham số & Bảng mã cấu hình kênh

*(Truyền qua MCP tool `stm32_config_channel` dưới dạng JSON tham số bậc cao; ESP32 tự chuyển đổi sang byte `ChannelConfig_t`.)*

### 3.3. `interface_mode`
| Giá trị | Tên | Driver hiện có? |
|---:|---|:---:|
| 0 | `disabled` (`DISABLED`) | — |
| 1 | `adc` (`ADC_SINGLE`) | ✅ |
| 2 | `digital_in` (`DIGITAL_IN`) | ✅ |
| 3 | `pulse_counter` (`PULSE_COUNTER`) | ⚠️ dùng chung driver DIN — hiện chỉ đọc mức logic 0/1, **chưa đếm xung** |
| 4 | `out_control` (`OUT_CONTROL`) | ✅ |
| 5 | I2C | ❌ (bật $\Rightarrow$ NACK `0x11`) |
| 6 | `rs485` (`RS485`, Modbus RTU master) | ✅ |
| 7 | RS232 | ❌ |
| 8 | UART | ❌ |

### 3.4. `metric_type`
`0` NONE · `1` TEMPERATURE (`temperature`) · `2` HUMIDITY (`humidity`) · `3` CURRENT_4_20MA · `4` VOLTAGE (`voltage`) · `5` PH · `6` SOIL_MOISTURE · `7` PRESSURE · `8` PULSE_COUNT · `9` DIGITAL_STATE

### 3.5. `unit_type`
`0` °C · `1` %RH · `2` mA · `3` V · `4` pH · `5` Bar · `6` ppm · `7` RAW (không đơn vị)

> Không có đơn vị Lux, A, %, kPa… $\Rightarrow$ dùng đơn vị gần nhất hoặc `7` RAW và ghi chú cho người dùng.

### 3.6. `calib_type`
| Giá trị | Ý nghĩa | Áp dụng |
|---:|---|---|
| 0 | NONE — giá trị = raw driver | DIN, DOUT, hoặc ADC muốn xem Volt thô |
| 1 | LINEAR — `value = scale_a × raw + offset_b` | ADC |
| 2 | MODBUS_RTU — giá trị đã nhân `scale_factor` trong driver | **Bắt buộc** cho RS485 |

> ⚠️ RS485 mà đặt `calib_type = 1` $\Rightarrow$ firmware diễn giải sai khối union calib $\Rightarrow$ giá trị rác.

### 3.7. `data_type` (Modbus)
`0` INT16 · `1` UINT16 · `2` FLOAT32 · `3` INT32 · `4` UINT32

### 3.8. `byte_swap_mode` (Modbus) — thứ tự byte nhận trên dây A B C D
| Giá trị | Tên | 32-bit được ghép thành |
|---:|---|---|
| 0 | ABCD | Big-endian chuẩn Modbus |
| 1 | CDAB | Word swap (nhiều PLC/đồng hồ điện) |
| 2 | BADC | Byte swap |
| 3 | DCBA | Little-endian toàn phần |

Với `reg_count = 1`: mode 2/3 đảo 2 byte, mode 0/1 giữ nguyên.

---

## 4. Bản đồ kênh phần cứng (Hardware Capability Table)

`raw` = giá trị driver trả về **trước** khi áp calib.

| CH | Chân | Mode hợp lệ | Phần cứng trên bo | `raw` driver trả về |
|---:|---|---|---|---|
| 1 | PC2 (ADC1_IN12) | 0, 1 | LM35 (10 mV/°C), nối trực tiếp | Volt tại chân, 0..3.3 |
| 2 | PC0 (ADC1_IN10) | 0, 1 | LDR GL5528 + LM358 đệm (U23A) | Volt |
| 3 | PB0 (ADC1_IN8) | 0, 1 | Cầu phân áp 15k/1.5k + LM358 (U1A) | Volt |
| 4 | PB1 (ADC1_IN9) | 0, 1 | ACS712-5B + LM358 (U1B) | Volt |
| 5 | PC1 (ADC1_IN11) | 0, 1 | Biến trở VR1 10k + LM358 đệm (U23B) | Volt |
| 6 | PA4 (ADC1_IN4) | 0, 1 | Header P11 pin 3 — **cổng trống cho cảm biến ngoài** | Volt |
| 7 | PA5 (ADC1_IN5) | 0, 1 | Header P11 pin 1 — **xung đột PA5 với CH8** | Volt |
| 8 | PA5 | 0, 2, 3 | Opto HCPL-0630 X0 — **xung đột PA5 với CH7** | 0.0 / 1.0 |
| 9 | PA6 | 0, 2, 3 | Opto HCPL-0630 X1 | 0.0 / 1.0 |
| 10 | PC4 | 0, 2 | Opto EL3H7 X2 | 0.0 / 1.0 |
| 11 | PC5 | 0, 2 | Opto EL3H7 X3 | 0.0 / 1.0 |
| 12 | PE5 | 0, 4 | MOSFET open-drain NCE6020AK Y0 + LED10 | trạng thái 0/1 |
| 13 | PE6 | 0, 4 | MOSFET open-drain NCE6020AK Y1 + LED11 | trạng thái 0/1 |
| 14 | PF8 | 0, 4 | Buzzer qua 2SC1815 | trạng thái 0/1 |
| 15 | USART3 PC10/PC11, DE/RE PA15 | 0, 6 | RS485 Modbus RTU master, **9600 8N1 cố định** (app.overlay) | đã nhân `scale_factor` |
| 16 | USART1 PA9/PA10 | 0, 7 | RS232 DB-9 | ❌ chưa có driver |
| 17 | I2C2 PB10/PB11 | 0, 5 | Header P10 | ❌ chưa có driver |
| 18 | USART6 PC6/PC7 | 0, 8 | **Link ESP32 — KHÔNG BẬT** | — |

**ADC**: 12-bit, Vref = 3.3 V, gain 1 $\Rightarrow$ độ phân giải $\approx$ 0.806 mV. Điện áp tại chân **không được vượt 3.3 V**.
**Chu kỳ lấy mẫu (`sample_interval_ms`)**: $\ge 50\text{ ms}$ (50..60000 ms; nhỏ hơn $\Rightarrow$ firmware ép về 1000 ms).

> ⚠️ **Hệ số mạch op-amp cho CH2–CH5 chưa có trong code.** Nếu cần giá trị vật lý chính xác (ví dụ Volt nguồn thật ở CH3, Ampe ở CH4), AI phải lấy hệ số từ schematic (`STM32F407ZGT6 Development Board.pdf`) hoặc hỏi người dùng; nếu không có $\Rightarrow$ cấu hình đo Volt thô (`calib_type=1`/`"auto"`, `scale_a="1.0"`, `offset_b="0.0"`, `unit_type="V"`).

---

## 5. Suy ra tham số hiệu chuẩn từ datasheet

### 5.1. ADC (mode `adc`, calib_type LINEAR)

Mô hình: `value = scale_a × V_pin + offset_b`, với `V_pin` (Volt) là điện áp tại chân MCU.

**Bước 1** — Lập chuỗi tín hiệu: `Đại lượng vật lý → [Cảm biến] → V_sensor → [mạch bo: phân áp/op-amp, hệ số G, offset Vo] → V_pin`.

**Bước 2** — Viết `V_pin = G × (k × X + c) + Vo`, rồi giải ngược ra `X = scale_a × V_pin + offset_b`:
- `scale_a = 1 / (G × k)`
- `offset_b = −(G × c + Vo) / (G × k)`

**Bước 3 (cách 2 điểm, ưu tiên khi datasheet cho dải)** — Lấy 2 điểm (V1, X1), (V2, X2) tại chân MCU:
- `scale_a = (X2 − X1) / (V2 − V1)`
- `offset_b = X1 − scale_a × V1`

**Bước 4** — Kiểm tra: dải V_pin phải nằm trong 0..3.3 V. Nếu cảm biến ra 0–5 V/0–10 V mà bo không có phân áp $\Rightarrow$ **cảnh báo người dùng, không cấu hình**.

**Ví dụ tra nhanh**

| Cảm biến | Datasheet | Tính | scale_a | offset_b | metric/unit |
|---|---|---|---:|---:|---|
| LM35 (CH1) | 10 mV/°C, 0 V @ 0 °C | 1/0.01 | 100.0 | 0.0 | 1 / 0 (°C) |
| TMP36 (CH6) | 10 mV/°C, 0.5 V @ 0 °C | X = (V−0.5)/0.01 | 100.0 | −50.0 | 1 / 0 (°C) |
| 4–20 mA qua điện trở shunt 150 Ω (CH6) | V = I × 150 | I(mA) = V/0.150 | 6.6667 | 0.0 | 3 / 2 (mA) |
| Áp suất 4–20 mA $\Rightarrow$ 0–10 bar, shunt 150 Ω | 0.6 V → 0 bar, 3.0 V → 10 bar | 2 điểm | 4.1667 | −2.5 | 7 / 5 (Bar) |
| pH analog 0–3 V $\Rightarrow$ pH 0–14 | 2 điểm (0,0) (3,14) | | 4.6667 | 0.0 | 5 / 4 (pH) |
| Độ ẩm đất điện dung (khô 2.8 V = 0 %, ướt 1.2 V = 100 %) | 2 điểm | | −62.5 | 175.0 | 6 / 7 (RAW) |
| Volt thô (bất kỳ) | — | — | 1.0 | 0.0 | 4 / 3 (V) |

### 5.2. RS485 Modbus RTU (CH15, mode `rs485`, calib_type MODBUS_RTU)

Ánh xạ từ bảng thanh ghi trong datasheet:

| Datasheet ghi | Điền vào tham số `stm32_config_channel` |
|---|---|
| Địa chỉ thiết bị mặc định (Device address) | `modbus_slave_id` |
| "Holding register" / FC 03 | `modbus_fc = 3` |
| "Input register" / FC 04 | `modbus_fc = 4` |
| Địa chỉ thanh ghi (dạng 0-based, ví dụ `0x0001`) | `modbus_reg_addr` (⚠️ nếu datasheet ghi kiểu `30002`/`40002` $\Rightarrow$ trừ 30001/40001) |
| Giá trị 16-bit có dấu (nhiệt độ âm được) | `modbus_reg_count=1, modbus_data_type=0` |
| Giá trị 16-bit không dấu | `modbus_reg_count=1, modbus_data_type=1` |
| Float 32-bit | `modbus_reg_count=2, modbus_data_type=2` + `modbus_byte_swap` theo datasheet |
| "Giá trị × 10" / "đơn vị 0.1" | `modbus_scale = "0.1"` |
| "Giá trị × 100" | `modbus_scale = "0.01"` |

**Ràng buộc**: baud **9600 8N1 cố định** $\Rightarrow$ nếu cảm biến khác baud phải đổi cảm biến về 9600. Mỗi CH15 chỉ đọc **1 giá trị** (1 thanh ghi/1 cặp thanh ghi).

Ví dụ cảm biến nhiệt-ẩm XY-MD02 / SHT20 RS485 (thông dụng): slave 1, FC 04, reg `0x0001` = nhiệt độ ×10 (INT16), reg `0x0002` = độ ẩm ×10 $\Rightarrow$ cấu hình nhiệt độ: `modbus_slave_id=1, modbus_fc=4, modbus_reg_addr=1, modbus_reg_count=1, modbus_data_type=0, modbus_byte_swap=0, modbus_scale="0.1"`. *(Luôn đối chiếu datasheet cụ thể.)*

### 5.3. Digital In / Pulse (CH8–CH11) và Digital Out (CH12–CH14)
- `calib_type = 0`, `metric_type = 9` (DIGITAL_STATE), `unit_type = 7` (RAW).
- Tham số calib để mặc định (`scale_a = "1.0"`, `offset_b = "0.0"`).
- DOUT: cấu hình chỉ khai báo kênh; bật/tắt thực tế bằng `stm32_control_datalogger(action="set_output", param_int=<12..14>, param_str="on"/"off")`.

---

## 6. Ngữ nghĩa cảnh báo (alarm)

Áp dụng trên **giá trị sau calib** (`channel_manager.c`):

- Cảnh báo chỉ hoạt động khi `alarm_high > alarm_low`. Muốn **tắt hoàn toàn** $\Rightarrow$ `alarm_low = "0.0"`, `alarm_high = "0.0"`.
- Vào trạng thái báo động khi `value ≥ alarm_high`, hoặc `value ≤ alarm_low` **với điều kiện `alarm_low ≠ 0`**.
  $\Rightarrow$ Không thể đặt ngưỡng dưới đúng bằng `0.0` (dùng `"0.001"` hoặc `"-0.001"` nếu cần).
- Giải trừ khi `value < alarm_high − hyst` **và** (`alarm_low == 0` hoặc `value > alarm_low + hyst`).
- Chống dội thời gian: phải vi phạm liên tục $\ge$ `alarm_debounce_s` (mặc định 3 s, cấu hình toàn trạm).
- Khi báo động $\Rightarrow$ set fault `FAULT_SENSOR_DATA_OUT_OF_BOUNDS` (`0x1004`).
- Gợi ý chọn `alarm_hysteresis`: 1–2 % dải đo hoặc $\ge 3\times$ nhiễu đo.

---

## 7. Mã lỗi, xác nhận & lưu trữ

### 7.2. Mã lỗi (`error_code` / `status_code`)
| Mã | Ý nghĩa | Hành động AI |
|---|---|---|
| `0x05` INVALID_PARAM | `channel_id` ngoài 1..18 hoặc tham số không hợp lệ | Sửa tham số rồi gọi lại tool |
| `0x10` PIN_CONFLICT | CH7 và CH8 cùng bật (xung đột chân PA5) | Tắt kênh kia trước (`stm32_control_datalogger(action="disable_channel", param_int=...)`) |
| `0x11` UNSUPPORTED_MODE | Mode không hỗ trợ hoặc chưa có driver | Chọn kênh/mode khác (§4) |
| `0x13` CHANNEL_NOT_FOUND | Kênh không tồn tại | Kiểm tra `channel_id` |
| `0x14` STORAGE_FAIL | Ghi Flash lỗi | Báo người dùng |
| `0x07` HARDWARE_FAILURE | Lỗi khởi tạo HW; với `0x93` = configure thất bại sau khi người dùng chấp nhận | Kiểm tra mode/kênh |
| `0x15` REJECTED | Người dùng bấm BACK trên STM32 | Không gửi lại tự động |
| `0x16` TIMEOUT | Người dùng không phản hồi trong 60 s | Hỏi lại người dùng |

### 7.3 & 7.4. Cơ chế xác nhận & lưu trữ
- `apply_mode="proposal"` (`0x13 CONFIG_PROPOSAL`): Gửi đề xuất lên LCD STM32 và chờ người dùng bấm `ENTER`/`BACK` tối đa **60 s**. Không gửi proposal mới khi proposal cũ đang chờ (proposal mới sẽ **ghi đè** proposal cũ). Khi người dùng chấp nhận $\Rightarrow$ firmware **tự flush** Flash.
- `apply_mode="direct"` (`0x10 CONFIG_CHANNEL`): Cập nhật RAM ngay; Flash được ghi trễ nếu không flush. Mặc định giữ `flush_nvs=true` để tự gọi `0x17 FLUSH_CONFIG_NVS` ngay sau khi thành công.

---

## 10. Giới hạn đã biết của firmware (AI phải lưu ý)

1. `raw_min_mv` / `raw_max_mv` chưa được dùng $\Rightarrow$ không có phát hiện "đứt dây / ngoài dải" theo điện áp.
2. `PULSE_COUNTER` chưa đếm xung thật (trả 0/1 như DIN).
3. I2C / RS232 / UART chưa có driver.
4. Không có đơn vị Lux / A / % / kPa trong `sensor_unit_t`.
5. `alarm_low = 0.0` bị hiểu là "tắt ngưỡng dưới".
6. Tên kênh (label) **không** truyền được qua `0x10` (firmware giữ `CH_xx`).
7. RS485 baud cố định 9600; chỉ 1 thiết bị/giá trị trên CH15.
