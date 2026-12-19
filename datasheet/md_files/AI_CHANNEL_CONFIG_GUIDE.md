# Datalogger STM32F407 (BKIT) — Suy luận cấu hình kênh và gọi MCP bằng JSON

Khi người dùng hỏi mã lỗi, số đo bất thường hoặc cách kiểm tra thiết bị, tra [hướng dẫn chẩn đoán sự cố](AI_FAULT_DIAGNOSIS_GUIDE.md) trước khi đề xuất thay đổi cấu hình.

> AI dùng yêu cầu người dùng, datasheet và trạng thái trạm để chọn thao tác và lập đối số JSON. MCP/gateway phụ trách truyền lệnh tới STM32. Các mục §1–2 và §8–9 dành cho tích hợp, kiểm thử UART.
> Tên tool, đối số và kiểu dữ liệu lấy từ mô tả và `inputSchema` của MCP đang kết nối. Các tên viết hoa trong §3 là lệnh firmware. Đối chiếu hành vi firmware với `src/services/{com_protocol.h,channel_config.h,channel_hw_caps.c,channel_manager.c}` và `src/app/app_fsm.c`.

---

## 0. Từ yêu cầu người dùng đến lời gọi MCP

### 0.1. Chọn thao tác theo ý định

| Yêu cầu | Thao tác cần tìm trong MCP | Cách xử lý |
|---|---|---|
| “LM35 đấu kênh nào?”, “Cho xem JSON mẫu” | Tư vấn | Giải thích hoặc lập bản nháp, không ghi thiết bị. |
| “CH1 đang bao nhiêu độ?” | READ_CHANNEL | Kiểm tra trạng thái, thời điểm đo và đơn vị. Đọc thêm GET_CHANNEL_CONFIG nếu chưa biết đại lượng hoặc đơn vị. |
| “CH1 đang cài thế nào?” | GET_CHANNEL_CONFIG | Trả cấu hình hiện tại. Phân biệt chu kỳ lấy mẫu với giá trị đo. |
| “Cài LM35 trên CH1”, “Đổi chu kỳ CH1 thành 2 giây” | GET_CHANNEL_CONFIG rồi CONFIG_PROPOSAL | Đọc cấu hình hiện tại, lập thay đổi và gửi đề xuất để duyệt tại trạm. |
| “Áp dụng trực tiếp, không chờ duyệt” | CONFIG_CHANNEL | Chỉ ghi trực tiếp khi người dùng yêu cầu rõ và đã đủ thông tin. Kiểm tra lưu Flash theo §7.4. |
| “Tắt kênh CH12” | DISABLE_CHANNEL | Vô hiệu hóa kênh. |
| “Đặt đầu ra CH12 về mức 0” | SET_OUTPUT | Kiểm tra kênh đang ở chế độ đầu ra. Nếu người dùng chỉ nói “tắt relay”, cần biết mức kích hoạt. |

### 0.2. Kiểm tra trước khi gọi tool

1. Xác định trạm và kênh. Nếu có nhiều đích phù hợp, hỏi lại. Chỉ dùng tool có chức năng đúng với yêu cầu. Nếu thiếu tool đề xuất, không tự chuyển sang ghi trực tiếp.
2. Kiểm tra §4 và §10. Không bật CH18. Khi bật CH7 hoặc CH8, kiểm tra kênh còn lại vì dùng chung chân. Nếu xung đột, giải thích và hỏi trước khi tắt kênh khác.
3. Xác định tín hiệu, hệ số và đơn vị theo §3–5. Nếu thiếu dữ kiện quyết định kết quả, hỏi đúng phần còn thiếu. Ví dụ với cảm biến 4–20 mA, cần biết dải đo và quan hệ giữa dòng điện với điện áp tại chân MCU.
4. Với thay đổi từng phần, giữ nguyên các trường ngoài yêu cầu. Nếu tool ghi toàn bộ cấu hình, đọc và hợp nhất trước khi ghi. Nếu không đọc được cấu hình cũ, dừng thay đổi từng phần. Không tự đặt lại ngưỡng cảnh báo (§6).
5. Ánh xạ sang schema thực tế, kể cả định danh trạm nếu bắt buộc. Kiểm tra trường bắt buộc, kiểu, enum, đơn vị và giới hạn. Với `sample_interval_ms`, 2 giây = 2000 ms, miền hợp lệ 50–65535 ms. Không tự làm tròn giá trị ngoài miền. Chỉ dùng nhánh hiệu chuẩn phù hợp. Không thêm SEQ, CRC hay frame HEX vào đối số cấu hình.
6. Phân biệt kết quả gọi MCP với kết quả thiết bị (§7). Chỉ báo đã áp dụng khi có bằng chứng từ trạm. Sau khi áp dụng, đọc lại cấu hình nếu có tool tương ứng. Với kênh đo, kiểm tra mẫu mới sau một chu kỳ và báo rõ nếu chưa xác minh được.

### 0.3. Ví dụ đối số JSON cho MCP

Các ví dụ dùng tên trường và mã số firmware để minh họa. Khi gọi thật, dùng tên trường, cấu trúc lồng, kiểu boolean hoặc số và enum đúng theo schema của tool. Không sao chép các giá trị ví dụ làm mặc định.

**Đọc dữ liệu** — “Đọc CH1 giúp tôi.” Nếu tool đọc chỉ cần số kênh, đối số là

```json
{"channel_id": 1}
```

