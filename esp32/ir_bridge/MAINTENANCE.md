# Bảo trì Jarvis ESP32-S3

Bản dùng hằng ngày tắt micro, truyền âm thanh, vỗ tay và học mã hồng ngoại.
Thiết bị vẫn có thể phát hồng ngoại, nhận lệnh Discord và gửi Wake-on-LAN.
Cổng USB vẫn nhận lệnh điều khiển thiết bị. Chỉ kết nối với máy tính tin cậy
hoặc dùng bộ nguồn riêng khi sử dụng hằng ngày.

## Kiểm tra sau khi nạp

1. Mở cổng USB dữ liệu ở 115200 baud. Gửi mỗi lệnh trên một dòng riêng.
2. Gửi `CMD PRIVACY_STATUS`. Kết quả cần là `MIC=OFF AUDIO=OFF CONFIG=LOCKED IR_LEARN=OFF`.
3. Gửi `CMD WOL_STATUS` sau khi Wi-Fi kết nối. Kiểm tra `CONNECTED` và
   `DISCORD 200`. Không cần bật máy thật để kiểm tra hai trạng thái này.

## Khi đổi Wi-Fi hoặc thông tin Discord

- Kiểm tra `src/wake_targets.local.h` trước khi build. Giữ file này ngoài Git.
- Sao lưu ứng dụng hiện tại. Chỉ nạp phần ứng dụng, giữ nguyên phân vùng NVS.
- Trên máy tin cậy, tạo bản bảo trì tạm bằng cách thêm
  `-DJARVIS_USB_PROVISIONING=1` vào các build flag hiện có. Bản này cho
  phép thay đổi cấu hình Wi-Fi và Discord qua USB. Không lưu thông tin
  đăng nhập trong mã nguồn hoặc nhật ký.
- Sau khi cập nhật, bỏ cờ tạm, build và nạp lại bản dùng hằng ngày.
  Kiểm tra trạng thái khóa, Wi-Fi và Discord như trên.

Khóa cấu hình USB chỉ áp dụng bên trong ứng dụng. Nó không ngăn nạp lại
firmware hoặc thay thế tính năng mã hóa NVS, flash hay Secure Boot.

## Quạt INVERTECK qua Discord

Bản hai LED dùng GPIO10 cho quạt và GPIO8 cho máy lạnh. Trên bản cũ
cả hai dùng GPIO8. [Sơ đồ thử một LED trên MB-102](fan-single-led.svg)
minh họa mạch cũ. Khi dùng cho quạt, chuyển dây tín hiệu sang GPIO10. Rút USB trước khi đấu. Kiểm tra nhãn chân trên bo thực tế
và xác định B/C/E theo đúng mã transistor hoặc máy thử linh kiện. Không đoán
thứ tự theo mặt phẳng vỏ TO-92. Mỗi nút nối dùng một dãy tiếp điểm riêng.

- 3V3 → 220 Ω, 1/4 W → anode TSAL6400 → cathode → C của 2N2222.
- GPIO10 → 1 kΩ → B. E nối GND trên ESP32. Dòng LED dự kiến khoảng 8–10 mA khi sáng.
- Cấp nguồn qua USB. Không nối điện với mạch quạt. Giữ GPIO9 cho nút đánh thức.
  Không cần module thu, MOSFET hay tụ 1000 µF khi thử ở khoảng cách gần.
- Hướng LED vào cửa sổ nhận IR của quạt từ vài cm. Cố định tạm trên phần tĩnh
  bên ngoài, tránh che mắt nhận remote hoặc vướng cánh quạt. Thử remote gốc.
  Dùng USB gửi riêng từng dòng `CMD OFF`, `CMD DEVICE_ON`, `CMD OFF`.
  Quan sát tốc độ và đảo gió trước khi cố định. Mã tốc độ và đảo gió là nút
  chuyển trạng thái. Nếu dùng remote xen kẽ, hãy tắt quạt rồi bật lại.

