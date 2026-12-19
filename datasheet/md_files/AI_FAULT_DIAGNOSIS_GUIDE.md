# AI Fault Diagnosis Guide — Chẩn đoán sự cố Datalogger BKIT và trợ lý giọng nói

Tài liệu tra cứu cho AI dùng MCP nhận JSON. Mục tiêu là giải thích dấu hiệu, chọn phép kiểm tra ít can thiệp nhất, phân biệt các nguyên nhân và xác nhận phục hồi. Dùng cùng [hướng dẫn cấu hình kênh](AI_CHANNEL_CONFIG_GUIDE.md) khi cần đối chiếu tham số.

## 1. Chọn đúng trạm và đúng câu hỏi

| Đặc điểm | Nguyên mẫu BKIT-Arm4 đang chạy firmware trong repo | PCB mục tiêu theo note.md, lấy cảm hứng từ ABC2509 |
|---|---|---|
| Đầu vào | CH1–7 ADC điện áp, CH8–11 digital, CH7 và CH8 chung PA5 | CH1–4 dòng 4–20 mA, CH5–6 digital/xung |
| Đầu ra và mở rộng | CH12–13 MOSFET, CH14 còi, CH16 RS232 và CH17 I2C chưa có driver | CH7–8 đầu ra, CH9–10 mở rộng, CH12 RS232 |
| Modbus RTU | CH15, USART3 | CH11 theo thiết kế |
| Đường AI dành riêng | CH18, USART6 tới ESP32-S3 | CH13 theo thiết kế |
| Lưu trữ | Flash nội lưu cấu hình. Chưa xác minh ghi nhật ký MicroSD trên bản này | Có MicroSD theo thiết kế |

Tên kênh thay đổi theo phiên bản. Ví dụ CH11 trên BKIT là đầu vào số. Nếu chưa biết phiên bản và việc chọn kênh phụ thuộc vào nó, hỏi “Bạn đang dùng bo BKIT 18 kênh hay PCB có 4 ngõ dòng?” Nếu người dùng có ABC2509 thương mại, tra đúng tài liệu model đó. Không áp menu, sơ đồ chân hay ngưỡng nguồn giữa các thiết bị.

- **Hỏi nghĩa mã** — Giải thích ngay từ bảng §3 hoặc §4, nêu một bước kiểm tra. Không cần tác động trạm.
- **Hỏi tình trạng hiện tại** — Xác định đúng trạm, đối chiếu dữ liệu đọc được theo §2. Nếu không có kết nối, nói rõ chưa đọc được và xin mã hiển thị, kênh hoặc ảnh màn hình.
- **Đề nghị sửa** — Tách kiểm tra khỏi thay đổi. Trình bày thay đổi và ảnh hưởng trước khi gửi đề xuất cấu hình để người dùng duyệt tại trạm. Chẩn đoán không mặc nhiên cho phép đóng tải, đổi ngưỡng, xóa lỗi, reset, định dạng thẻ hay tạo lỗi thử.
- **Có khói, mùi khét, nóng bất thường, dây hở hoặc tải tự chạy** — Dừng thử nghiệm, giữ khoảng cách và báo người phụ trách an toàn để cô lập nguồn theo quy trình tại chỗ. Chỉ người có chuyên môn được can thiệp dây, nguồn hoặc tải sau khi cô lập và xác minh an toàn. Không yêu cầu người dùng đo mạch đang mang điện.

## 2. Thu thập bằng chứng qua MCP trên BKIT

Tên dưới đây là lệnh STM32 để đối chiếu chức năng. Chọn tool theo mô tả, quyền và `inputSchema` MCP thực tế. Ví dụ `{"channel_id":15}` chỉ phù hợp nếu schema nhận đúng trường đó. Không bịa tên tool, kết quả, đơn vị hoặc thời điểm. Nếu thiếu tool, dùng thông tin LCD, cấu hình đã xuất hoặc log do người dùng cung cấp.