Nếu trạng thái là FAULT, báo lỗi kênh. Không diễn giải giá trị trả kèm như một phép đo hợp lệ.

**Đề xuất cấu hình ADC** — “Bật CH1 đo LM35 nối trực tiếp, mỗi 2 giây, tắt cảnh báo.” Với độ nhạy 10 mV/°C và 0 V tại 0 °C, nhiệt độ bằng 100 lần điện áp tính theo V.

```json
{
  "channel_id": 1,
  "interface_mode": 1,
  "is_enabled": 1,
  "sample_interval_ms": 2000,
  "metric_type": 1,
  "unit_type": 0,
  "calib_type": 1,
  "calib": {"scale_a": 100.0, "offset_b": 0.0},
  "alarm_low": 0.0,
  "alarm_high": 0.0,
  "alarm_hysteresis": 0.0
}
```

**Đổi một trường** — “Chỉ đổi chu kỳ CH1 sang 5 giây.” Nếu tool hỗ trợ cập nhật từng trường, có thể dùng đối số sau. Nếu yêu cầu cấu hình đầy đủ, thay đúng `sample_interval_ms` trong cấu hình vừa đọc và gửi qua luồng đề xuất.

```json
{"channel_id": 1, "sample_interval_ms": 5000}
```

**Modbus thiếu dữ liệu** — “Cài cảm biến nhiệt độ RS485 vào CH15.” Nếu chưa có bảng thanh ghi, hỏi “Bạn gửi giúp mình địa chỉ slave đang dùng và trang datasheet mô tả thanh ghi nhiệt độ được không?” Chưa gửi đề xuất khi chưa xác định được hàm đọc, địa chỉ, kiểu dữ liệu, thứ tự byte và hệ số quy đổi (§5.2).

### 0.4. Trả lời theo trạng thái thực tế

- **Chờ duyệt**, nếu trạm xác nhận đang chờ — “Đã gửi đề xuất đo LM35 trên CH1 mỗi 2 giây. Bạn xác nhận trên trạm để áp dụng.”
- **Đã áp dụng và đọc lại khớp** — “CH1 đã được cấu hình đo LM35 mỗi 2 giây, cảnh báo đã tắt.” Chỉ thêm giá trị đo khi có mẫu hợp lệ.
- **Mất phản hồi** — “Chưa xác nhận được trạm đã áp dụng thay đổi.” Kiểm tra trạng thái trước khi gửi lại. Không suy diễn timeout của MCP thành thao tác từ chối trên trạm.
- **Bị từ chối hoặc lỗi** — Nêu kênh, nguyên nhân theo §7 và bước xử lý. Không tự gửi lại đề xuất bị từ chối.

---

## 1. Lớp vận chuyển (Transport)

| Thuộc tính | Giá trị |
|---|---|
| Ngoại vi STM32 | `USART6` — PC6 (TX → ESP32 RX), PC7 (RX ← ESP32 TX) |
| Baudrate / Khung | `115200`, `8N1` |
| Mức logic | 3.3 V TTL |
| Endianness mọi trường đa byte | **Little-endian** (LEN, CRC, uint16, float IEEE-754) |
| Payload tối đa | 128 byte |

---

## 2. Cấu trúc frame

```
+------+------+-----+-----+-------+-------+-----------+-------+-------+------+
| 0xAA | 0x55 | CMD | SEQ | LEN_L | LEN_H | PAYLOAD.. | CRC_L | CRC_H | 0x0D |
+------+------+-----+-----+-------+-------+-----------+-------+-------+------+
  SOF1   SOF2   1B    1B    uint16 LE       N byte      uint16 LE       EOF
Tổng = 9 + N byte
```

- **SEQ**: số thứ tự 0..255 do bên gửi tự tăng. STM32 **echo lại SEQ** trong phản hồi ⇒ dùng để ghép cặp request/response.
- **CRC16-Modbus**: init `0xFFFF`, poly phản xạ `0xA001`, không XOR cuối. Phạm vi tính: `CMD, SEQ, LEN_L, LEN_H, PAYLOAD[0..N-1]` (KHÔNG gồm SOF, EOF).
- Frame CRC sai hoặc EOF sai ⇒ STM32 **im lặng bỏ qua** (không NACK) ⇒ bên gửi phải có timeout + retry.

```c
uint16_t crc16(const uint8_t *d, uint16_t n) {
    uint16_t crc = 0xFFFF;
    for (uint16_t i = 0; i < n; i++) {
        crc ^= d[i];
        for (int b = 0; b < 8; b++) crc = (crc & 1) ? (crc >> 1) ^ 0xA001 : (crc >> 1);
    }
    return crc;
}
```

**Test vector**: `PING seq=0` ⇒ `AA 55 01 00 00 00 01 D8 0D` (CRC = 0xD801).

---

## 3. Lệnh & cấu trúc dữ liệu

### 3.1. Lệnh liên quan cấu hình kênh