Sau khi nạp và kiểm tra Wi-Fi, thử Discord khi Jarvis trên Ubuntu đã dừng.
Chỉ sau khi xác nhận quạt hoạt động, đặt `ESP32_DISCORD_FAN_ENABLED=1` trong
môi trường Jarvis rồi chạy `systemctl --user restart jarvis.service` để tránh
phát trùng qua USB. Cờ này chỉ điều khiển việc nhường lệnh trên Ubuntu.
ESP32 tự nhận lệnh trực tiếp kể cả khi khóa Discord trên Ubuntu. Khi quay
lại firmware cũ, bỏ cờ và khởi động lại dịch vụ.

Lệnh `bật` hoặc sự kiện iPhone `home` đánh thức hai máy qua Wake-on-LAN,
bật máy lạnh Turbo ở nhiệt độ đã lưu và bật quạt mức 3 kèm đảo gió. Sau 15 phút
ESP32 chỉ tắt quạt. Bộ đếm chạy trên bo kể cả khi mất Wi-Fi và mất khi
bo khởi động lại. Gửi lại `bật` để tính lại 15 phút. Gửi `bật quạt` hoặc
`mở quạt` để chạy liên tục. `quay quạt` giữ nguyên bộ đếm.
Khi nhận `away` hoặc `tắt`, ESP32 ưu tiên gửi mã tắt máy lạnh trước loạt IR quạt.
Khi nhận `home` hoặc `bật`, ESP32 chờ 2 giây sau loạt tín hiệu quạt rồi mới phát lệnh máy lạnh.
Khi tắt cả hai, chờ 2 giây sau lần phát máy lạnh thứ hai rồi mới tắt quạt.
RMT của ESP32-S3 phát sóng mang 38 kHz cho GPIO8 (kênh 0, 3 khối) và GPIO10 (kênh 3, 1 khối).
`CMD IR_CHECK` thử cả hai kênh ở mức thấp. Không kiểm tra được ánh sáng hay phản ứng của thiết bị.
Thông báo hai lần chỉ được tạo sau khi hàm phát IR lần hai kết thúc.
Với `home`, `bật`, `away` và `tắt`, ESP32 phát lại đúng gói máy lạnh sau 3 giây.
Lệnh IR máy lạnh mới hủy lần phát lại. Không lặp tín hiệu quạt hay Wake-on-LAN.
Đây là phát dự phòng vì ESP32 không nhận được xác nhận từ máy lạnh.
Lệnh hẹn giờ PC và nút vật lý chỉ đánh thức máy.
Lệnh `tắt` hoặc `away` tắt ngay quạt và máy lạnh, hủy hẹn giờ quạt và để Jarvis trên Ubuntu xử lý `tắt pc`
(tắt Windows rồi cho Ubuntu ngủ sâu). Hai phần chạy độc lập. Ubuntu cần
đang thức và cho phép điều khiển nguồn qua Discord. Lệnh `tắt pc` không
tác động đến quạt hay máy lạnh, còn `tắt quạt` không tác động đến hai máy.

Mọi lệnh bật quạt (`bật`, `bật quạt`, `mở quạt` và các lệnh tương ứng
không dấu đã hỗ trợ) đều chọn mức 3 và tự bật đảo gió nếu ESP32 nhớ là đang
dừng. Lệnh bật lặp lại tránh gửi nút đảo gió lần nữa khi đã quay.
Khi quạt đang chạy, gửi `quay quạt` hoặc `quay quat` để đổi giữa đảo gió và
đứng yên. Mỗi lần gửi tương đương một lần nhấn nút đảo gió trên remote.
Chờ ESP32 báo đã phát tín hiệu trước khi gửi lệnh tiếp theo.

Dùng đúng tài khoản và kênh đã cấu hình. Gửi `bật quạt`, `mở quạt`, `tắt quạt`
hoặc bản không dấu. Trong một lần đọc, chỉ lệnh quạt hợp lệ mới nhất được
thực thi. Thông báo chỉ xác nhận đã phát IR. Không có cảm biến phản hồi.

