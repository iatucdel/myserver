# IoT DATA LOGGER – ABC2509
## ENVIRONMENT MONITORING APPLICATION

- Hướng dẫn an toàn
- Đặc tính kỹ thuật Datalogger
- Hướng dẫn cài đặt thông số cho bộ Datalogger
- Hướng dẫn cấu hình kết nối và truyền dữ liệu
- Hướng dẫn vận hành Datalogger và Phần mềm giám sát
- Hướng dẫn kiểm tra các chức năng cơ bản của Datalogger
- Bảo trì, khắc phục sự cố

# Tổng quan

## Giới thiệu
Hướng dẫn này cung cấp các hướng dẫn cài đặt, thiết lập tham số, hiệu chuẩn, bảo dưỡng và khắc phục sự cố cho Data Logger. Cũng như bao gồm các đặc điểm kỹ thuật tiêu chuẩn, báo cáo kiểm tra, sơ đồ chức năng thiết bị.

**Iot Data Logger – ABC2509** được sử dụng đọc các giá trị môi trường từ một bộ thu nhận tín hiệu các cảm biến (Transmitter), lưu trữ và truyền thông tin đi xa, giám sát và đưa ra cảnh báo, điều khiển lấy mẫu trong trường hợp các chỉ số bất thường.

**Environment Monitoring Application** (Phần mềm giám sát) là phần mềm giám sát, theo dõi chỉ số nhận từ Data Logger, cảnh báo sớm để khắc phục chỉ số bất thường, lưu trữ lượng lớn dữ liệu và trích xuất dữ liệu dễ dàng, giao diện thân thiện với người dùng.

## Hướng dẫn an toàn
Thiết bị được cấu hình trước khi được lắp đặt. Do đó nếu quy trình lắp đặt chính xác, thì không yêu cầu các thông số cần được cài đặt và lắp đặt điện. Đối với việc hiệu chuẩn đọc giá trị 4-20mA chính xác, cần xem hướng dẫn Cấu hình 4-20mA Inputs.

Nếu quy trình lắp đặt thay đổi, cần tìm hiểu kỹ các chức năng, kết nối Data Logger theo hướng dẫn hoặc liên hệ nhà cung cấp để đơn giản hóa việc lắp đặt, cấu hình các thông số Data Logger.

Người vận hành thiết bị bắt buộc phải tuân thủ các hướng dẫn, quy định về hoạt động bảo trì, các thay đổi cần thiết để đảm bảo thiết bị được hoạt động tốt nhất. Chỉ những người đã được huấn luyện, có đầy đủ kiến thức an toàn điện và được phân công mới được phép vận hành thiết bị. Người vận hành trước hết cần:

- Tuân thủ các quy định chung về sức khỏe và an toàn lao động tại nơi làm việc và ngăn ngừa tai nạn.
- Đọc đầy đủ các chỉ dẫn an toàn và những cảnh báo trong sách hướng dẫn vận hành và tuân thủ liên tục trong suốt thời gian lắp đặt, chạy thử và đưa vào hoạt động.
- Sử dụng không đúng chức năng hoặc các giá trị kỹ thuật không nằm trong giới hạn khuyến cáo là không phù hợp.

Người vận hành có thể vận hành và bảo trì theo các bước hướng dẫn trong sách hướng dẫn của nhà sản xuất. Sử dụng thiết bị phù hợp bao gồm:
- Tuân thủ tất cả các chỉ dẫn trong sách hướng dẫn vận hành.
- Tuân thủ các hoạt động bảo trì thiết bị.
- Cán bộ thanh tra phải thường xuyên kiểm tra.
- Tuân thủ các quy định chung và các quy định cụ thể về hướng dẫn an toàn trong sách hướng dẫn sử dụng và những quy định liên quan nhằm phòng tránh các tai nạn.

Nhà cung cấp không chịu trách nhiệm về bất kỳ hư hỏng, nếu thiết bị không được áp dụng hoặc cài đặt đúng theo hướng dẫn này. Việc sửa đổi hoặc sửa chữa bởi một trung tâm dịch vụ trái phép khác là không được phép khi chưa có sự ủy quyền của nhà sản xuất.

# Thông số kỹ thuật

**Bảng 21: Thông số Kỹ thuật IoT Data Logger ABC2509**

| Loại | Mô tả |
| :--- | :--- |
| **4-20mA INPUTS** | Số kênh: 9. Cách ly điện trở >1MΩ. Điện trở tải: 296 ±1% Ω. Khoảng điện áp: 0 – 5.92V ±1%. Độ phân giải: 24-bit. Điện áp tối đa: 8V. |
| **Digital INPUTS** | Số kênh: 8 kênh chung. Cách ly Opto. Điện trở tải: 5700 ±5% Ω. Điện áp kích hoạt: 5 - 30V. Điện áp tối đa: 30V. Tốc độ: 20 Hz. VEDS: ±2000 VHBM, ±500 VCDM. Điện dung: 15-25 pF (0V – 1MHz). |
| **Digital OUTPUTS** | Số kênh: 8 kênh Mosfet. Khả năng tải: 30VDC/5A. |
| **External GPIOS** | Số kênh: 11, Digital Input mở rộng, giao tiếp song song/ nối tiếp mở rộng. Điện áp kích hoạt: 0V. Điện áp tối đa: 5V. |
| **RS232** | Số kênh: 3. COM: Cổng DB9, tốc độ 115200 kbps, khoảng cách truyền 5m. RS232: tốc độ 9600 kbps, khoảng cách truyền 5m. |
| **RS485** | Số kênh: 1. Tốc độ 9600 kbps. Khoảng cách truyền: 1200m. |
| **Ethernet** | Bộ tiêu chuẩn: IEEE 802.3™. Network: 10/100/1000Base-T. Cổng kết nối: RJ45, cách ly 1500VRMS, 350µH Min OCL với 8mADC. |
| **GSM/GPRS** | Tần số: GSM850MHz, EGSM900MHz, DCS1800MHz, PCS1900MHz. Năng lượng truyền: Class 4 (2W) tại GSM 850 và EGSM 900; Class 1 (1W) tại DCS 1800 và PCS 1900. Kết nối GPRS: GPRS multi-slot class 12. Tốc độ dữ liệu GPRS: 85.6 kbps. Thẻ SIM: nanoSim. |
| **Hiển thị LCD** | Số ký tự: 80, chia thành 20 cột 4 dòng. Màu sắc: đơn sắc, chữ trắng nền xanh. |
| **Hiển thị Led** | Số lượng: 3. Màu sắc: Đỏ, Xanh lá, Xanh dương. |
| **Bàn phím** | Số phím: 16. Khả năng nhập: Ký tự Latin-1. Số lần nhấn: 100.000 lần. |
| **Jack kết nối** | Số lượng: 72. Chuẩn: 5.08 mm. |
| **Nguồn cấp** | Điện áp: 7.5V - 24VDC. Công suất: 10W. Điện áp tối đa: 40V. |
| **Nhiệt độ làm việc** | Môi trường: -25°C - 65°C. Khuyến nghị: +2°C - 40°C. |
| **Lưu trữ** | Số gói dữ liệu: 60.000. Chu kỳ: 1, 2, 3, 4, 5, 6, 10, 12, 15, 20, 30, 60 phút. |
| **Thời gian thực** | Múi giờ: GMT+7:00 (Hà Nội). Cập nhật: Tự động thông qua GPRS. Nguồn nuôi: Pin CR2032 – 3V. |
| **Khối lượng** | 0.6kg |

# Sơ đồ chân kết nối

**Hàng trên (Inputs & Power):**
| VIN | GND | A0+ | A0- | A1+ | A1- | A2+ | A2- | A3+ | A3- | A4+ | A4- | A5+ | A5- | A6+ | A6- | A7+ | A7- | A8+ | A8- | D0 | D1 | D2 | D3 | D4 | D5 | D6 | D7 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| POWER 24V | | 4-20 mA Input - 24 bits | | | | | | | | | | | | | | | | | | Digital Inputs | | | | | | | |

