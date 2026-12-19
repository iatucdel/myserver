# Datalogger BKIT STM32F407 chạy Zephyr

## Flash Sector 11 lưu cấu hình

Địa chỉ cơ sở theo offset của phân vùng storage_partition là 0x000e0000 tính từ đầu Flash nội. Dung lượng 128 KB (131072 byte). Mỗi slot cấu hình rộng 1024 byte. Phân vùng có 128 slot. Đây là vùng cấu hình, không phải nhật ký đo trên thẻ SD.

Nguồn trong Datalogger_zephyr- gồm app.overlay (storage_partition) và src/services/channel_manager.c (FLASH_SLOT_SIZE).

## Bàn phím 16 nút và khóa khi nhập sai mã PIN

Bàn phím 16 nút của trạm giao tiếp qua hai IC 74HC165 mắc nối tiếp trên bus SPI1. Khi nhập sai mã PIN 3 lần liên tiếp, trạm khóa bàn phím 30 giây.

Nguồn trong Datalogger_zephyr- gồm app.overlay (spi1), bsp_button_zephyr.c và app_fsm.c (auth_failed_attempts, auth_lockout_until_tick).