| CMD | Tên | Hướng | Payload request | Phản hồi |
|---|---|---|---|---|
| `0x01` | PING | → STM32 | — | `0x81` PONG (không payload) |
| `0x10` | CONFIG_CHANNEL | → STM32 | `ChannelConfig_t` (32B) | `0x80` ACK / `0xFF` NACK |
| `0x11` | DISABLE_CHANNEL | → STM32 | `channel_id` (1B) | ACK / NACK `0x13` |
| `0x12` | GET_CHANNEL_CONFIG | → STM32 | `channel_id` (1B) | `0x92` + `ChannelConfig_t` (32B) |
| `0x13` | CONFIG_PROPOSAL | → STM32 | `ChannelConfig_t` (32B) | NACK nếu không nhận đề xuất, hoặc `0x93` (3B) khi duyệt, từ chối hay hết hạn |
| `0x15` | FACTORY_RESET | → STM32 | — | ACK / NACK |
| `0x16` | GET_CONFIG_VERSION | → STM32 | — | `0x96` (10B) |
| `0x17` | FLUSH_CONFIG_NVS | → STM32 | — | ACK / NACK `0x14` |
| `0x02` | READ_CHANNEL | → STM32 | `channel_id` (1B) | `0x82` (10B) |
| `0x18` | SET_OUTPUT | → STM32 | `channel_id, state` (2B) | ACK / NACK |
| `0x1A` | GET_DYNAMIC_TELEMETRY | → STM32 | — | `0x9A` |

### 3.2. `ChannelConfig_t` — đúng 32 byte, packed, little-endian

| Offset | Size | Trường | Kiểu | Ghi chú |
|---:|---:|---|---|---|
| 0 | 1 | `channel_id` | u8 | 1..18 |
| 1 | 1 | `interface_mode` | u8 | §3.3 |
| 2 | 1 | `is_enabled` | u8 | 0 = tắt, 1 = bật |
| 3 | 2 | `sample_interval_ms` | u16 | ≥ 50; nhỏ hơn ⇒ firmware ép về 1000 |
| 5 | 1 | `metric_type` | u8 | §3.4 (chỉ để hiển thị/ngữ nghĩa) |
| 6 | 1 | `unit_type` | u8 | §3.5 (chỉ để hiển thị) |
| 7 | 1 | `calib_type` | u8 | §3.6 — **quyết định cách diễn giải offset 8..19** |
| 8 | 12 | `calib` (union) | — | Nhánh ADC hoặc Modbus, xem dưới |
| 20 | 4 | `alarm_low` | f32 | §6 |
| 24 | 4 | `alarm_high` | f32 | §6 |
| 28 | 4 | `alarm_hysteresis` | f32 | §6 |

**Union `calib` — nhánh ADC** (`calib_type` = 0 hoặc 1):

| Offset | Size | Trường | Kiểu |
|---:|---:|---|---|
| 8 | 4 | `scale_a` | f32 |
| 12 | 4 | `offset_b` | f32 |
| 16 | 2 | `raw_min_mv` | u16 (hiện firmware **chưa dùng**) |
| 18 | 2 | `raw_max_mv` | u16 (hiện firmware **chưa dùng**) |

**Union `calib` — nhánh Modbus RTU** (`calib_type` = 2, chỉ cho CH15):

| Offset | Size | Trường | Kiểu | Mặc định nếu = 0 |
|---:|---:|---|---|---|
| 8 | 1 | `slave_id` | u8 | 1 |
| 9 | 1 | `function_code` | u8 | 0x03 |
| 10 | 2 | `register_addr` | u16 **LE trong frame UART** (STM32 tự đổi sang BE khi gửi Modbus) | — |
| 12 | 1 | `reg_count` | u8 (1 = 16-bit, 2 = 32-bit) | 1 |
| 13 | 1 | `data_type` | u8 §3.7 | — |
| 14 | 1 | `byte_swap_mode` | u8 §3.8 | — |
| 15 | 1 | `reserved` | u8 = 0 | — |
| 16 | 4 | `scale_factor` | f32 | 1.0 |

### 3.3. `interface_mode`
| Giá trị | Tên | Driver hiện có? |
|---:|---|:---:|
| 0 | DISABLED | — |
| 1 | ADC_SINGLE | ✅ |
| 2 | DIGITAL_IN | ✅ |
| 3 | PULSE_COUNTER | ⚠️ dùng chung driver DIN — hiện chỉ đọc mức logic 0/1, **chưa đếm xung** |
| 4 | OUT_CONTROL | ✅ |
| 5 | I2C | ❌ (bật ⇒ NACK `0x11`) |
| 6 | RS485 (Modbus RTU master) | ✅ |
| 7 | RS232 | ❌ |
| 8 | UART | ❌ |

### 3.4. `metric_type`
`0` NONE · `1` TEMPERATURE · `2` HUMIDITY · `3` CURRENT_4_20MA · `4` VOLTAGE · `5` PH · `6` SOIL_MOISTURE · `7` PRESSURE · `8` PULSE_COUNT · `9` DIGITAL_STATE

### 3.5. `unit_type`
`0` °C · `1` %RH · `2` mA · `3` V · `4` pH · `5` Bar · `6` ppm · `7` RAW (không đơn vị)

> Không có đơn vị Lux, A, %, kPa… ⇒ dùng đơn vị gần nhất hoặc `7` RAW và ghi chú cho người dùng.

### 3.6. `calib_type`
| Giá trị | Ý nghĩa | Áp dụng |
|---:|---|---|
| 0 | NONE — giá trị = raw driver | DIN, DOUT, hoặc ADC muốn xem Volt thô |
| 1 | LINEAR — `value = scale_a × raw + offset_b` | ADC |
| 2 | MODBUS_RTU — giá trị đã nhân `scale_factor` trong driver | **Bắt buộc** cho RS485 |