**Hàng dưới (Outputs & Comms):**
| RX1 | TX1 | GND | RX2 | TX2 | GND | A | B | GND | Ex0 | Ex1 | Ex2 | Ex3 | Ex4 | Ex5 | Ex6 | Ex7 | Ex8 | Ex9 | Ex10 | DO0 | DO1 | DO2 | DO3 | DO4 | DO5 | DO6 | DO7 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| RS232 | | | RS232 | | | RS485 | | | External I/O | | | | | | | | | | | Digital Outputs | | | | | | | |

*Ghi chú: Jack kết nối chuẩn 5.08 mm.*

# Chức năng

- Xử lý dữ liệu trung tâm.
- Nhận dữ liệu từ 4-20mA Inputs và RS232.
- Nhận tín hiệu trạng thái từ Digital Inputs và External Inputs.
- Xuất tín hiệu điều khiển ra Digital Outputs.
- Cảnh báo chỉ số vượt ngưỡng, tác vụ lỗi, thời gian sai lệch.
- Lưu trữ 60.000 gói dữ liệu tương ứng trên 45 ngày.
- Hiển thị giá trị, trạng thái, điều khiển lên màn hình LCD.
- Cấu hình thiết bị bằng bàn phím tích hợp.
- Xuất dữ liệu theo tháng hoặc toàn bộ dữ liệu lưu trữ.
- Truyền dữ liệu và lưu trữ trên máy chủ thông qua GPRS và Ethernet.
- Lấy mẫu tự động khi chỉ số vượt ngưỡng hoặc nhận lệnh điều khiển từ xa.

# Lắp đặt

## Cố định thiết bị
Data Logger được thiết kế có thể gắn thanh ray nhôm loại 0.9 – 1.2mm, hoặc cố định bằng ốc vít ở 2 góc của thiết bị.

## Kết nối nguồn
Nguồn điện cung cấp là thành phần rất quan trọng, ảnh hưởng đến khả năng hoạt động và tuổi thọ thiết bị.
- Bộ nguồn cần lọc EMI đầu vào trước khi chuyển đổi thành DC.
- Dải điện áp: 7.5V – 24V (tối đa 40V).
- Yêu cầu: Điện áp phẳng, công suất trên 10W.

**Sơ đồ kết nối tham khảo:**
`220VAC -> EMI Filter -> Rectifier + Filter -> HF Transformer -> Feedback -> DC Output (VIN/GND)`

## Kết nối tín hiệu đọc dữ liệu
Data Logger hỗ trợ đọc dữ liệu qua Tín hiệu dòng 4-20 mA và giao tiếp nối tiếp RS232.

### Tín hiệu dòng 4-20 mA
*Lưu ý: Tắt nguồn Data Logger và thiết bị phát tín hiệu trước khi kết nối để tránh sốc điện.*
- Data Logger có 9 kênh đọc 4-20mA chuyên dụng với độ phân giải 24-bit.

### Giao tiếp nối tiếp RS232
Sử dụng các chân Rx – Tx – GND kết nối tương ứng với Transmitter:
- **ABC2509 Rx** <-> **Transmitter Tx**
- **ABC2509 Tx** <-> **Transmitter Rx**
- **ABC2509 GND** <-> **Transmitter GND**

Thiết bị tích hợp sẵn mã nguồn cho:
- Máy GICON1000 (kênh 2).
- Modbus RTU (kênh 1).
- Đối với thiết bị khác, cần liên hệ nhà cung cấp để cấu hình hoặc chuyển sang dùng analog 4-20 mA.

## Kết nối tín hiệu điều khiển

### Kết nối còi báo động
Sử dụng để cảnh báo vượt ngưỡng hoặc lỗi lấy mẫu.
- **Đèn báo động (ALRM):** Kết nối vào chân Digital Output (ví dụ Y2 - chân 67).
- **Còi báo động (BUZZ):** Kết nối vào chân Digital Output (ví dụ Y3 - chân 68).
- **Chân chung:** COM (chân 64).

### Kết nối Tủ lấy mẫu EFCON
Kết nối chân 28 (COM Digital Input) của Datalogger với chân GND.

**Bảng đấu nối Datalogger ABC2509 và EFCON:**
| EFCON | Datalogger ABC2509 | Chức năng |
| :--- | :--- | :--- |
| 4 – 24V | 64 – COM Digital Output | Nguồn |
| 6 – DI1 | 67 – Y2 | Tín hiệu |
| 7 – DI2 | 68 – Y3 | Tín hiệu |
| 10 – COMMON | DC+ | Nguồn dương |
| 11 – OUTPUT 1 | 29 – X0 | Phản hồi |
| 12 – OUTPUT 2 | 30 – X1 | Phản hồi |

## Kết nối truyền thông

### Truyền nội bộ RS-485
Dùng để truyền dữ liệu lên trạm máy tính điều khiển tại chỗ (khoảng cách xa, môi trường nhiễu).
- **Datalogger:** Chân A(+) (43) và B(-) (44).
- **Máy tính:** Sử dụng bộ chuyển đổi RS485-RS232 (hoặc USB-RS485).
- *Lưu ý:* Dùng dây 2 lõi xoắn có bọc nhiễu.

### Truyền online Ethernet
Dùng truyền dữ liệu lên internet/server.
- Kết nối cổng LAN của Router (có internet) vào cổng Ethernet của Data Logger qua cáp RJ45.

### Truyền thông PC – Datalogger thông qua cổng COM
Sử dụng cáp USB-COM:
- Đầu USB cắm vào máy tính.
- Đầu COM kết nối vào Data Logger.
- Kiểm tra cổng tại **Device Manager** (Ví dụ: USB Serial Port - COM7).

# Hướng dẫn cấu hình Datalogger

## Thao tác cơ bản
- **Phím Lên/Xuống/Trái/Phải:** Di chuyển lựa chọn, chuyển trang.
- **Phím Enter:** Vào cấu hình mục đã chọn.
- **Phím Back:** Thoát hoặc quay lại trang trước.
- **Giữ phím Back:** Hủy bỏ cấu hình đang chỉnh sửa.
- **Phím 0-9:** Nhập dữ liệu (theo quy tắc phím chữ/số).

## Tổ chức hệ thống
Màn hình chính hiển thị các giá trị cảm biến (Value). Mỗi Value bao gồm các thuộc tính:
- **Value Name:** Tên cảm biến (pH, Temp, ...).
- **Value Unit:** Đơn vị (mg/l, m3, ...).
- **Status Value:** Trạng thái (RUN, ERROR, ...).
- **Threshold & Alarm:** Ngưỡng báo động trên/dưới và báo động giá trị không đổi (Unchanged Value).
- **Value Resolution:** Độ phân giải thập phân (0.0, 0.00, ...).
- **Value Negative:** Cho phép hiển thị số âm hay không.
- **Value Source:** Nguồn dữ liệu (4-20mA, Modbus, Gicon, ...).
- **Value Factor:** Hệ số nhân hiệu chỉnh.
- **Value Span:** Hệ số cộng hiệu chỉnh.

## Biểu đồ thiết lập tối thiểu
1. Lắp đặt, kết nối nguồn điện và tín hiệu.
2. Cấp nguồn cho Data Logger.
3. Cài đặt thời gian (**DATE AND TIME**).
4. Cấu hình **4-20mA INPUTS**.
5. Cài đặt Chu kỳ truyền dữ liệu (**SAMPLE INTERVAL**).
6. Cài đặt ngưỡng giới hạn và Báo động (**THRESHOLD, ALARM**).
7. Cài đặt điều khiển tủ lấy mẫu tự động.
8. Cấu hình FTP (**CONFIG FTP**).
9. Cấu hình Phần mềm giám sát tại trạm điều khiển.
10. Kiểm tra giá trị thực tế (Nếu sai quay lại bước 4).

## Thao tác Truy xuất
### Cấu trúc hệ thống Datalogger
(Nội dung tiếp theo thuộc phần sau của tài liệu...)