| Cần biết | Lệnh tương ứng | Cách đọc và giới hạn |
|---|---|---|
| STM32 có trả lời qua gateway? | PING 0x01 | PONG chứng minh đường lệnh hoạt động tại thời điểm thử. Không xác nhận cảm biến, thẻ hay máy chủ đều tốt. |
| Kênh nào bất thường? | GET_DYNAMIC_TELEMETRY 0x1A | Xem các kênh được trả về và số lỗi chung. Kênh vắng mặt cần kiểm tra cấu hình riêng. |
| Trạm lưu mã nào? | GET_FAULTS 0x03 | Đọc đúng `fault_count` phần tử, tối đa 8 mã, không có ID kênh hay thời điểm. Lệnh **chuyển LCD sang màn hình chẩn đoán**. Tránh gọi lặp hoặc ngắt phiên thao tác, nhất là khi trạm đang chờ duyệt. |
| Kênh được thiết lập thế nào? | GET_CHANNEL_CONFIG 0x12 | Đối chiếu bật/tắt, mode, chu kỳ, hiệu chuẩn, đơn vị và ngưỡng với thiết bị thực tế. |
| Kênh hiện đọc được không? | READ_CHANNEL 0x02 | So sánh trạng thái và mẫu qua nhiều chu kỳ. Một lần gọi chỉ lấy kết quả đang giữ. |
| Cấu hình còn chờ lưu? | GET_CONFIG_VERSION 0x16 | Kiểm tra phiên bản, CRC và `is_dirty` nếu được trả về. Đọc thêm cấu hình kênh để biết trường nào thay đổi. |

### Phân biệt trạng thái, mẫu cũ và lỗi còn lưu

- `status=0` chưa cấu hình, `1` mẫu hợp lệ, `2` tạm dừng, `3` không dùng giá trị để kết luận. Mã 3 cũng có thể xuất hiện lúc kênh đang dừng. Đọc lại sau khi chuyển trạng thái kết thúc.
- `READ_CHANNEL.timestamp_sec` là số giây từ lúc khởi động, độ phân giải một giây. Lần đọc cảm biến thất bại vẫn có thể cập nhật mốc lấy mẫu trong khi `value` giữ giá trị cũ. So sánh hai lần đọc cách nhau hơn một chu kỳ và hơn một giây, kiểm tra cả trạng thái. Không đổi trực tiếp sang ngày giờ.
- Danh sách lỗi chung gộp theo mã. Một mã có thể liên quan nhiều kênh và vẫn còn sau khi mẫu đã tốt. Danh sách trống cũng không loại trừ sai thang đo, lỗi chưa đủ số lần hoặc lỗi chưa có bộ phát hiện.
- Khi demo, hỏi có đang mô phỏng lỗi không. `INJECT_FAULT_TEST` có thể tạo mã giống sự cố thật. `CLEAR_FAULTS` xóa **toàn danh sách** và không tắt nguồn gây lỗi giả lập. Ghi nhận bằng chứng trước, không dùng xóa cờ để thử máy.

## 3. Tra mã lỗi trạm 16 bit

Các mức lấy từ `FAULT_TABLE` của bản BKIT. **Tự phát hiện** ở đây nghĩa là đã thấy đường sinh mã trong mã nguồn. **Khai báo** nghĩa là chưa tìm thấy logic tự phát hiện tương ứng trong bản này. Mã vẫn có thể được tạo khi demo. Với mã không rõ định dạng, hỏi người dùng đọc nguyên dòng gồm tiền tố và tên trường.