> ⚠️ RS485 mà đặt `calib_type = 1` ⇒ firmware diễn giải 8 byte Modbus thành 2 float ⇒ giá trị rác.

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

**ADC**: 12-bit, Vref = 3.3 V, gain 1 ⇒ độ phân giải ≈ 0.806 mV. Điện áp tại chân **không được vượt 3.3 V**.

> ⚠️ **Hệ số mạch op-amp cho CH2–CH5 chưa có trong code.** Muốn đo điện áp nguồn ở CH3 hoặc dòng điện ở CH4, tra sơ đồ mạch hoặc hỏi người dùng về hệ số chuyển đổi. Chỉ cấu hình đo Volt tại chân MCU khi người dùng đồng ý.

---

## 5. Suy ra tham số hiệu chuẩn từ datasheet

### 5.1. ADC (mode 1, calib_type 1)

Mô hình: `value = scale_a × V_pin + offset_b`, với `V_pin` (Volt) là điện áp tại chân MCU.

**Bước 1** — Lập chuỗi tín hiệu: `Đại lượng vật lý → [Cảm biến] → V_sensor → [mạch bo: phân áp/op-amp, hệ số G, offset Vo] → V_pin`.

**Bước 2** — Viết `V_pin = G × (k × X + c) + Vo`, rồi giải ngược ra `X = scale_a × V_pin + offset_b`:
- `scale_a = 1 / (G × k)`
- `offset_b = −(G × c + Vo) / (G × k)`

**Bước 3 (cách 2 điểm, ưu tiên khi datasheet cho dải)** — Lấy 2 điểm (V1, X1), (V2, X2) tại chân MCU:
- `scale_a = (X2 − X1) / (V2 − V1)`
- `offset_b = X1 − scale_a × V1`

**Bước 4** — Kiểm tra: dải V_pin phải nằm trong 0..3.3 V. Nếu cảm biến ra 0–5 V/0–10 V mà bo không có phân áp ⇒ **cảnh báo người dùng, không cấu hình**.

**Ví dụ tra nhanh**

| Cảm biến | Datasheet | Tính | scale_a | offset_b | metric/unit |
|---|---|---|---:|---:|---|
| LM35 (CH1) | 10 mV/°C, 0 V @ 0 °C | 1/0.01 | 100.0 | 0.0 | 1 / 0 |
| TMP36 (CH6) | 10 mV/°C, 0.5 V @ 0 °C | X = (V−0.5)/0.01 | 100.0 | −50.0 | 1 / 0 |
| 4–20 mA qua điện trở shunt 150 Ω (CH6) | V = I × 150 | I(mA) = V/0.150 | 6.6667 | 0.0 | 3 / 2 |
| Áp suất 4–20 mA ⇒ 0–10 bar, shunt 150 Ω | 0.6 V → 0 bar, 3.0 V → 10 bar | 2 điểm | 4.1667 | −2.5 | 7 / 5 |
| pH analog 0–3 V ⇒ pH 0–14 | 2 điểm (0,0) (3,14) | | 4.6667 | 0.0 | 5 / 4 |
| Độ ẩm đất điện dung (khô 2.8 V = 0 %, ướt 1.2 V = 100 %) | 2 điểm | | −62.5 | 175.0 | 6 / 7 |
| Volt thô (bất kỳ) | — | — | 1.0 | 0.0 | 4 / 3 |

### 5.2. RS485 Modbus RTU (CH15, mode 6, calib_type 2)

Ánh xạ từ bảng thanh ghi trong datasheet:

| Datasheet ghi | Điền vào |
|---|---|
| Địa chỉ thiết bị mặc định (Device address) | `slave_id` |
| "Holding register" / FC 03 | `function_code = 3` |
| "Input register" / FC 04 | `function_code = 4` |
| Địa chỉ thanh ghi (dạng 0-based, ví dụ `0x0001`) | `register_addr` (⚠️ nếu datasheet ghi kiểu `30002`/`40002` ⇒ trừ 30001/40001) |
| Giá trị 16-bit có dấu (nhiệt độ âm được) | `reg_count=1, data_type=0` |
| Giá trị 16-bit không dấu | `reg_count=1, data_type=1` |
| Float 32-bit | `reg_count=2, data_type=2` + `byte_swap_mode` theo datasheet |
| "Giá trị × 10" / "đơn vị 0.1" | `scale_factor = 0.1` |
| "Giá trị × 100" | `scale_factor = 0.01` |

**Ràng buộc**: baud **9600 8N1 cố định** ⇒ nếu cảm biến khác baud phải đổi cảm biến về 9600. Mỗi CH15 chỉ đọc **1 giá trị** (1 thanh ghi/1 cặp thanh ghi).

Ví dụ cảm biến nhiệt-ẩm XY-MD02 / SHT20 RS485 (thông dụng): slave 1, FC 04, reg `0x0001` = nhiệt độ ×10 (INT16), reg `0x0002` = độ ẩm ×10 ⇒ cấu hình nhiệt độ: `slave_id=1, function_code=4, register_addr=1, reg_count=1, data_type=0, byte_swap_mode=0, scale_factor=0.1`. *(Luôn đối chiếu datasheet cụ thể.)*

### 5.3. Digital In / Pulse (CH8–CH11) và Digital Out (CH12–CH14)
- `calib_type = 0`, `metric_type = 9` (DIGITAL_STATE), `unit_type = 7`.
- Tham số calib để mặc định (scale_a = 1, offset_b = 0).
- DOUT: cấu hình chỉ khai báo kênh; bật/tắt thực tế bằng lệnh `0x18 SET_OUTPUT`.