| Cấp độ tài khoản | M1 | M2 | M3 | M4 | M5 | Chức năng | Xem thêm |
| --- | --- | --- | --- | --- | --- | --- | --- |
| ADMIN, MOD, USER | GENERAL | SENSOR STATUS | | | | Tùy chọn trạng thái cảm biến | |
| | | DATE&TIME | CHANGE DATE & TIME | | | Cài đặt ngày giờ bằng tay | |
| | | | INTERNET TIME | TIME SERVER | | Chọn Server tự đồng bộ ngày giờ | |
| | | | | AUTO UPDATE | | Bật tắt tính năng tự update ngày giờ | |
| | | | | DEVIATION | THRESHOLD | Sai số thời gian cho phép | |
| | | | | | ALARM | Bật tắt báo động khi sai thời gian | |
| | | | | | CURRENT | Hiển thị độ lệch thời gian | |
| | | | TIME ZONE | | | Cài đặt Timezone. Mặc định +7 | |
| | | | BATTERY | | | Hiển thị lưu lượng pin CMOS | |
| | | SAMPLE INTERVAL | | | | Tùy chọn thời gian gửi dữ liệu về Server. Mặc định 5 phút | |
| | | SAMPLE AVERAGE | | | | Tùy chọn thời gian tính Trung bình cho dữ liệu. Mặc định 0 giây (không tính giá trị trung bình) | |
| | | AUTO SAMPLER | PROTOCOL | | | Thay đổi AS Protocol giữa HTTP và MODBUS | |
| | | | THRESHOLD | ENABLE THRESHOLD | | Bật tắt tính năng lấy lẫu theo ngưỡng. Nếu Enable đến bước cấu hình giá trị vượt ngưỡng cho từng cảm biến | |
| | | | REMOTE SERVER | | | Cài đặt Server điều khiển máy lấy mẫu. Điều khiển qua HTTP, mặc định laymau.quantraconline.com | |
| | | | STATION | | | Cài đặt mã Trạm điều khiển máy lấy mẫu. Điều khiển qua HTTP, mặc định từng trạm sẽ được cài đặt riêng | |
| | | ALARM SETUP | OVER THRESHOLD | THRESHOLD 1 | | Cài đặt ngưỡng Alarm 1 cho từng cảm biến để báo động. Ngưỡng này khác ngưỡng điều khiển lấy mẫu. Nếu để ngưỡng Min = Max có nghĩa là tắt ngưỡng đối với cảm biến đó. | |
| | | | | THRESHOLD 2 | | Cài đặt ngưỡng Alarm 2 cho từng cảm biến để báo động. Ngưỡng này khác ngưỡng điều khiển lấy mẫu. Nếu để ngưỡng Min = Max có nghĩa là tắt ngưỡng đối với cảm biến đó. | |
| | | | UNCHANGED VALUE | | | Cài đặt số chu kỳ dữ liệu (Sample Interval) mà giá trị không thay đổi thì báo động. Mặc định bằng 0 (không báo động nếu giá trị không thay đổi) | |
| | | | AIR CLEAN | | | Cấu hình kích nén khí vệ sinh cảm biến | |
| | | RESET SAMPLE | | | | Cài đặt số mấu máy lấy mẫu đã lấy về 0. Mặc định 12 mẫu sẽ báo động hết mẫu. | |
| | | EXPORT DATA | CHANNEL FTP | By month | | Chọn Server để xuất dữ liệu dạng FTP. Server được cài đặt tại mục FTP Config. Có thể xuất toàn bộ dữ liệu đang có trong bộ nhớ hoặc chỉ xuất dữ liệu theo tháng. | |
| | | | | All data | | | |
| | | FTP CONFIG | FTP SERVER (1-6) | STATION | | Cấu hình mã trạm. Cũng là tên của file TXT gửi về Sở. Định dạng như sau: HCM_ABCD_NUOABC | |
| | | | | HOST | | IP hoặc đường dẫn về Server đích | |
| | | | | PORT | | Port truyền dữ liệu. Mặc định port 21 | |
| | | | | FOLDER | | Thư mục nhận dữ liệu. | |
| | | | | USERNAME | | Username đăng nhập tài khoản FTP | |
| | | | | PASSWORD | | Password đăng nhập tài khoản FTP | |
| | | | | SELECT CHANNEL | | Chọn cảm biến cần gửi về Server | |
| | | | | CLEAR DATA | | Xóa dữ liệu | |
| | | | | METHOD SEND | | Tùy chọn cách gửi: qua Ethernet hoặc qua 4G | |
| | | | | ALARM | | Bật tắt báo động khi không gửi data được | |
| | | | | SYSTEM INFO | | Thông tin hệ thống | |
| | | | ETHERNET NETWORK | IP SETTING | | Cấu hình IP tĩnh (Static) hoặc IP được cấp động bởi Router (DHCP) | |
| | | | | IP ADDRESS | | IP của thiết bị. Nếu IP SETTING để Static thì cài đặt IP tại mục này. | |
| | | | | SUBNET MASK | | Subnet mask của thiết bị. Nếu IP SETTING để Static thì cài đặt tại mục này. | |
| | | | | DEFAULT GATEWAY | | Gateway của thiết bị. Nếu IP SETTING để Static thì cài đặt tại mục này. | |
| | | | | DNS SERVER | | DNS của thiết bị. Nếu IP SETTING để Static thì cài đặt tại mục này. | |
| | | | | MAC ADDRESS | | MAC mặc định của thiết bị | |
| | | | NETWORK TYPE | | | Chuyển đổi FTP Network giữa Wifi và Ethernet | |
| | | | RESET ETHERNET | | | Reset Module Ethernet khi có lỗi hoặc cập nhật chương trình. | |
| | | SD CONFIG | ENABLE CARD | | | Bật tắt tính năng ghi thẻ SD | |
| | | | CHECK CARD | | | Kiểm tra thẻ nhớ khi gắn mới | |
| | | | CLEAR DATA | | | Xóa dữ liệu | |
| | | | STATION | | | Cấu hình Station | |
| | | | PATH | | | Cấu hình đường dẫn lưu file | |
| | | INFORMATION | | | | Thông tin Firmware | |
| ADMIN, MOD | SYSTEM | VALUES RESOLUTION | | | | Chọn phần thập phân cho kênh cảm biến | |
| | | VALUES NEGATIVE | | | | Cho phép giá trị âm hay không | |
| | | 4-20mA SETUP | A(0-9) | yMax | | Cấu hình calib cho kênh input 4-20 mA | |
| | | | | xMax | | | |
| | | | | yMin | | | |
| | | | | xMin | | | |
| | | VALUES SOURCE | | | | Chọn nguồn dữ liệu cho kênh cảm biến | |
| | | 4-20mA OUTPUT | VALUE SOURCE | | | Cài đặt nguồn dữ liệu cảm biến | |
| | | | MIN VALUE | | | Cài đặt giá trị tối thiểu | |
| | | | MAX VALUE | | | Cài đặt giá trị tối đa | |
| | | | TEST VALUE | | | Cài đặt giá trị kiểm thử | |
| | | DATA MODBUS RTU | CONFIG MODBUS | | | Cấu hình thông số kênh RS485 | |
| | | | VALUE ADDRESS | | | Địa chỉ thanh ghi chứa giá trị cảm biến | |
| | | | VALUE TYPE | | | Định dạng giá trị cảm biến | |
| | | DATA MODBUS TCP | MODBUS TCP | | | Tham số truyền dữ liệu | |
| | | | VALUE ADDRESS | | | Giá trị địa chỉ | |
| | | | VALUE TYPE | | | Kiểu dữ liệu | |
| | | DATA FLOW | GICON PARAM CODE | | | Mã thông số GICON | |
| | | | SELECT CHANNEL | | | Cài đặt kênh dữ liệu | |
| | | DATA LORA32 | LORA32 PARAM CODE | | | Mã định danh cảm biến Lora32 | |
| | | | SELECT CHANNEL | | | Chọn nguồn dữ liệu Lora32 tương ứng mã định danh | |
| | | PULSE SETUP | SET TOTAL | Select Channel | | Cài đặt số tổng Pulse | |
| | | | CALIB PULSE | Select Channel | | Cài đặt tỷ lệ Pulse trên đơn vị đo | |
| | | | SET WIDTH PULSE | Select Channel | | Cài đặt độ rộng xung để chống nhiễu | |
| | | | RESET PULSE LOST | Select Channel | | Reset giá trị xung mất | |
| | | | SET MAX PULSE LOST | Select Channel | | Cài đặt số lượng xung bù cho xung mất tối đa | |
| | | CORRECTION FACTOR | | | | Cài đặt hệ số nhân cho Cảm biến | |
| | | CORRECTION SPAN | | | | Cài đặt hệ số cộng cho Cảm biến | |
| | | OXYGEN CORRECTION | | | | Cài đặt hệ số Oxy | |
| | | ERASE ALL DATA | | | | Xóa toàn bộ dữ liệu đang lưu trong bộ nhớ | |
| ADMIN | | FACTORY RESET | | | | Reset Logger về mặc định. Khi kích hoạt sẽ mất toàn bộ cài đặt | |
| | | NUMBER OF VALUES | | | | Số lượng cảm biến | |
| | | VALUES NAME | | | | Tên cảm biến | |
| | | VALUES UNIT | | | | Đơn vị cảm biến | |
| | | UPDATE CONFIG | EXPORT CONFIG | | | Xuất cấu hình | |
| | | | IMPORT CONFIG | | | Nhập cấu hình | |
| | | | IMPORT FROM SD | | | Nhập cấu hình từ thẻ SD | |
| | | | EXPORT TO SD | | | Xuất cấu hình ra thẻ SD | |
| | | CHANGE ACCOUNT | ACCOUNT #(0-5) | TYPE | | Thay đổi mật khẩu, account truy cập logger | |
| | | | | NAME | | | |
| | | | | PASSWORD | | | |
| ADMIN, MOD | DIGITAL IN/OUT | DIGITAL INPUTS | | | | Chọn chức năng cho kênh Input tương ứng | |
| | | DIGITAL OUTPUTS | | | | Chọn chức năng cho kênh Output tương ứng | |
| | | EXTERNAL INPUTS | | | | Chọn chức năng cho kênh External Input tương ứng | |
| ADMIN, MOD | TEST | TEST DIGITAL IN/OUT | Output | | | Test Output. Nhấn phím tương ứng 0-7 để bật Output tương ứng DO0-DO7 | |
| | | | Input | | | Test Input | |
| | | | ExInput | | | Test External Input | |
| | | TEST BUTTON/BUZZER | | | | Test bàn phím, loa | |
| | | TEST ANALOG INPUT | A(0-8) | | | Test analog input | |
| | | TEST COMMUNICATION | COM | | | Test giao tiếp cổng COM | |
| | | | RS232_1 | | | Test giao tiếp RS232 | |
| | | | RS232_2 | | | Test giao tiếp RS232 | |
| | | | RS485 | | | Test giao tiếp RS485 | |
| | | COM TEST | | | | Chế độ test của nhà sản xuất. | |
| | WIFI/DEVICE | SCAN WIFI | | | | Cài đặt cấu hình Wifi | |
| | | WIFI INFO | | | | Xem thông tin cấu hình Wifi | |
| | | WIFI POWER | | | | Cấu hình bật/tắt Wifi | |
| | | ESP OTA | | | | Cấu hình bật/tắt ESP | |