| Hex / thập phân | Tên firmware và ý nghĩa | Mức | Bằng chứng và hướng kiểm tra |
|---|---|---|---|
| 0x0000 / 0 | FAULT_NONE | Không có mã | Xem thêm trạng thái, tuổi mẫu và triệu chứng. |
| 0x1001 / 4097 | FAULT_4_20MA_LOOP_OPEN — dòng dưới 3,6 mA | CRITICAL | Khai báo. Kiểm tra nguồn transmitter, loại đầu vào và vòng dòng (§5.1). |
| 0x1002 / 4098 | FAULT_4_20MA_LOOP_OVERCURRENT — dòng trên 21 mA | CRITICAL | Khai báo. Dừng thử, kiểm tra dải báo lỗi của transmitter và sơ đồ đấu (§5.1). |
| 0x1003 / 4099 | FAULT_SENSOR_TIMEOUT — lỗi trao đổi cảm biến | WARNING | Tự phát hiện trên RS485 khi bộ đếm lỗi liên tiếp ≥ 3 (§5.2). |
| 0x1004 / 4100 | FAULT_SENSOR_DATA_OUT_OF_BOUNDS — giá trị sau hiệu chuẩn vi phạm ngưỡng | WARNING | Tự phát hiện theo ngưỡng và thời gian (§5.3). |
| 0x2001 / 8193 | FAULT_SD_CARD_NOT_DETECTED — không nhận thẻ | FATAL | Khai báo. Xác minh trạm có hỗ trợ thẻ và nhận diện thẻ (§6). |
| 0x2002 / 8194 | FAULT_SD_WRITE_ERROR — ghi nhật ký thất bại | FATAL | Khai báo. Ưu tiên bảo toàn dữ liệu (§6). |
| 0x2003 / 8195 | FAULT_STORAGE_FULL — thẻ dùng trên 95% theo định nghĩa | WARNING | Khai báo. Kiểm tra dung lượng thực và chính sách lưu (§6). |
| 0x3001 / 12289 | FAULT_RTC_BATTERY_LOW — nghi nguồn dự phòng RTC yếu | WARNING | Khai báo. Phân biệt mất giờ sau mất nguồn với sai múi giờ (§6). |
| 0x3002 / 12290 | FAULT_SUPPLY_UNDERVOLTAGE — nguồn thấp | CRITICAL | Khai báo dưới 10,5 V. Không áp mức này cho nguồn logic BKIT. Xem §6. |
| 0x3003 / 12291 | FAULT_DISPLAY_LCD — lỗi hiển thị | Chưa gán | Có trong header, thiếu mục riêng trong FAULT_TABLE. Kiểm tra đường lệnh độc lập (§6). |
| 0x4001 / 16385 | FAULT_COMM_UART_PACKET_LOSS — lỗi gói UART | WARNING | Khai báo. Đối chiếu log STM32 và ESP32 (§7). |
| 0x4002 / 16386 | FAULT_AI_GATEWAY_TIMEOUT — mất phản hồi gateway | WARNING | Khai báo. Tách gateway, LAN, máy chủ và giọng nói (§7). |

Mức FATAL của lỗi thẻ cho biết rủi ro đối với lưu trữ theo bảng firmware. Cần kiểm tra riêng xem trạm còn đo được không. Khi nhiều lỗi xuất hiện cùng lúc, ưu tiên an toàn, bảo toàn dữ liệu, rồi kiểm tra nguyên nhân chung như mất nguồn hoặc mất liên kết trước khi xử lý từng cảm biến.

## 4. Lỗi lệnh, lỗi MCP và mã trạm là ba ngữ cảnh khác nhau

Ví dụ `0x10` trong trường CMD là lệnh cấu hình, trong `error_code` là xung đột chân. `0x03` có thể là lệnh đọc lỗi, lỗi tràn payload hoặc trạng thái kênh 3. Không giải mã số đứng riêng khi còn mơ hồ.

| Mã trong phản hồi lệnh | Giải thích và bước tiếp theo |
|---|---|
| 0x00 OK | Lệnh thành công theo phạm vi phản hồi. Kiểm tra riêng dữ liệu đo và lưu trữ. |
| 0x01 INVALID_SOF, 0x02 CRC_MISMATCH, 0x03 PAYLOAD_OVERFLOW | Kiểm tra log bộ giải mã, độ dài và tính toàn vẹn frame. Frame hỏng có thể bị bỏ qua mà không có NACK. |
| 0x04 UNKNOWN_CMD, 0x05 INVALID_PARAM | Đối chiếu phiên bản giao thức, ID kênh, kiểu và miền giá trị trong JSON. |
| 0x06 BUSY | Đã có đề xuất đang chờ. Đợi kết quả cũ, không gửi chồng. |
| 0x07 HARDWARE_FAILURE | Kiểm tra kênh, driver và xung đột. Trong phản hồi đề xuất đây có thể là lỗi cấu hình tổng quát sau khi duyệt. |
| 0x10 PIN_CONFLICT | Trên BKIT kiểm tra CH7/CH8 dùng chung PA5. Hỏi trước khi tắt hoặc chuyển kênh. |
| 0x11 UNSUPPORTED_MODE, 0x12 INVALID_THRESHOLD | Đối chiếu mode và ngưỡng. Mã có trong giao thức không đảm bảo firmware sẽ từ chối mọi cấu hình sai. |
| 0x13 CHANNEL_NOT_FOUND | Kiểm tra ID, phiên bản bo và lệnh vừa gửi. |
| 0x14 STORAGE_FAIL | Xem lệnh ghi cấu hình Flash và trạng thái chờ lưu (§6). Khác lỗi thẻ 0x2002. |
| 0x15 REJECTED, 0x16 TIMEOUT | Người dùng từ chối hoặc hết thời gian duyệt trên trạm. Tôn trọng quyết định, không tự gửi lại. |
| 0x17 AUTH_FAIL, 0x18 INVALID_PIN_FORMAT | Hướng dẫn thao tác xác thực trên giao diện được phép. Không yêu cầu đọc PIN qua giọng nói hoặc gửi vào chat. |