---

## 6. Ngữ nghĩa cảnh báo (alarm)

Áp dụng trên **giá trị sau calib** (`channel_manager.c`):

- Cảnh báo chỉ hoạt động khi `alarm_high > alarm_low`. Muốn **tắt hoàn toàn** ⇒ `alarm_low = alarm_high = 0`.
- Vào trạng thái báo động khi `value ≥ alarm_high`, hoặc `value ≤ alarm_low` **với điều kiện `alarm_low ≠ 0`**.
  ⇒ Không thể đặt ngưỡng dưới đúng bằng `0.0` (dùng `0.001` hoặc `-0.001` nếu cần).
- Khi đang báo, thoát vùng cảnh báo khi `value ≤ alarm_high − hyst` **và** (`alarm_low == 0` hoặc `value ≥ alarm_low + hyst`). Mã lỗi trong danh sách chung có thể vẫn còn.
- Chống dội thời gian: phải vi phạm liên tục ≥ `alarm_debounce_s` (mặc định 3 s, cấu hình toàn trạm).
- Khi báo động ⇒ set fault `FAULT_SENSOR_DATA_OUT_OF_BOUNDS`.
- Gợi ý chọn hyst: 1–2 % dải đo hoặc ≥ 3× nhiễu đo.

---

## 7. Phản hồi & xử lý lỗi

### 7.1. Định dạng phản hồi
| CMD | Payload |
|---|---|
| `0x80` ACK | `acked_cmd (u8), status (u8 = 0)` |
| `0xFF` NACK | `failed_cmd (u8), error_code (u8)` |
| `0x93` RESP_PROPOSAL | `channel_id (u8), accepted (u8: 1/0), status_code (u8)` |
| `0x92` RESP_CHANNEL_CONFIG | `ChannelConfig_t` 32B |
| `0x82` RESP_CHANNEL | `channel_id u8, status u8 (0 UNCONFIGURED, 1 OK, 2 SUSPENDED, 3 FAULT), value f32, timestamp_sec u32` |
| `0x96` RESP_CONFIG_VERSION | `config_version u32, crc32 u32, active_channels_count u8, is_dirty u8` |

### 7.2. Mã lỗi (`error_code` / `status_code`)
| Mã | Ý nghĩa | Hành động AI |
|---|---|---|
| `0x05` INVALID_PARAM | channel_id ngoài 1..18 hoặc payload < 32B | Sửa payload |
| `0x06` BUSY | Đang có đề xuất chờ duyệt | Chờ đề xuất hiện tại kết thúc, không gửi lặp |
| `0x10` PIN_CONFLICT | CH7 và CH8 cùng bật | Hỏi trước khi tắt kênh còn lại |
| `0x11` UNSUPPORTED_MODE | Mode không hỗ trợ hoặc chưa có driver | Chọn kênh/mode khác (§4) |
| `0x13` CHANNEL_NOT_FOUND | Kênh không tồn tại | Kiểm tra id |
| `0x14` STORAGE_FAIL | Ghi Flash lỗi | Báo người dùng |
| `0x07` HARDWARE_FAILURE | Lỗi khởi tạo HW; với `0x93` = configure thất bại sau khi người dùng chấp nhận | Kiểm tra mode/kênh |
| `0x15` REJECTED | Người dùng bấm BACK | Không gửi lại tự động |
| `0x16` TIMEOUT | Người dùng không phản hồi trong 60 s | Hỏi lại người dùng |

### 7.3. Timeout & retry
- Gateway có thể dùng mốc chờ UART 500 ms cho lệnh đọc cấu hình và 65 s cho đề xuất. AI không tự lặp lệnh ghi khi MCP mất phản hồi. Đọc lại trạng thái trước để tránh ghi trùng.
- Khi đang chờ duyệt, STM32 từ chối đề xuất mới bằng NACK `0x06` BUSY và giữ đề xuất cũ. Phân biệt mã này với `0x16` TIMEOUT trong phản hồi `0x93`.

### 7.4. Lưu trữ
- `0x10` cập nhật RAM ngay, Flash được ghi trễ (deferred write). Gửi `0x17` để ghi ngay. Mất điện trước khi ghi ⇒ mất cấu hình.
- Với `0x13`, sau khi cấu hình thành công, firmware gọi hàm ghi Flash nhưng không kiểm tra kết quả ghi khi tạo `0x93`. Chỉ báo đã lưu Flash khi có xác nhận lưu riêng. Đọc lại cấu hình xác minh giá trị đang sử dụng.

---

## 8. Biểu diễn cấu hình thành frame (encoding)

### 8.1. Quy tắc mã hóa từng kiểu dữ liệu

| Kiểu | Số byte | Cách viết | Ví dụ |
|---|---:|---|---|
| `u8` | 1 | Giá trị hex trực tiếp | `15` → `0F` |
| `u16` | 2 | **Little-endian**: byte thấp trước | `1000 = 0x03E8` → `E8 03` · `3300 = 0x0CE4` → `E4 0C` · `200 = 0x00C8` → `C8 00` |
| `f32` | 4 | IEEE-754 single, **little-endian** (đảo 4 byte của dạng hex 0xSEEEEEEE) | `100.0 = 0x42C80000` → `00 00 C8 42` |