### Mô tả Hiển thị LCD

Màn hình chính: có 4 trang, dùng 2 phím **LÊN/XUỐNG** để thay đổi trang hiển thị.

| Trang | Nội dung hiển thị | Ví dụ nội dung |
| --- | --- | --- |
| **Trang 1** | Giá trị các thông số nhận được | SO2 0.0 mg/Nm3, NO2 0.0 mg/Nm3, NO 0.0 mg/Nm3, O2 0.0 % |
| **Trang 2** | Hiển thị ngày giờ | 15:03:38 26/06/2026 |
| **Trang 3** | Trạng thái kết nối GPRS và ngày giờ | AS: Ready, SD: Not enabled, S: Wait net 10s, 15:03:38 26/06/2026 |
| **Trang 4** | Thông tin cảnh báo | Out of Threshold, Low Battery 25%, Deviation time 68s, Store Fail at 13:35 |

#### Truy cập Menu Cấu hình
Để truy cập vào Menu Cấu hình, trước tiên cần phải đăng nhập tài khoản:
1. Từ Màn hình chính, nhấn **Enter** để đăng nhập tài khoản.
2. Dùng bàn phím nhập ký tự điền thông tin **TÀI KHOẢN (ACCOUNT)** và nhấn **Enter**.
3. Nhập **MẬT KHẨU (PASSWORD)** và nhấn **Enter**.

**Sơ đồ thao tác:**
- **Màn hình chính** → [Enter] → **ACCOUNT: admin** → [Enter] → **PASSWORD: \*\*\*\*\*\*** → [Enter] → **Menu Cấu hình**.
- Trong Menu Cấu hình, nhấn phím **LÊN/XUỐNG** để chọn mục, nhấn **Enter** để vào chi tiết.

---

## Cài đặt tổng quan (GENERAL)

Từ Menu cấu hình, sử dụng nút **(DOWN)** hoặc **(UP)** để di chuyển con trỏ đến mục **GENERAL** và nhấn phím **(ENTER)**.
*Ghi chú: Tại bất kỳ bước nào, nhấn phím **(BACK)** để quay lại bước trước hoặc hủy thay đổi giá trị.*

### 1. Chỉnh trạng thái thông số bằng tay (SENSOR STATUS)
Chức năng này điều chỉnh trạng thái các thông số khi bộ phân tích không tự động chuyển trạng thái đo đạc.

**Các trạng thái khả dụng:**
- SCAN
- MRU
- GICON
- D4-20mA
- CODEL
- RUN
- CALIB
- ERROR
- DI INPUT

**Thao tác:**
1. Từ menu **GENERAL**, chọn **SENSOR STATUS** → **(ENTER)**.
2. Chọn thông số muốn thay đổi bằng phím **(UP)/(DOWN)** → **(ENTER)**.
3. Di chuyển con trỏ đến mục **SOURCE** → **(ENTER)**.
4. Sử dụng phím **(UP)/(DOWN)** để chọn trạng thái mới.
5. Nhấn **(ENTER)** để xác nhận.

### 2. Cấu hình thời gian (DATE&TIME)
Cho phép cấu hình thời gian thủ công, tự động cập nhật, chỉnh độ lệch và cảnh báo.

#### Cấu hình thời gian thủ công (CHANGE DATE & TIME)
1. Chọn **CHANGE DATE & TIME** → **(ENTER)**.
2. Nhấn **(ENTER)** lần nữa để vào chế độ chỉnh sửa.
3. Dùng **(UP)/(DOWN)** để tăng/giảm giá trị; dùng **(LEFT)/(RIGHT)** để di chuyển giữa: HOUR, MINUTE, SECOND, DAY, MONTH, YEAR.
4. Nhấn **(ENTER)** để lưu.

#### Cấu hình tự động cập nhật thời gian (INTERNET TIME)
Thiết bị tự động so sánh thời gian với Server chu kỳ 1 ngày.
- **TIME SERVER**: Máy chủ thời gian cập nhật (Khuyến cáo: chỉ dành cho kỹ thuật).
- **AUTO UPDATE**: Bật/Tắt (ON/OFF) tự động cập nhật.
- **DEVIATION**:
    - **THRESHOLD**: Chỉnh ngưỡng lệch cho phép (0-99.999.999s).
    - **ALARM**: Bật/Tắt báo động khi lệch quá ngưỡng hoặc pin CMOS yếu (< 26%).
    - **CURRENT**: Hiển thị độ lệch hiện tại (giây).

