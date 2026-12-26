# Bật và tắt khi về nhà hoặc rời nhà

iPhone xử lý vị trí bằng Phím tắt. Discord nhận sự kiện và thời điểm, nên chỉ dùng kênh riêng. Ai có URL webhook đều có thể giả sự kiện. Không gửi URL vào chat hoặc lưu vào Git. Xóa webhook trong Discord nếu lộ URL.

## Cài một lần

1. Trong Discord máy tính, mở Sửa kênh ở kênh lệnh của Jarvis, chọn Tích hợp, Webhooks, tạo Jarvis GPS và lưu vào đúng kênh.
2. Trong URL dạng `https://discord.com/api/webhooks/ID/TOKEN`, chỉ dùng dãy số ID để cấu hình máy. Đặt `#define JARVIS_GPS_WEBHOOK_ID "ID"` ở `src/phone_presence.local.h`, biên dịch và nạp ESP32. Đặt `JARVIS_GPS_WEBHOOK_ID=ID` trong môi trường của dịch vụ Jarvis rồi khởi động lại dịch vụ. Không có ID thì bỏ qua webhook.
3. Trên iPhone, vào Phím tắt → Tự động hóa → + → Rời khỏi. Chọn nhà, mọi lúc, Chạy ngay lập tức. Thử bán kính 250 m để giảm kích hoạt do GPS lệch. Tạo mục tự động hóa trống.
4. Thêm URL và dán URL webhook đầy đủ. Thêm Lấy nội dung của URL, mở tùy chọn, chọn POST, phần nội dung yêu cầu chọn JSON. Thêm trường Văn bản có khóa `content`. Lần thử đầu dùng giá trị `test`, chạy thử và cho phép kết nối nếu iOS hỏi. Kiểm tra kênh có tin test, sau đó thay bằng `away` và lưu. Không bấm chạy thử sau khi thay vì Windows có thể mất dữ liệu chưa lưu.
5. Tạo tự động hóa thứ hai với Đến, chọn cùng địa điểm, thử bán kính 150 m, mọi lúc, Chạy ngay lập tức. Dùng cùng URL và POST JSON, giá trị `content` là `home`.
6. Tắt cả hai tự động hóa trong Phím tắt khi không dùng. Xóa webhook để ngắt quyền từ phía Discord.

## Hoạt động

- `away` yêu cầu ESP32 tắt ngay quạt và máy lạnh, hủy bộ đếm quạt. Jarvis trên Ubuntu đang chạy, có kết nối Discord và cho phép lệnh nguồn sẽ yêu cầu Windows tắt rồi cho Ubuntu ngủ sâu theo luồng lệnh tắt hiện có. Nếu Ubuntu đã ngủ, ESP32 không tự tắt được Windows. Nếu Windows không xác nhận lệnh, Ubuntu vẫn chạy.
- `home` gọi hai máy qua LAN và bật máy lạnh Turbo ở nhiệt độ đã lưu cùng quạt mức 3 kèm đảo gió. Sau 15 phút chỉ quạt tự tắt. Laptop cần ở chế độ ngủ sâu.
- Không cần Home Assistant. Cần Internet trên iPhone và ESP32. Không phát lại tin quá 30 giây. Bỏ qua sự kiện cùng trạng thái lặp trong 60 giây. GPS và mạng có thể trễ hoặc mất sự kiện.

[Apple – vị trí](https://support.apple.com/guide/shortcuts/apd8ebfc4e8e/ios) · [Apple – gửi JSON](https://support.apple.com/guide/shortcuts/apd58d46713f/ios) · [Discord – webhook](https://docs.discord.com/developers/resources/webhook)

## Giờ ngủ

Dùng cùng webhook với trường `content` là `sleep`. Bật tính năng bằng
`JARVIS_PHONE_SLEEP_ENABLED=1` trong dịch vụ Jarvis. Mặc định tính năng này tắt.
Jarvis trên Ubuntu cần đang chạy và cho phép điều khiển nguồn qua Discord.

Khi nhận `sleep`, Jarvis xử lý như `tắt pc` ngay, không chờ xác nhận. Hãy
lưu công việc trước giờ ngủ. Sau khi Windows chấp nhận lệnh tắt qua SSH,
Ubuntu sẽ ngủ sâu. Nếu lệnh thất bại, Ubuntu vẫn chạy. Quạt và máy lạnh
giữ nguyên trạng thái. Jarvis bỏ qua tin `sleep` và `away` được gửi trước
lần Ubuntu thức dậy gần nhất để tránh ngủ lại do Discord chuyển tin chậm.