**Đổi số thực sang IEEE-754 (khi không có trong bảng §8.2)**
1. Dấu `S`: 0 nếu ≥ 0, 1 nếu < 0. Lấy `|x|`.
2. Chuẩn hóa `|x| = 1.m × 2^e` (e nguyên, 1 ≤ 1.m < 2).
3. Exponent lưu = `e + 127` (8 bit). Mantissa = 23 bit phần lẻ `m` (làm tròn gần nhất).
4. Ghép `S | Exp(8) | Mant(23)` = 32 bit → hex `0xHHHHHHHH` → viết **ngược 4 byte**.

Ví dụ `−50.0`: S = 1; 50 = 1.5625 × 2⁵ ⇒ Exp = 132 = `10000100`; m = 0.5625 = `.1001` ⇒ bit = `1 10000100 10010000000000000000000` = `0xC2480000` ⇒ `00 00 48 C2`.

### 8.2. Bảng float thường dùng (đã kiểm chứng)

| Giá trị | Hex (BE) | Byte trong frame (LE) |
|---:|---|---|
| 0.0 | 0x00000000 | `00 00 00 00` |
| 0.01 | 0x3C23D70A | `0A D7 23 3C` |
| 0.1 | 0x3DCCCCCD | `CD CC CC 3D` |
| 0.5 | 0x3F000000 | `00 00 00 3F` |
| 1.0 | 0x3F800000 | `00 00 80 3F` |
| −1.0 | 0xBF800000 | `00 00 80 BF` |
| 2.0 | 0x40000000 | `00 00 00 40` |
| 2.5 | 0x40200000 | `00 00 20 40` |
| −2.5 | 0xC0200000 | `00 00 20 C0` |
| 3.3 | 0x40533333 | `33 33 53 40` |
| 4.1666667 | 0x40855555 | `55 55 85 40` |
| 4.6666667 | 0x40955555 | `55 55 95 40` |
| 5.0 | 0x40A00000 | `00 00 A0 40` |
| 6.6666667 | 0x40D55555 | `55 55 D5 40` |
| 10.0 | 0x41200000 | `00 00 20 41` |
| 30.30303 | 0x41F26C9B | `9B 6C F2 41` |
| 50.0 | 0x42480000 | `00 00 48 42` |
| −50.0 | 0xC2480000 | `00 00 48 C2` |
| 60.0 | 0x42700000 | `00 00 70 42` |
| 62.5 | 0x427A0000 | `00 00 7A 42` |
| −62.5 | 0xC27A0000 | `00 00 7A C2` |
| 100.0 | 0x42C80000 | `00 00 C8 42` |
| 175.0 | 0x432F0000 | `00 00 2F 43` |
| 1000.0 | 0x447A0000 | `00 00 7A 44` |

### 8.3. Lắp payload 32 byte (worksheet)

Điền theo đúng thứ tự offset ở §3.2. Mẫu CH1 LM35 (ADC, 1 s, a = 100, b = 0, alarm high 50, hyst 1):

```
Off  Trường               Giá trị        Byte
 0   channel_id           1              01
 1   interface_mode       1 (ADC)        01
 2   is_enabled           1              01
 3   sample_interval_ms   1000           E8 03
 5   metric_type          1 (TEMP)       01
 6   unit_type            0 (°C)         00
 7   calib_type           1 (LINEAR)     01
 8   scale_a              100.0          00 00 C8 42
12   offset_b             0.0            00 00 00 00
16   raw_min_mv           0              00 00
18   raw_max_mv           3300           E4 0C
20   alarm_low            0.0            00 00 00 00
24   alarm_high           50.0           00 00 48 42
28   alarm_hysteresis     1.0            00 00 80 3F
                                         ── tổng 32 byte
```

Nhánh Modbus (CH15) thay offset 8..19 bằng:
```
 8   slave_id        u8
 9   function_code   u8
10   register_addr   u16 LE
12   reg_count       u8
13   data_type       u8
14   byte_swap_mode  u8
15   reserved        00
16   scale_factor    f32 LE
```
Ví dụ `slave 1, FC 04, reg 0x0001, 1 reg, INT16, ABCD, ×0.1` ⇒ `01 04 01 00 01 00 00 00 CD CC CC 3D`.

### 8.4. Lắp frame

```
AA 55 | CMD | SEQ | 20 00 | <32 byte payload> | CRC_L CRC_H | 0D
                    └ LEN = 32 = 0x0020 (LE)
```
Lệnh ngắn: `LEN = 01 00` (1 byte channel_id) hoặc `00 00` (không payload).

### 8.5. Tính CRC16-Modbus bằng bảng tra

Dữ liệu tính CRC = `CMD SEQ LEN_L LEN_H PAYLOAD...`. Thuật toán:
```
crc = 0xFFFF
for mỗi byte b:
    idx = (crc XOR b) AND 0xFF
    crc = (crc >> 8) XOR T[idx]
Kết quả ghi vào frame: CRC_L = crc & 0xFF, CRC_H = crc >> 8
```

**Ví dụ tính tay** — `GET_CONFIG CH1, SEQ 3`: dữ liệu `12 03 01 00 01`

| crc trước | byte | idx = (crc⊕b)&FF | T[idx] | crc sau = (crc>>8)⊕T |
|---|---|---|---|---|
| FFFF | 12 | ED | 4DC0 | 4D3F |
| 4D3F | 03 | 3C | 1100 | 114D |
| 114D | 01 | 4C | F501 | F510 |
| F510 | 00 | 10 | CC01 | CCF4 |
| CCF4 | 01 | F5 | 47C0 | **470C** |