#### Múi thời gian (TIME ZONE) & Pin (BATTERY)
- **TIME ZONE**: Hiển thị múi giờ hệ thống (Mặc định +7).
- **BATTERY**: Hiển thị lưu lượng pin CMOS.

### 3. Chu kỳ lưu và truyền dữ liệu (SAMPLE INTERVAL)
1. Từ menu **GENERAL**, chọn **SAMPLE INTERVAL** → **(ENTER)**.
2. Nhấn **(ENTER)**, dùng phím số nhập giá trị mới.
3. Nhấn **(ENTER)** để xác nhận (Mặc định: 5 phút).

### 4. Thời gian tính trung bình (SAMPLE AVERAGE)
1. Từ menu **GENERAL**, chọn **SAMPLE AVERAGE** → **(ENTER)**.
2. Nhấn **(ENTER)**, dùng phím số nhập giá trị.
3. Nhấn **(ENTER)** để xác nhận (Mặc định: 0 giây - không tính trung bình).

### 5. Cấu hình tủ tự động lấy mẫu (AUTO SAMPLER)
1. **PROTOCOL**: Chọn phương thức giao tiếp (HTTP hoặc MODBUS).
2. **THRESHOLD**: Bật/Tắt (Enable/Disable) lấy mẫu theo ngưỡng. Nếu Enable, cấu hình **Max Value** (ngưỡng trên) và **Min Value** (ngưỡng dưới).
3. **REMOTE SERVER**: Nhập địa chỉ Server điều khiển (Mặc định: `laymau.quantraconline.com`).
4. **STATION**: Cài đặt mã trạm điều khiển máy lấy mẫu.

### 6. Cài đặt báo động thông số (ALARM SETUP)
1. **OVER THRESHOLD**: Cài đặt ngưỡng cảnh báo **THRESHOLD 1** và **THRESHOLD 2** cho từng cảm biến. (Nếu Min = Max là tắt ngưỡng).
2. **UNCHANGED VALUE**: Cài đặt số chu kỳ dữ liệu không thay đổi để báo động (Mặc định = 0: tắt).

### 7. Cài đặt lại dữ liệu lấy mẫu (RESET SAMPLE)
Dùng để reset số mẫu đã lấy về 0 (Mặc định 12 mẫu sẽ báo động hết mẫu).

### 8. Xuất dữ liệu thông số (EXPORT DATA)
- Cho phép trích xuất dữ liệu qua FTP.
- Lựa chọn: **BY MONTH** (theo tháng) hoặc **ALL DATA** (toàn bộ dữ liệu).

### 9. Cấu hình FTP Server (FTP CONFIG)
Cấu hình tối đa 6 Server FTP để gửi dữ liệu về Sở hoặc trung tâm điều hành.
- **STATION**: Mã trạm (Ví dụ: HCM_ABCD_NUOABC).
- **HOST**: IP hoặc đường dẫn Server.
- **PORT**: Cổng truyền dữ liệu (Mặc định 21).
- **FOLDER**: Thư mục đích trên Server.
- **USERNAME/PASSWORD**: Thông tin đăng nhập FTP.
- **SELECT CHANNEL**: Chọn cảm biến cần gửi.
- **METHOD SEND**: Chọn Ethernet hoặc 4G.
- **ALARM**: Báo động khi truyền tin lỗi.

Ta chọn thông số muốn thay đổi bằng cách di chuyển phím **DOWN** hoặc phím **UP**, sau đó nhấn phím **ENTER**.

Nhấn phím **ENTER** một lần nữa để thay đổi trạng thái của kênh. Thay đổi cài đặt bằng cách nhấn phím **DOWN** hoặc phím **UP**, bao gồm 2 lựa chọn: **Apply**; **None**.

Chọn cài đặt ta muốn thay đổi rồi nhấn phím **ENTER**.

#### Clear data
Thao tác cấu hình như sau:
1. Chọn **CLEAR DATA** và nhấn phím **ENTER** để đi đến màn hình cấu hình.
2. Nhấn phím **ENTER** để xác nhận xóa dữ liệu.

#### Method send
Thao tác cấu hình như sau:
1. Chọn **METHOD SEND**. Nhấn phím **ENTER** để đi đến màn hình cấu hình.
2. Sử dụng phím **DOWN** hoặc phím **UP** để thay đổi giá trị, bao gồm: **via SIM**; **via ETH**.
3. Nhấn phím **BACK** để thoát.

#### Alarm
Thao tác cấu hình như sau:
1. Chọn **ALARM**. Nhấn phím **ENTER** để đi đến màn hình cấu hình.
2. Sử dụng phím **DOWN** hoặc phím **UP** để thay đổi giá trị, bao gồm: **enable**; **disable**.
3. Nhấn phím **BACK** để thoát.

#### System info
Thao tác cấu hình như sau:
1. Chọn **SYSTEM INFO**. Nhấn phím **ENTER** để đi đến màn hình cấu hình.
2. Sử dụng phím **DOWN** hoặc phím **UP** để thay đổi giá trị, bao gồm: **Apply**; **None**.
3. Nhấn phím **BACK** để thoát.

### Cài đặt thẻ nhớ (SD CONFIG)
Thao tác cấu hình như sau:
Từ menu **GENERAL**, chọn **SD CONFIG**, rồi nhấn phím **ENTER** để đi đến màn hình cấu hình.

#### Kích hoạt thẻ nhớ Enable card
1. Chọn **ENABLE CARD**. Nhấn phím **ENTER** để kích hoạt.
2. Sử dụng phím **DOWN** hoặc phím **UP** để thay đổi giá trị, bao gồm: **Enable**; **Disable**.

#### Kiểm tra thẻ nhớ Check card
1. Chọn **ENABLE CARD**. Nhấn phím **ENTER** để kiểm tra thẻ nhớ.

#### Xóa dữ liệu Clear data
1. Chọn **CLEAR DATA**. Nhấn phím **ENTER**.
2. Nhấn phím **ENTER** để xác nhận xóa dữ liệu.

#### Cấu hình Station
1. Chọn **STATION**. Nhấn phím **ENTER**.
2. Nhấn phím **ENTER** để cài đặt mã trạm.
3. Sử dụng bàn phím để nhập giá trị.
4. Nhấn phím **ENTER** để xác nhận.

#### Cấu hình đường dẫn lưu file
1. Chọn **PATH**. Nhấn phím **ENTER**.
2. Nhấn phím **ENTER** để cài đặt đường dẫn.
3. Sử dụng bàn phím để nhập giá trị.
4. Nhấn phím **ENTER** để xác nhận.

### Thông tin thiết bị (INFORMATION)
Thao tác cấu hình như sau:
Từ menu **GENERAL**, chọn **INFORMATION**, rồi nhấn phím **ENTER** để đi đến màn hình xem thông tin.

---

## Cài đặt hệ thống (SYSTEM)
Từ Menu cấu hình, sử dụng nút **DOWN** hoặc **UP** để di chuyển con trỏ đến mục **SYSTEM** và nhấn phím **ENTER**.

### Cài đặt giá trị thập phân (VALUES RESOLUTION)
1. Từ menu **SYSTEM**, chọn **VALUES RESOLUTION**, rồi nhấn phím **ENTER**.
2. Chọn thông số cần cài đặt rồi nhấn phím **ENTER**.
3. Sử dụng nút **DOWN** hoặc **UP** để cài đặt giá trị thập phân. Nhấn phím **ENTER** để xác nhận.

### Cài đặt giá trị âm (VALUES NEGATIVE)
1. Từ menu **SYSTEM**, chọn **VALUES NEGATIVE**, rồi nhấn phím **ENTER**.
2. Chọn thông số cần cài đặt rồi nhấn phím **ENTER**.
3. Sử dụng nút **DOWN** hoặc **UP** để thay đổi giá trị (**Enable**; **Disable**). Nhấn phím **ENTER** để xác nhận.