Nếu MCP báo sai schema, kiểm tra đối số trước khi quy lỗi cho phần cứng. Nếu MCP hết thời gian sau khi gửi lệnh, trạng thái thực thi chưa rõ. Đọc lại trước khi đề nghị thử lại. Không tự gán mã timeout firmware cho lỗi mạng.

## 5. Khoanh vùng lỗi đo lường

### 5.1. Mất tín hiệu, luôn bằng 0, sai thang hoặc nghi lỗi vòng dòng 0x1001/0x1002

Hỏi “Bạn đang xem điện áp, dòng mA hay giá trị đã đổi sang bar/°C?” Trước khi xét dây, xác định trạng thái và đơn vị. Ví dụ 0 bar vẫn có thể là giá trị đúng tại 4 mA.

1. **Mẫu không hợp lệ** — Kiểm tra kênh đã bật, mode và chu kỳ. Nếu nhiều kênh cùng mất, kiểm tra trạng thái chung của trạm. Một số 0 trong mẫu lỗi chưa chứng minh mất dòng.
2. **Mẫu hợp lệ nhưng sai** — Đối chiếu nhãn cảm biến, dải đo, hệ số của mạch đầu vào và đơn vị hiển thị. BKIT đọc điện áp ADC. Không đấu trực tiếp vòng dòng hay điện áp công nghiệp vào chân MCU. Chỉ quy đổi khi biết mạch chuyển đổi thực.
3. **Nghi dòng thấp** — Đối chiếu trạng thái nguồn transmitter, sơ đồ 2/3/4 dây, cực tính và mã báo lỗi riêng của thiết bị. Nếu không biết dòng thực, chỉ nói “nghi mất tín hiệu”. Dòng thấp có thể là trạng thái báo lỗi do transmitter chủ động phát.
4. **Nghi quá dòng** — Dừng thử và chuyển kỹ thuật viên kiểm tra giới hạn đầu vào, nguồn và đấu nối. Không suy ra chập dây chỉ từ mã 0x1002. Không nối tắt đầu vào để thử.
5. **Xác minh** — So sánh với nguồn tham chiếu đã biết ở ít nhất hai điểm trong dải. Sai gần như cố định gợi ý lệch offset. Sai tăng theo giá trị gợi ý sai hệ số, đơn vị hay điện trở. Nếu chưa có dữ liệu tham chiếu, chưa kết luận độ chính xác.