⇒ CRC = 0x470C ⇒ frame `AA 55 12 03 01 00 01 0C 47 0D` ✅ (khớp §9 #9).

**Bảng `T[256]`** (CRC16-Modbus, poly phản xạ 0xA001):
```
/* 0x00 */ 0x0000, 0xC0C1, 0xC181, 0x0140, 0xC301, 0x03C0, 0x0280, 0xC241,
/* 0x08 */ 0xC601, 0x06C0, 0x0780, 0xC741, 0x0500, 0xC5C1, 0xC481, 0x0440,
/* 0x10 */ 0xCC01, 0x0CC0, 0x0D80, 0xCD41, 0x0F00, 0xCFC1, 0xCE81, 0x0E40,
/* 0x18 */ 0x0A00, 0xCAC1, 0xCB81, 0x0B40, 0xC901, 0x09C0, 0x0880, 0xC841,
/* 0x20 */ 0xD801, 0x18C0, 0x1980, 0xD941, 0x1B00, 0xDBC1, 0xDA81, 0x1A40,
/* 0x28 */ 0x1E00, 0xDEC1, 0xDF81, 0x1F40, 0xDD01, 0x1DC0, 0x1C80, 0xDC41,
/* 0x30 */ 0x1400, 0xD4C1, 0xD581, 0x1540, 0xD701, 0x17C0, 0x1680, 0xD641,
/* 0x38 */ 0xD201, 0x12C0, 0x1380, 0xD341, 0x1100, 0xD1C1, 0xD081, 0x1040,
/* 0x40 */ 0xF001, 0x30C0, 0x3180, 0xF141, 0x3300, 0xF3C1, 0xF281, 0x3240,
/* 0x48 */ 0x3600, 0xF6C1, 0xF781, 0x3740, 0xF501, 0x35C0, 0x3480, 0xF441,
/* 0x50 */ 0x3C00, 0xFCC1, 0xFD81, 0x3D40, 0xFF01, 0x3FC0, 0x3E80, 0xFE41,
/* 0x58 */ 0xFA01, 0x3AC0, 0x3B80, 0xFB41, 0x3900, 0xF9C1, 0xF881, 0x3840,
/* 0x60 */ 0x2800, 0xE8C1, 0xE981, 0x2940, 0xEB01, 0x2BC0, 0x2A80, 0xEA41,
/* 0x68 */ 0xEE01, 0x2EC0, 0x2F80, 0xEF41, 0x2D00, 0xEDC1, 0xEC81, 0x2C40,
/* 0x70 */ 0xE401, 0x24C0, 0x2580, 0xE541, 0x2700, 0xE7C1, 0xE681, 0x2640,
/* 0x78 */ 0x2200, 0xE2C1, 0xE381, 0x2340, 0xE101, 0x21C0, 0x2080, 0xE041,
/* 0x80 */ 0xA001, 0x60C0, 0x6180, 0xA141, 0x6300, 0xA3C1, 0xA281, 0x6240,
/* 0x88 */ 0x6600, 0xA6C1, 0xA781, 0x6740, 0xA501, 0x65C0, 0x6480, 0xA441,
/* 0x90 */ 0x6C00, 0xACC1, 0xAD81, 0x6D40, 0xAF01, 0x6FC0, 0x6E80, 0xAE41,
/* 0x98 */ 0xAA01, 0x6AC0, 0x6B80, 0xAB41, 0x6900, 0xA9C1, 0xA881, 0x6840,
/* 0xA0 */ 0x7800, 0xB8C1, 0xB981, 0x7940, 0xBB01, 0x7BC0, 0x7A80, 0xBA41,
/* 0xA8 */ 0xBE01, 0x7EC0, 0x7F80, 0xBF41, 0x7D00, 0xBDC1, 0xBC81, 0x7C40,
/* 0xB0 */ 0xB401, 0x74C0, 0x7580, 0xB541, 0x7700, 0xB7C1, 0xB681, 0x7640,
/* 0xB8 */ 0x7200, 0xB2C1, 0xB381, 0x7340, 0xB101, 0x71C0, 0x7080, 0xB041,
/* 0xC0 */ 0x5000, 0x90C1, 0x9181, 0x5140, 0x9301, 0x53C0, 0x5280, 0x9241,
/* 0xC8 */ 0x9601, 0x56C0, 0x5780, 0x9741, 0x5500, 0x95C1, 0x9481, 0x5440,
/* 0xD0 */ 0x9C01, 0x5CC0, 0x5D80, 0x9D41, 0x5F00, 0x9FC1, 0x9E81, 0x5E40,
/* 0xD8 */ 0x5A00, 0x9AC1, 0x9B81, 0x5B40, 0x9901, 0x59C0, 0x5880, 0x9841,
/* 0xE0 */ 0x8801, 0x48C0, 0x4980, 0x8941, 0x4B00, 0x8BC1, 0x8A81, 0x4A40,
/* 0xE8 */ 0x4E00, 0x8EC1, 0x8F81, 0x4F40, 0x8D01, 0x4DC0, 0x4C80, 0x8C41,
/* 0xF0 */ 0x4400, 0x84C1, 0x8581, 0x4540, 0x8701, 0x47C0, 0x4680, 0x8641,
/* 0xF8 */ 0x8201, 0x42C0, 0x4380, 0x8341, 0x4100, 0x81C1, 0x8081, 0x4040,
```

**Checklist trước khi gửi**
- [ ] Payload đúng 32 byte, LEN = `20 00`.
- [ ] Mọi `u16`/`f32` đã đảo sang little-endian.
- [ ] `calib_type` khớp nhánh union (ADC: 0/1, RS485: 2).
- [ ] CRC tính trên `CMD..PAYLOAD`, ghi `CRC_L` trước `CRC_H`.
- [ ] Kết thúc bằng `0D`. Tổng độ dài frame cấu hình = **41 byte**.

### 8.6. Mẫu kiểm thử UART khi được yêu cầu cung cấp frame

Với MCP nhận JSON, dùng §0.3–0.4 cho lời gọi và câu trả lời thông thường.
```
Cảm biến: <tên> — <loại tín hiệu> — dải <..>
Kênh: CH<n> (<chân>), mode <..>
Hiệu chuẩn: value = <a> × V + <b>   (suy ra từ: <công thức/điểm datasheet>)
Cảnh báo: low=<..> high=<..> hyst=<..>
Giả định cần xác nhận: <liệt kê>
Frame (CMD 0x13, SEQ <s>): AA 55 ...
Phản hồi mong đợi: 0x93 accepted=1 status=0x00
```

---

## 9. Frame mẫu đã kiểm chứng

| # | Mô tả | Frame |
|---|---|---|
| 1 | CH1 LM35, 1 s, a=100, alarm high 50 °C hyst 1 — `0x10` seq 1 | `AA 55 10 01 20 00 01 01 01 E8 03 01 00 01 00 00 C8 42 00 00 00 00 00 00 E4 0C 00 00 00 00 00 00 48 42 00 00 80 3F D5 6E 0D` |
| 2 | CH2 LDR đo Volt thô, không alarm — `0x10` seq 2 | `AA 55 10 02 20 00 02 01 01 E8 03 04 03 01 00 00 80 3F 00 00 00 00 00 00 E4 0C 00 00 00 00 00 00 00 00 00 00 00 00 95 7C 0D` |
| 3 | CH15 RS485 nhiệt độ (slave 1, FC04, reg 1, INT16, ×0.1), 2 s, high 60 — `0x10` seq 10 | `AA 55 10 0A 20 00 0F 06 01 D0 07 01 00 02 01 04 01 00 01 00 00 00 CD CC CC 3D 00 00 00 00 00 00 70 42 00 00 80 3F 55 13 0D` |
| 4 | CH10 Digital In, 200 ms — `0x10` seq 11 | `AA 55 10 0B 20 00 0A 02 01 C8 00 09 07 00 00 00 80 3F 00 00 00 00 00 00 E4 0C 00 00 00 00 00 00 00 00 00 00 00 00 2C 7C 0D` |
| 5 | CH12 Digital Out — `0x10` seq 12 | `AA 55 10 0C 20 00 0C 04 01 E8 03 09 07 00 00 00 80 3F 00 00 00 00 00 00 E4 0C 00 00 00 00 00 00 00 00 00 00 00 00 8B 6F 0D` |
| 6 | Như #1 nhưng dạng PROPOSAL `0x13` seq 20 | `AA 55 13 14 20 00 01 01 01 E8 03 01 00 01 00 00 C8 42 00 00 00 00 00 00 E4 0C 00 00 00 00 00 00 48 42 00 00 80 3F DD 8A 0D` |
| 7 | DISABLE CH2 — `0x11` seq 13 | `AA 55 11 0D 01 00 02 0A AE 0D` |
| 8 | SET_OUTPUT CH12 = ON — `0x18` seq 14 | `AA 55 18 0E 02 00 0C 01 AF 7A 0D` |
| 9 | GET_CONFIG CH1 — `0x12` seq 3 | `AA 55 12 03 01 00 01 0C 47 0D` |
| 10 | READ_CHANNEL CH1 — `0x02` seq 5 | `AA 55 02 05 01 00 01 CD 0C 0D` |
| 11 | FLUSH_NVS — `0x17` seq 7 | `AA 55 17 07 00 00 B4 51 0D` |
| 12 | GET_CONFIG_VERSION — `0x16` seq 8 | `AA 55 16 08 00 00 85 AE 0D` |
| 13 | PING — `0x01` seq 0 | `AA 55 01 00 00 00 01 D8 0D` |
| — | ACK cho `0x10` seq 1 (STM32 → ESP32) | `AA 55 80 01 02 00 10 00 2E 63 0D` |

---

## 10. Giới hạn đã biết của firmware (AI phải lưu ý)

1. `raw_min_mv` / `raw_max_mv` chưa được dùng ⇒ không có phát hiện "đứt dây / ngoài dải" theo điện áp.
2. `PULSE_COUNTER` chưa đếm xung thật (trả 0/1 như DIN).
3. I2C / RS232 / UART chưa có driver.
4. Không có đơn vị Lux / A / % / kPa trong `sensor_unit_t`.
5. `alarm_low = 0.0` bị hiểu là "tắt ngưỡng dưới".
6. Tên kênh (label) **không** truyền được qua `0x10` (firmware giữ `CH_xx`).
7. CRC sai ⇒ không NACK ⇒ phải dựa vào timeout.
8. RS485 baud cố định 9600; chỉ 1 thiết bị/giá trị trên CH15.