### Cài đặt đầu vào 4-20mA (4-20mA SETUP)
1. Từ menu **SYSTEM**, chọn **4-20mA SETUP**, rồi nhấn phím **ENTER**.
2. Sử dụng nút **DOWN** hoặc **UP** để chọn kênh cài đặt rồi nhấn phím **ENTER**.
3. Sử dụng bàn phím để nhập và xác nhận lần lượt các giá trị: **yMax**, **xMax**, **yMin**, **xMin**.
4. Màn hình hiển thị cấu hình thành công.

### Cài đặt nguồn dữ liệu cho kênh cảm biến (VALUE SOURCE)
1. Từ menu **SYSTEM**, chọn **VALUE SOURCE**, rồi nhấn phím **ENTER**.
2. Chọn kênh cảm biến cần cài đặt rồi nhấn phím **ENTER**.
3. Sử dụng nút **DOWN** hoặc **UP** để thay đổi nguồn dữ liệu. 
   * **Giá trị cho phép:** A0-A8; RTU1-RTU5; Total0-Total7; T0Date – T7Date; T0DateA – T8DateA; Flow0-Flow7; GICON; LORA32; TCP.
4. Nhấn phím **ENTER** để xác nhận.

### Cài đặt đầu ra 4-20mA (4-20mA OUTPUT)
Từ menu **SYSTEM**, chọn **4-20mA OUTPUT**, rồi nhấn phím **ENTER**.

*   **Cài đặt nguồn dữ liệu cảm biến:** Chọn **VALUE SOURCE** -> Chọn đầu ra -> Chọn nguồn dữ liệu -> **ENTER**.
*   **Cài đặt giá trị tối thiểu:** Chọn **MIN VALUE** -> Chọn đầu ra -> Nhập giá trị từ bàn phím -> **ENTER**.
*   **Cài đặt giá trị tối đa:** Chọn **MAX VALUE** -> Chọn đầu ra -> Nhập giá trị từ bàn phím -> **ENTER**.
*   **Cài đặt giá trị kiểm thử:** Chọn **TEST VALUE** -> Chọn đầu ra -> Nhập giá trị từ bàn phím -> **ENTER**.

### Cài đặt thông số MODBUS (DATA MODBUS RTU)
Từ menu **SYSTEM**, chọn **DATA MODBUS RTU**, rồi nhấn phím **ENTER**.

#### Cài đặt tham số truyền dữ liệu (CONFIG MODBUS)
1. **Rs485:** Chọn Enable; Disable.
2. **Baudrate:** Chọn tốc độ truyền.
3. **Parity:** Chọn NONE; ODD; EVEN.
4. **Function:** Cài đặt ID thiết bị.
5. **Float:** Cấu hình kiểu **little-endian** hoặc **big-endian**.

#### Cài đặt địa chỉ & Kiểu dữ liệu
*   **VALUE ADDRESS:** Chọn kênh cảm biến -> Thay đổi giá trị địa chỉ -> **ENTER**.
*   **VALUE TYPE:** Chọn kênh cảm biến -> Chọn kiểu dữ liệu (**float**; **int32**; **int16**) -> **ENTER**.

### Cài đặt thông số MODBUS TCP (DATA MODBUS TCP)
Từ menu **SYSTEM**, chọn **DATA MODBUS TCP**, rồi nhấn phím **ENTER**.

1. **TCP ON:** Chọn Disable; Enable.
2. **TCP FLOAT:** Chọn **CDAB** (Little-Endian) hoặc **ABCD** (Big-Endian).
3. **TCP IP:** Nhập địa chỉ IP MODBUS TCP cho thiết bị.
4. **Địa chỉ & Kiểu dữ liệu:** Tương tự cấu hình Modbus RTU.

### Cài đặt thông số lấy mẫu GICON (DATA FLOW)
Từ menu **SYSTEM**, chọn **DATA FLOW**, rồi nhấn phím **ENTER**.
*   **GICON PARAM CODE:** Nhập mã thông số GICON từ bàn phím.
*   **SELECT CHANNEL:** Chọn thông số và gán mã GICON tương ứng.

### Cài đặt thông số lấy mẫu LORA32 (DATA LORA32)
Thao tác tương tự mục GICON nhưng chọn **LORA32 PARAM CODE** và **SELECT CHANNEL** trong menu LORA32.

### Cài đặt tín hiệu đầu vào xung (PULSE SETUP)
Từ menu **SYSTEM**, chọn **PULSE SETUP**, rồi nhấn phím **ENTER**.
*   **SET TOTAL:** Cài đặt tổng thể tích cho từng ngõ vào.
*   **CALIB PULSE:** Hiệu chỉnh giá trị xung.
*   **SET WIDTH PULSE:** Cài đặt độ rộng xung.
*   **RESET PULSE LOST:** Cài đặt lại số xung bị mất.
*   **SET MAX PULSE LOST:** Cài đặt giới hạn số xung bị mất tối đa.

### Các hệ số hiệu chỉnh (CORRECTION)
*   **Hệ số nhân (CORRECTION FACTOR):** Chọn ngõ vào -> Nhập giá trị từ bàn phím -> **ENTER**.
*   **Hệ số cộng (CORRECTION SPAN):** Chọn ngõ vào -> Nhập giá trị từ bàn phím -> **ENTER**.
*   **Hệ số oxy (OXYGEN CORRECTION):** Cài đặt **OXYGEN REFERENCE** (Tham khảo) và **OXYGEN MEASUREMENT** (Đo lường).

### Quản trị hệ thống
*   **ERASE ALL DATA:** Xóa toàn bộ dữ liệu lưu trữ.
*   **FACTORY RESET:** Khôi phục cài đặt gốc của thiết bị.
*   **NUMBER OF VALUES:** Cài đặt số lượng kênh cảm biến sẽ sử dụng.
*   **VALUES NAME:** Đặt tên cho từng kênh cảm biến.
*   **VALUES UNIT:** Đặt đơn vị đo cho từng kênh cảm biến.

### Cập nhật cấu hình (UPDATE CONFIG)
*   **EXPORT CONFIG:** Xuất cấu hình hiện tại của máy.
*   **IMPORT CONFIG:** Nhập cấu hình vào máy.
    *   **IMPORT FROM SD:** Nhập file cấu hình từ thẻ nhớ.
    *   **EXPORT TO SD:** Xuất file cấu hình ra thẻ nhớ.

### Cài đặt thay đổi tài khoản (CHANGE ACCOUNT)
1. Chọn **CHANGE ACCOUNT**.
2. Lựa chọn tài khoản **ACCOUNT#(0-3)** để thay đổi tên người dùng và mật khẩu.

---

## Cài đặt ngõ vào và ngõ ra kỹ thuật số (DIGITAL IN/OUT)
Từ Menu cấu hình, chọn **DIGITAL IN/OUT** và nhấn phím **ENTER**.

### Cài đặt ngõ vào (DIGITAL INPUTS)
Chọn ngõ vào và thiết lập chế độ hoạt động:
*   **Chế độ:** NONE; SAMPLE ACTIVE; SAMPLE OK; DETECT 220V; DETECT PUMP; ERROR PUMP; STOP ALARM; PULSE INPUT; CALIB DI(0-7); ERR DI(0-7).

### Cài đặt ngõ ra (DIGITAL OUTPUTS)
Chọn ngõ ra và thiết lập chế độ hoạt động:
*   **Chế độ:** NONE; ALARM 1; ALARM 2; ALARM DATA; LOST 4-20mA; LOST SCAN; ALARM NET; WARNING THRESH; OVER THRESHOLD; SAMPLE ERROR; NEW SAMPLE; AIR CLEAN; PUMP; DO(0-7); TAKE SAMPLE; CHECK POWER; MOVE SAMPLE.

### Cài đặt ngõ vào mở rộng (EXTERNAL INPUTS)
*   **Chế độ:** NONE; SAMPLE ACTIVE; DETECT 220V; DETECT PUMP; ERROR PUMP; PULSE INPUT; CALIB POINT; ERROR POINT.

---