Tài liệu [ESP32-S3](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32s3/esp-dev-kits-en-master-esp32s3.pdf),
[TSAL6400](https://www.vishay.com/docs/81011/tsal6400.pdf) và
[ví dụ P2N2222A của onsemi](https://www.onsemi.com/pdf/datasheet/p2n2222a-d.pdf).

## Máy lạnh qua Discord

Gửi `bật máy lạnh` hoặc `tắt máy lạnh` bằng tài khoản và kênh đã cấu hình.
ESP32 phát qua LED máy lạnh riêng do GPIO8 điều khiển. Lệnh Discord
`bật máy lạnh` tương đương `bật turbo`
hoặc `bật máy lạnh turbo` để bật làm lạnh có Turbo ở mức đã lưu. Mã USB `CMD AC_B` giữ nguyên 26 °C.
`tắt turbo` gửi lại trạng thái bật ở mức đã lưu, không Turbo, có thể bật máy đang tắt.
Muốn tắt hẳn, dùng `tắt máy lạnh` (mã USB `CMD AC_A`).
Xác nhận phát IR không cho biết máy lạnh có nhận được lệnh hay không.
Cần thử đúng máy và hướng LED vào mắt nhận. Lịch đánh thức máy tính không điều khiển máy lạnh.

Sau khi nạp bản có hỗ trợ máy lạnh, đặt `ESP32_DISCORD_AC_ENABLED=1`
trong dịch vụ Jarvis để nhường hai lệnh Discord này cho ESP32.
Nếu hạ phiên bản firmware, bỏ cờ rồi khởi động lại dịch vụ.

## Chỉnh nhiệt độ qua Discord

- `bật máy lạnh 25 độ` bật Turbo và đặt 25 °C.
- `máy lạnh 24 độ`, `tăng 1 độ`, `giảm 2 độ` giữ chế độ Turbo mà ESP32 nhớ.
  Nếu ESP32 đang ghi nhận máy tắt, chỉ lưu mức cho lần bật tiếp theo.
- `máy lạnh bao nhiêu độ` đọc mức đặt đã lưu từ 16 đến 32 °C, mặc định 26 °C.
  Đây là thông số ESP32 ghi nhớ, có thể lệch khi dùng remote hoặc máy bỏ lỡ IR.
- `tắt turbo` chuyển về làm lạnh thường. `tắt máy lạnh` tắt riêng máy lạnh.

## Hẹn bật và tắt quạt và máy lạnh qua Discord

Mỗi thiết bị có một lịch bật và một lịch tắt riêng, mỗi lịch chạy một lần.
Đặt lại cùng loại sẽ thay lịch trước. Nếu trùng giờ thì ưu tiên tắt. Không thay đổi lịch PC hoặc báo thức. Chỉ nhận tin trực tiếp
từ tài khoản và kênh đã cấu hình.

- `bật quạt sau 15 phút`, `bật máy lạnh sau 1h30`, `bật quạt và máy lạnh sau 30p`.
- `bật máy lạnh lúc 19h30`, `bật quạt lúc 7:00`, `bật quạt và máy lạnh lúc 20h`.
- `tắt quạt sau 30 phút`, `tắt máy lạnh lúc 23h`, `tắt quạt và máy lạnh lúc 23h30`.
- `hủy lịch tắt quạt` chỉ hủy giờ tắt. `hủy lịch bật máy lạnh` chỉ hủy giờ bật.
- `lịch quạt`, `lịch máy lạnh`, `lịch quạt và máy lạnh`.
- Hủy cả giờ bật và tắt bằng `hủy lịch quạt`, `hủy lịch máy lạnh`, `hủy lịch quạt và máy lạnh`.

Khoảng chờ từ 1 đến 1440 phút tính theo lúc gửi tin. Số không có đơn vị
được hiểu là phút. Giờ cố định dùng giờ Việt Nam và chuyển sang ngày mai
nếu giờ đó đã qua. Đợi Discord báo thời điểm ESP32 đã lưu. Lệnh tắt ngay
và sự kiện rời nhà không hủy lịch tương lai. Dùng lệnh hủy riêng nếu cần.

Đến giờ bật, máy lạnh nhận lệnh Turbo ở nhiệt độ đã lưu, quạt nhận lệnh bật riêng kèm
đảo gió, không tự tắt sau 15 phút. ESP32 cần có nguồn và đã đồng bộ giờ.
Lịch lưu trong NVS. Sau khi khởi động lại, ESP32 bỏ qua lịch trễ hơn
3 phút. Thông báo đã phát không xác nhận thiết bị đã nhận tín hiệu.