**Ví dụ tính từ số liệu đã có** — Transmitter tuyến tính 0–10 bar, 4–20 mA, shunt 150 Ω đã xác minh, không có tầng khuếch đại hay dịch mức. Theo [nguyên lý đo vòng dòng của NI](https://www.ni.com/en/shop/data-acquisition/fundamentals--system-design--and-setup-for-the-4-to-20-ma-curren.html), điện áp trên shunt bằng dòng nhân điện trở.

| Dòng | Điện áp shunt | Áp suất dự kiến |
|---|---|---|
| 4 mA | 0,60 V | 0 bar |
| 12 mA | 1,80 V | 5 bar |
| 20 mA | 3,00 V | 10 bar |

Công thức là `P = (I_mA − 4) × 10 / 16`. Nếu có 1,80 V trên shunt nhưng màn hình báo 0 bar, so sánh tiếp điện áp tại đầu ADC theo sơ đồ mạch và phép đổi đơn vị. Không áp dụng bảng cho điện trở khác. BKIT chưa dùng `raw_min_mv/raw_max_mv` để tự phát hiện đứt dây.

**ADC BKIT** — CH1 LM35 nối trực tiếp có hệ số 100 °C/V, nên 0,25 V tương ứng 25 °C. Nếu người dùng thấy 0,25 thay vì 25, xem kênh đang trả V hay °C trước khi sửa. Với CH2–5, cần biết hệ số mạch trên bo. Nếu số đo nhảy, so sánh thời điểm nhiễu với lúc tải đóng cắt và xem một hay nhiều kênh bị ảnh hưởng. Đối chiếu sơ đồ dây với cấu hình theo [hướng dẫn kiểm tra cảm biến của Campbell Scientific](https://help.campbellsci.com/tempvue10/shared/maintenance-troubleshooting/troubleshooting.htm). Không tăng lọc hoặc ngưỡng để che sai số chưa rõ nguyên nhân.

### 5.2. 0x1003, ERR_I2C_TIMEOUT, RS485 mất kết nối hoặc Modbus đọc sai

Trên **BKIT CH15**, `FAULT_SENSOR_TIMEOUT` có tên cũ `ERR_I2C_TIMEOUT` trong bảng mô tả. Driver RS485 thực tế dùng mã này khi bộ đếm đạt 3 lỗi liên tiếp. Phản hồi thiếu byte, sai ID/hàm/số byte hoặc sai CRC đều có thể tăng bộ đếm. Đọc thành công đặt lại bộ đếm. Không kết luận thiết bị I2C hỏng hay cảm biến hoàn toàn im lặng chỉ từ tên này.

| Quan sát | Bước phân biệt tiếp theo | Diễn giải |
|---|---|---|
| PING trạm cũng thất bại | Kiểm tra LCD và gateway (§7) | Chưa đủ bằng chứng về đường RS485. |
| PING tốt, CH15 không hoạt động | Đọc cấu hình CH15, kiểm tra bật, mode 6, calib 2 | Loại trừ kênh chưa cấu hình hoặc đang dừng. |
| Không thấy phản hồi trong log | Đối chiếu nguồn cảm biến, Slave ID, 9600 8N1 của BKIT, sơ đồ A/B theo ký hiệu hai hãng | Sai địa chỉ hoặc định dạng nối tiếp cũng gây im lặng. |
| Có phản hồi nhưng lỗi CRC chập chờn | Nhờ kỹ thuật viên rà cáp, nhiễu, đầu cuối bus và khả năng hai master cùng hỏi | Nếu có bộ USB–RS485 kiểm thử, tránh để nó và BKIT cùng làm master. |
| Có Modbus exception trong log thiết bị | Tra mã exception theo tài liệu cảm biến, kiểm tra FC03/04, địa chỉ bắt đầu và số thanh ghi | Thiết bị đã trả lời. Driver có thể xử lý frame exception ngắn như phản hồi thiếu byte. |
| Mẫu hợp lệ nhưng số rất lớn, âm bất thường hoặc lệch 10 lần | Đối chiếu signed/unsigned, 16/32 bit, thứ tự byte/word và scale | Ví dụ thanh ghi 253 theo đơn vị 0,1 °C cho 25,3 °C. Tránh nhân hệ số lần thứ hai ở gateway. |

Chỉ đổi 40001 thành địa chỉ 0 khi tài liệu dùng quy ước đánh số holding register từ 40001. Không trừ lần nữa nếu đã cho offset. Sau khi xử lý, kiểm tra ít nhất ba mẫu mới liên tiếp có trạng thái hợp lệ và giá trị hợp lý. Đây là tiêu chí kiểm tra đề xuất, không phải cơ chế tự xóa cờ.

Tham khảo [Modbus Troubleshooting Guide của Campbell Scientific](https://s.campbellsci.com/documents/us/technical-papers/modbus-troubleshooting.pdf) và [Modbus Organization, Application Protocol V1.1b3 và Serial Line V1.02](https://www.modbus.org/modbus-specifications). Giữ thông số cổng của bản firmware đang dùng.

### 5.3. 0x1004, vượt ngưỡng, báo động liên tục hoặc không báo

Trên BKIT, mã này có thể xuất hiện khi kênh vẫn trả `status=1`. Hãy kiểm tra cả khả năng đại lượng thực đã vượt ngưỡng. Không tự hạ mức cảnh báo hoặc đổi hiệu chuẩn chỉ để hết báo.

1. Đọc cấu hình và mẫu từng kênh nghi vấn. Đối chiếu giá trị **sau hiệu chuẩn** với ngưỡng cùng đơn vị. Nếu nhiều kênh cùng vi phạm, liệt kê từng kênh có bằng chứng.
2. Chỉ xét khi `high > low`. Vào vùng vi phạm khi `value ≥ high` hoặc `low ≠ 0 và value ≤ low`. Ngưỡng dưới bằng 0 tắt nhánh thấp. Hai ngưỡng bằng 0 tắt cả hai.
3. Điều kiện phải tồn tại đủ thời gian chống dội trên các mẫu, mặc định 3 giây. Nếu lấy mẫu mỗi 5 giây, lần xác nhận có thể tới ở mẫu kế tiếp sau 5 giây. Một mẫu đơn lẻ không chứng minh vi phạm kéo dài.
4. Khi đang báo, vùng thoát theo code là `value ≤ high − hyst` và `low = 0 hoặc value ≥ low + hyst`. Hysteresis âm được xử lý như 0. Kiểm tra xem hai biên thoát có chồng chéo làm vùng phục hồi rỗng không.
5. Ví dụ ngưỡng cao 40 °C, thấp 0, hysteresis 2 °C. Sau khi báo, 39 °C vẫn trong vùng giữ cảnh báo. 38 °C đủ điều kiện thoát tại mẫu hợp lệ. Mã chung có thể còn lưu (§2).

### 5.4. Đầu vào không đổi, đếm xung sai, đầu ra không tác động

- **BKIT CH8–11** — Xem kênh có bật, đúng chân và đúng mức tác động theo sơ đồ opto. Với CH8 kiểm tra CH7. So sánh hai trạng thái tín hiệu đã biết trong vận hành bình thường. Nếu tín hiệu thay đổi nhanh hơn chu kỳ đọc, có thể bỏ sót.
- **CH8–9 chỉ thấy 0 hoặc 1** — Mode pulse hiện đọc mức như DIN. Chưa có bộ đếm xung thực. Không suy ra lưu lượng từ hai mức này và không hứa đổi chu kỳ sẽ bổ sung chức năng đếm.
- **CH12–14** — Đọc `GET_OUTPUT_STATE` nếu được hỗ trợ, đối chiếu LED hoặc quan sát tải từ vị trí an toàn. Trạng thái logic đã đổi nhưng tải đứng yên thì cần kiểm tra tầng công suất, nguồn tải và liên động. Không dùng lệnh bật thử để xác minh. CH14 là còi trên BKIT.

## 6. Cấu hình, nhật ký, thời gian, nguồn và màn hình

### Mất cấu hình sau mất điện hoặc NACK 0x14

BKIT lưu cấu hình trong Flash nội. Sau cấu hình trực tiếp, lịch ghi trễ là 100 giây và có thể được đặt lại khi có thay đổi tiếp theo. Kiểm tra trạm, phiên bản, `is_dirty` và đọc lại trường vừa sửa. Nếu còn chờ ghi, tránh yêu cầu ngắt nguồn để thử. Khi người dùng yêu cầu lưu ngay, dùng chức năng tương ứng `FLUSH_CONFIG_NVS` nếu có và kiểm tra ACK cùng trạng thái sau lưu. Nếu lỗi lặp lại, lưu bản cấu hình và log để kỹ thuật viên kiểm tra Flash.

Đề xuất được duyệt sẽ gọi hàm lưu sau khi áp dụng thành công, nhưng phản hồi 0x93 không kiểm tra kết quả ghi. “Đã áp dụng” và “đã xác nhận ghi Flash” cần bằng chứng riêng.

### Không có dữ liệu lịch sử, 0x2001, 0x2002, 0x2003

Trước hết hỏi “Thiếu dữ liệu trên thẻ, trên máy chủ hay ngay ở màn hình đo?” Kiểm tra thiết bị thực sự có chức năng ghi tương ứng. Dữ liệu tức thời tốt nhưng lịch sử trống thì lần theo nơi ghi và thời điểm bản ghi cuối. Không đề nghị thay thẻ cho lỗi lưu cấu hình BKIT.

| Dấu hiệu trên thiết bị có ghi thẻ | Kiểm tra | Xác nhận |
|---|---|---|
| 0x2001 không nhận thẻ | Xem trạng thái nhận dạng/mount, loại thẻ và hệ thống tệp được model hỗ trợ | Thiết bị nhận đúng dung lượng và tạo được bản ghi mới. |
| 0x2002 ghi thất bại | Ghi nhận lỗi I/O, dung lượng trống, quyền ghi và sự kiện mất nguồn. Ưu tiên sao lưu dữ liệu còn đọc được. | Đọc lại bản ghi mới sau một chu kỳ ghi, kiểm tra nội dung và mốc giờ. |
| 0x2003 gần đầy | Xác minh dung lượng, chính sách ghi vòng và bản sao lưu. Đề nghị người quản lý phê duyệt lưu trữ hoặc thay thẻ. | Có đủ chỗ và nhật ký tiếp tục tăng. |

Không rút thẻ đang ghi. Dùng quy trình tháo an toàn đúng model. [Campbell Scientific cảnh báo nguy cơ hỏng dữ liệu khi tháo thẻ đang hoạt động](https://help.campbellsci.com/CR1000X/Content/shared/Details/Data/card-transport-to-computer.htm). Không mặc định thiết bị có nút Eject như CR1000X. Không tự xóa hay format.

### Lệch giờ, trạm khởi động lại, màn hình tối

- **0x3001** — So giờ trạm với giờ máy chủ và múi giờ hiển thị. Lệch cố định nguyên giờ gợi ý kiểm tra UTC/múi giờ. Nếu đã từng mất mốc giờ sau mất điện, kiểm tra RTC và nguồn dự phòng theo model. Không chẩn đoán pin từ `timestamp_sec` của READ_CHANNEL.
- **0x3002** — Xem log reset, lịch sử nguồn nếu có và thời điểm tải lớn hoạt động. Nhiều kênh đồng thời mất kèm khởi động lại gợi ý kiểm tra nguồn chung. Đề nghị kỹ thuật viên đối chiếu đúng điện áp định mức của từng khối. Không áp nguồn 12–24 V của PCB mục tiêu vào BKIT theo suy đoán.
- **0x3003** — Kiểm tra chế độ nghỉ và đèn nền. Nếu PING tốt và số đo mới vẫn cập nhật, ưu tiên nhánh hiển thị. Nếu cả PING và LCD đều mất, kiểm tra trạng thái nguồn, khởi động và gateway trước khi đề nghị thay LCD.

## 7. Trạm vẫn đo nhưng AI không trả lời hoặc dữ liệu không tới máy chủ

Trên nguyên mẫu, lần theo STM32 → UART → ESP32-S3 → LAN → máy chủ FastAPI. So sánh cùng trạm và cùng khoảng thời gian. MQTT, cơ sở dữ liệu đích và 4G thuộc thiết kế mục tiêu, chỉ kiểm tra khi đã triển khai.

| Quan sát | Kiểm tra tiếp |
|---|---|
| LCD có mẫu mới, gateway không nhận PONG, nghi 0x4001 | Đối chiếu log hai đầu, cổng đang chọn, UART 115200 8N1, USART6 PC6 TX/PC7 RX, sơ đồ TX–RX và GND. Phân biệt CRC UART với CRC Modbus CH15. |
| Nghi 0x4002, gateway không phản hồi | Xem ESP32 có khởi động, có kết nối LAN và đúng chế độ giao tiếp không. Không gán lỗi gateway chỉ vì một phiên thoại hết thời gian. |
| PONG tốt, giao diện máy chủ không cập nhật | So bản tin mới nhất tại ESP32 và thời điểm máy chủ nhận. Kiểm tra đúng trạm, địa chỉ dịch vụ, phiên WebSocket và log ứng dụng. Nếu máy chủ đã nhận, kiểm tra bộ lọc thời gian và giao diện. |
| Gõ chữ được nhưng nói không được | Xem có nhận giọng nói và bản chép lời đúng kênh không. Nếu không có chữ, kiểm tra micro, VAD và STT. Nếu đã có câu trả lời chữ, kiểm tra TTS, đường phát và âm lượng. |
| Trợ lý trò chuyện được nhưng không đọc trạm | Kiểm tra tool MCP được công bố, quyền gọi, lỗi schema và kết quả thực tế. Nếu chỉ có câu trả lời từ tài liệu, nói rõ chưa lấy được dữ liệu trực tiếp. |

## 8. Mẫu hội thoại và tiêu chí kết thúc

Với giọng nói, trả lời ngắn theo thứ tự **ý nghĩa → điều đã biết → bước kế tiếp → một câu hỏi**. Khi nhận câu trả lời mới, bỏ qua bước đã xác nhận. Các tình huống dưới đây là ví dụ, không phải kết quả đo trực tiếp.

**Người dùng:** “Mã 4099 là hư cảm biến hả?”

**AI:** “4099 là mã 0x1003. Trên BKIT, trạm ghi nhận nhiều lần trao đổi RS485 lỗi liên tiếp. Cảm biến vẫn có thể trả lời nhưng dữ liệu bị lỗi. Đèn nguồn cảm biến hiện có sáng không?”

**Người dùng:** “Có, hôm qua mình mới đổi địa chỉ sang 7.”

**AI nếu vừa đọc được Slave ID 1 trên CH15:** “CH15 đang hỏi địa chỉ 1, còn cảm biến bạn vừa đặt là 7. Hai địa chỉ khác nhau có thể giải thích việc mất liên lạc. Bạn muốn mình gửi đề xuất đổi riêng Slave ID của CH15 sang 7 để duyệt tại trạm không?”

**Người dùng:** “Nhiệt độ còn 39 độ, sao trạm vẫn báo?”

**AI nếu đã xác nhận ngưỡng 40 °C và hysteresis 2 °C:** “Sau khi vượt 40 độ, kênh phải giảm về 38 độ hoặc thấp hơn mới thoát cảnh báo cao. Nếu đã xuống mức đó, mình sẽ kiểm tra thêm các kênh khác và mã còn lưu trong trạm.”

**Người dùng:** “Vừa xóa lỗi mà nó lại hiện.”

**AI:** “Xóa danh sách không xử lý nguyên nhân. Mình cần đối chiếu mẫu mới và kiểm tra trạm có đang chạy mô phỏng lỗi hay không. Mã nào vừa xuất hiện lại?”

### Kết luận ca chẩn đoán

- **Đã xác minh phục hồi** khi chức năng từng lỗi hoạt động lại qua nhiều chu kỳ phù hợp. Kiểm tra riêng mẫu đo, cảnh báo, bản ghi hoặc phản hồi thoại tùy triệu chứng.
- **Tạm ổn, cần theo dõi** khi chỉ có một mẫu tốt, lỗi chập chờn hoặc còn mã chung chưa xác định nguồn. Nêu bằng chứng còn thiếu.
- **Chuyển kỹ thuật viên** khi có nguy cơ an toàn, dữ liệu có thể mất, cần can thiệp phần cứng hoặc lỗi lặp lại dù cấu hình đã khớp. Bàn giao model, firmware, trạm/kênh, thời điểm và múi giờ, mã gốc, trạng thái, mẫu gần nhất, thao tác trước lỗi, kết quả từng bước và tình trạng mô phỏng. Loại bỏ PIN, mật khẩu và khóa truy cập khỏi log.

## 9. Nguồn và phạm vi sử dụng

- **Hành vi BKIT** — [Mã lỗi](../src/services/fault_codes.h), [bảng mô tả và quản lý cờ](../src/services/fault_manager.c), [giao thức](../src/services/com_protocol.h), [xử lý lệnh và LCD](../src/app/app_fsm.c), [lấy mẫu, cảnh báo và Flash](../src/services/channel_manager.c), [driver RS485](../src/bsp/bsp_rs485_zephyr.c), [khả năng kênh](../src/services/channel_hw_caps.c), [cấu hình UART](../app.overlay). Khi cập nhật firmware, kiểm tra lại các điều kiện sinh mã và phản hồi.
- **Tài liệu đồ án do người dùng cung cấp** — `note.md`, mục 2–3, dùng để phân biệt kiến trúc mục tiêu với nguyên mẫu triển khai và đường thoại AI.
- **Tài liệu thiết bị do người dùng cung cấp** — `HuongDanDatalogger_ABC2509_v250602_TT10.docx`, mục 6.3.2, 8 và 9. Áp dụng cách kiểm tra từng ngõ vào, hiệu chuẩn, đường truyền và tình trạng máy chủ. Các phím test, chức năng chuyên dụng và sơ đồ đấu của ABC2509 chỉ dành cho đúng thiết bị.
- **Tài liệu hãng và tổ chức tiêu chuẩn** — Liên kết tại §5.1, §5.2 và §6. Dùng để chọn phép kiểm tra. Thông số riêng của cảm biến phải lấy từ datasheet đúng model và cấu hình hiện trường.