## Cài đặt kết nối Wifi (WIFI/DEVICE)
Từ Menu cấu hình, chọn **WIFI/DEVICE** và nhấn phím **ENTER**.

*   **SCAN WIFI:** Tìm SSID, chọn mạng và nhập mật khẩu.
*   **WIFI INFO:** Xem thông tin kết nối hiện tại.
*   **WIFI POWER:** Bật/Tắt module Wifi.
*   **OTA (WIFI POWER):** Bật/Tắt chức năng cập nhật qua mạng cho ESP.

---

# Vận hành

## Data Logger

### Hiển thị dữ liệu
Sau khi cấp nguồn, màn hình chờ xuất hiện để khởi động các thành phần (khoảng 2 giây).
*   *Hình 9: Màn hình chờ khởi động*

Màn hình chính hiển thị các thông số đo đạc thực tế:
*   **pH:** Giá trị pH hiện tại.
*   **SS (TSS):** Giá trị TSS/SS (mg/L).
*   **COD:** Giá trị COD (mg/L).
*   **TMP:** Giá trị nhiệt độ (°C).
*   **CLR:** Giá trị Độ màu (Pt-Co).
*   **FLW:** Giá trị Lưu lượng tức thời (m³/h).
*   **Sample:** Bộ đếm số mẫu máy đã lấy. Cần reset sau khi lấy mẫu ra khỏi máy (mục 6.3.5.2).

*Lưu ý: Tùy dự án có thể hiển thị thêm NH4, PO4... theo Thông tư 10/2021/TT-BTNMT.*

### Trích xuất dữ liệu
Sử dụng phần mềm **EMSExportData.exe** qua cổng COM:
1. **Cấu hình phần mềm:**
   *   **Port name:** Chọn cổng COM tương ứng.
   *   **Baud rate:** 115200.
   *   **Parity:** None.
   *   **Data bits:** 8.
   *   **Stop bits:** One.
2. Nhấn **Export!**, chọn nơi lưu file. Phần mềm sẽ hiển thị "Waiting for data...".
3. **Trên Datalogger:** Tại màn hình chính, nhấn **ENTER**, đăng nhập tài khoản **Admin** để bắt đầu truyền dữ liệu.

Nhấn phím **Down** hoặc **Up** để chọn đến mục **GENERAL** -> **EXPORT DATA**. Nhấn **Enter** để vào.

Lựa chọn Station để xuất dữ liệu bằng phím **Down** hoặc **Up**, để chọn nhấn **Enter**. Sau đó lựa chọn xuất dữ liệu theo tháng hoặc toàn bộ dữ liệu bằng phím **Down** hoặc **Up**, để chọn nhấn **Enter**. Nếu chọn theo tháng, dùng phím **Down** hoặc **Up** chọn tháng, nhấn **Enter** bắt đầu quá trình xuất dữ liệu.

*Hình 13: Chọn thời khoảng xuất dữ liệu*

Nếu không có dữ liệu để trích xuất, màn hình sẽ báo “No data to export”, nhấn **Back** để thoát ra lại màn hình chọn thời khoảng.

*Hình 14: Không có dữ liệu để xuất dữ liệu*

Khi có dữ liệu, Datalogger chuyển sang trạng thái gửi dữ liệu. Lúc này nếu muốn tạm dừng bấm **Enter**, thoát ra nhấn giữ phím **Back**.

*Hình 15: Hoàn tất trích dữ liệu*

Sau khi Sending được 100%, màn hình báo Finish. Phần mềm Export Data báo DONE!. File excel được lưu tại nơi đã chọn trước đó.

### Xóa dữ liệu

Để xóa dữ liệu lưu trong Datalogger thao tác như sau:

1. Từ Màn hình chính (Hình 10) nhấn **Enter** để vào phần nhập Account và Password.
2. Nhập Account và Password của admin.
3. Nhấn phím **Down** hoặc **Up** để chọn đến mục cần cài đặt **SYSTEM** -> **CLEAR EVENT**. Nhấn **Enter** để vào phần cài đặt.

*Hình 16: Màn hình xóa dữ liệu*

Nhấn **Enter** để đồng ý xóa, nhấn **Back** để từ chối và thoát ra.

### Tùy chỉnh trạng thái cảm biến

Trong một vài trường hợp, cảm biến không trong quá trình hoạt động bình thường như đang vệ sinh, hiệu chuẩn hoặc hư hỏng; để tránh việc đo đạc gửi dữ liệu về Sở TNMT gây hiểu nhầm – Datalogger có chức năng tùy chỉnh trạng thái hoạt động của cảm biến. Thao tác như sau:

1. Từ Màn hình chính (Hình 10) nhấn **Enter** để vào phần nhập Account và Password.
2. Nhập Account và Password của admin.
3. Nhấn phím **Down** hoặc **Up** để chọn đến mục cần cài đặt **GENERAL** -> **SENSORS STATUS**. Nhấn **Enter** để vào phần cài đặt.
4. Dùng phím **Down** hoặc **Up** thay đổi các thông số, nhấn Phím **Enter** để chọn thông số. Nhấn phím **Down** hoặc **Up** để thay đổi trạng thái.

Các trạng thái khả dụng: **run** – **calib** – **error**.

*Hình 17: Màn hình thay đổi trạng thái Sensor*

Sau khi chọn, nhấn **Back** để thoát về Menu.

## Phần mềm giám sát

### Cấu hình phần mềm

#### Cấu hình cổng COM

Kết nối Datalogger với máy tính thông qua bộ chuyển đổi tín hiệu RS485 – USB. Lần lượt chân **43 - A**, **44 - B**.

Kiểm tra kết nối RS485 theo hướng dẫn mục 5.5.1. Truyền thông RS485.

Mở phần mềm GIÁM SÁT MÔI TRƯỜNG (ENVIRONMENT MONITORING APPLICATION) tiến hành cấu hình như sau:

*Hình 18: Serial Port Setting*

**Cấu hình thông số:**
Người dùng vào menu **Settings** > **Configure Serial Port**:
Cửa sổ Configure Serial Port xuất hiện với các thông số cấu hình:
- **Port name:** Chọn COM phù hợp (vào Device Manager kiểm tra).
- **Baud rate:** Chọn 9600.
- **Parity:** None
- **Data bits:** 8
- **Stop bits:** One

Khi thiết lập xong thì bấm **Save**. Bấm **Quit** để thoát cửa sổ cấu hình cổng COM.

#### Cài đặt ngưỡng giới hạn

Người dùng vào menu **Settings** > **Set Thresholds**.

*Hình 19: Cửa sổ Cài đặt ngưỡng giới hạn*

Cửa sổ Parameter Threshold Configuration sẽ hiện ra với một bảng các thông số đang quan trắc, gồm: tên thông số, ngưỡng dưới (Min threshold), ngưỡng trên (Max threshold).

Khi đã thực hiện xong thao tác cập nhật thông tin, người dùng bấm vào nút **Save** để lưu vào hệ thống, bấm **Quit** để thoát.

### Hiển thị dữ liệu

Chương trình cho phép xem dữ liệu mới nhất của từng thông số. 
- Ô đầu tiên (màu xám, góc trên bên trái): Hiển thị thời gian của dữ liệu.
- Các ô còn lại: Hiển thị dữ liệu từng thông số, với đơn vị và giới hạn theo Quy chuẩn của Bộ TNMT.

**Cảnh báo:** Khi có bất kỳ thông số nào vượt ngưỡng hoặc dưới ngưỡng, màu của ô chuyển thành màu đen nhấp nháy, và máy tính sẽ phát ra tiếng bíp ngắt quãng.

**Giao diện chính:**
- Thanh menu: 
  - **Data:** Xem dữ liệu dạng bảng và đồ thị.
  - **Settings:** Cấu hình cổng COM, cấu hình các thông số đo.
  - **Help:** Xem hướng dẫn sử dụng.
- Nút **Start**.

*Hình 20: Cửa sổ màn hình chính*

Ở góc trên bên phải có nút **Start**. Người dùng bấm vào nút này để phần mềm bắt đầu nhận dữ liệu. Ứng dụng sẽ kết nối đến cổng COM. Nếu cấu hình đúng, nút Start sẽ mất đi. Những lần chạy sau ứng dụng sẽ tự động start. Nếu không kết nối được, cần kiểm tra lại cấu hình cổng COM.

### Trích xuất dữ liệu

#### Xuất dữ liệu dạng số

Người dùng vào menu **Data** > **Generate Report**:

*Hình 21: Xuất dữ liệu Excel*

Cửa sổ Report Data sẽ hiện ra:
- Lọc dữ liệu theo khoảng thời gian (**From… to…**) định dạng ngày/tháng/năm.
- Chọn độ phân giải dữ liệu (phút): **1, 5, 10, 20, 30, 60**.
- Bấm nút **Generate** để xem kết quả. Dữ liệu sắp xếp theo thứ tự thời gian giảm dần.
- Để xuất báo cáo Excel (.xls), bấm vào nút biểu tượng Excel, chọn nơi lưu và đặt tên file. 

*Lưu ý: Máy tính phải cài Microsoft Excel để sử dụng chức năng này.*

#### Xuất dữ liệu dạng đồ thị

Người dùng vào menu **Data** > **View Chart**.

*Hình 22: Xuất đồ thị*

Cửa sổ View Chart hiện ra:
- Chọn thông số cần xem.
- Lọc theo khoảng thời gian (**From… to…**) định dạng ngày/tháng/năm giờ:phút:giây.
- Chọn độ phân giải dữ liệu (phút): **1, 5, 10, 20, 30, 60**.
- Bấm nút **View** để xem kết quả.

### Báo động vượt ngưỡng

Khi các giá trị đo vượt giới hạn cho phép, hệ thống cảnh báo bằng hiện tượng nháy đen tại thông số đó và phát âm thanh báo động.

# Kiểm tra Data Logger

## Kiểm tra Trạng thái cơ bản

Từ Màn hình chính (Hình 10) nhấn phím **Down** để xem thời gian, trạng thái AS, thẻ SD và kết nối thẻ SIM.

*Hình 23: Kiểm tra kết nối*

## Kiểm tra Phiên bản Data Logger

1. Từ Màn hình chính (Hình 10) nhấn **Enter** để đăng nhập (Account/Password admin).
2. Nhấn phím **Down** hoặc **Up** để chọn **GENERAL** -> **INFORMATION**. Nhấn **Enter**.

*Hình 24: Thông tin từ Datalogger*

## Kiểm tra input và output

1. Từ Màn hình chính (Hình 10) nhấn **Enter** để đăng nhập admin.
2. Nhấn phím **Down** hoặc **Up** để chọn **TEST DIGITAL INOUT**. Nhấn **Enter**.
3. Nhấn các phím từ **0-7** để kiểm tra từng ngõ Output tương ứng.
   - Output là kênh relay thường hở, khi bật chân output sẽ kết nối với chân **COM – 28**.
4. Kiểm tra ngõ Input: Kết nối chân **COM – 64** vào **GND**. Lần lượt kích **VIN** vào các chân Input. Chân nào được kích sẽ hiện lên màn hình.

*Hình 25: Test Input Output*

Nhấn **Back** để kết thúc.

## Kiểm tra Nút nhấn

1. Vào mục **TEST** -> **TEST BUTTON, BUZZER**. Nhấn **Enter**.
2. Nhấn phím bất kỳ, tên phím sẽ hiện lên màn hình tương ứng.

*Hình 26: Test nút nhấn*

## Kiểm tra Loa báo động

Thực hiện tương tự bước kiểm tra nút nhấn, khi nhấn phím bất kỳ loa sẽ phát tiếng Bíp.

## Kiểm tra giao tiếp

### Kiểm tra cổng COM
- Kết nối Datalogger với máy tính qua cổng COM.
- Cấu hình phần mềm (Hercules/Terminal): **Baud 115200**, Parity None, Data 8, Stop 1.
- Vào **TEST COMMUNICATION** -> Nhấn phím **1** để enable. Máy tính sẽ nhận dòng chữ “TEST USART1”.

### Kiểm tra Giao tiếp RS232 – 1
- Kết nối qua chân **37 - Rx1, 38 - Tx1, 39 - GND**.
- Cấu hình phần mềm: **Baud 9600**, Parity None, Data 8, Stop 1.
- Vào **TEST COMMUNICATION** -> Nhấn phím **2** để enable. Máy tính sẽ nhận dòng chữ “TEST USART5”.

### Kiểm tra Giao tiếp RS232 – 2
- Kết nối qua chân **40 - Rx2, 41 - Tx2, 42 - GND**.
- Cấu hình phần mềm: **Baud 9600**, Parity None, Data 8, Stop 1.
- Vào **TEST COMMUNICATION** -> Nhấn phím **3** để enable. Máy tính sẽ nhận dòng chữ “TEST USART2”.

### Kiểm tra Giao tiếp RS485
- Kết nối qua chân **43 - A, 44 - B**.
- Cấu hình phần mềm: **Baud 9600**, Parity None, Data 8, Stop 1.
- Vào **TEST COMMUNICATION** -> Nhấn phím **4** để enable. Máy tính sẽ nhận dòng chữ “TEST USART3”.

*Hình 27: Màn hình Test Communication*

# Các sự cố và quy trình khắc phục

## Datalogger

| Sự cố | Cách khắc phục |
| :--- | :--- |
| **Dữ liệu không gửi lên Server HTTP** | Kiểm tra trạng thái kết nối mục 8.1. Kiểm tra Domain và ID Server (mục 6.3.6). Kiểm tra SIM (nhắn tin/gọi điện). |
| **Dữ liệu không gửi lên Server FTP** | Kiểm tra kết nối FTP (mục 8.1). Kiểm tra đường truyền internet, modem, IP tĩnh của Sở TNMT theo Thông tư 10/2021. |
| **Dữ liệu không gửi về máy tính qua RS485** | Kiểm tra chân A-B. Kiểm tra Device Manager (Driver RS485-USB). Kiểm tra chức năng RS485 (mục 8.7.4). |
| **Máy lấy mẫu không hoạt động** | Kiểm tra kết nối vật lý. Kiểm tra cài đặt máy lấy mẫu EFCON. Kiểm tra I/O (mục 8.4). |
| **Không nhận dữ liệu 4-20 mA** | Kiểm tra kết nối dây. Kiểm tra hiệu chuẩn kênh 4-20 mA (mục 6.3.2). |
| **Không nhận dữ liệu RS232** | Kiểm tra kết nối với máy Gimat. Kiểm tra kênh truyền RS232 (mục 8.7.2). |

*Lưu ý: Không tự ý tháo Datalogger khi chưa có hướng dẫn từ nhà sản xuất.*

## Phần mềm giám sát

**Nguyên nhân phần mềm không nhận dữ liệu:**
1. **Đường truyền RS485 trục trặc:** Kiểm tra chân A-B, kiểm tra thiết bị chuyển đổi RS485-USB trong Device Manager.
2. **Cấu hình phần mềm sai:** Thiết lập lại thông số cổng COM như mục 7.2.

## Truyền nội bộ
- Kiểm tra đường truyền vật lý RS485.
- Kiểm tra nhận diện phần cứng trên máy tính.
- Kiểm tra test chức năng RS485 (mục 8.7.4).

## Truyền Online FTP
- Kiểm tra trạng thái "Send Complete" tại mục 8.1.
- Kiểm tra lại cấu hình Server FTP (mục 6.3.7).
- Kiểm tra modem internet và tính tuân thủ Thông tư 10/2021.

# Tùy biến Datalogger

Theo từng dự án và yêu cầu cụ thể của khách hàng, Datalogger có thể được thay đổi về kết nối và cấu hình. Mọi yêu cầu phát sinh vui lòng liên hệ nhà cung cấp Datalogger để được hỗ trợ kỹ thuật.