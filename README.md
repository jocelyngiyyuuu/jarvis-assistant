# Jarvis

Jarvis là trợ lý AI chạy cục bộ trên Linux, nhận lệnh từ Terminal, giao diện GTK và Discord. Jarvis có thể quản lý file/cửa sổ, nhắc việc, điều khiển YouTube, tóm tắt Zalo/Gmail, báo Gmail mới qua Discord và dùng mô hình Ollama làm AI cục bộ.

> **Phạm vi hỗ trợ:** hướng dẫn này dành cho Ubuntu/Linux chạy X11 hoặc XWayland và `systemd --user`.

## 1. Kiến trúc vận hành

- `jarvis.py`: tiến trình nền sở hữu Discord, IPC, lịch nhắc và TTS worker.
- `jarvis_gui.py`: giao diện GTK kết nối đến tiến trình nền qua Unix socket.
- `jarvis_core/`: lưu trữ hội thoại, bộ nhớ, bảo mật, AI cục bộ và quản lý cửa sổ.
- `tts/VieNeu-TTS`: submodule TTS tiếng Việt, có môi trường Python riêng.
- Chrome YouTube/Zalo/Gmail: profile riêng tại `~/.config/jarvis-chrome`.
- Chrome DevTools: chỉ mở trên loopback `127.0.0.1:9223`.

Jarvis giữ khóa một tiến trình. Không chạy đồng thời `jarvis.py` trong Terminal và `jarvis.service`.

## 2. Yêu cầu hệ thống

### Bắt buộc

- Ubuntu/Linux có `systemd --user`.
- Python 3 có module `venv` và `pip`.
- Node.js cùng `npx` để chạy `chrome-devtools-mcp`.
- Google Chrome.
- Các công cụ desktop: `wmctrl`, `xprop`, `lsof`.
- Git có hỗ trợ submodule.

Ví dụ trên Ubuntu:

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip nodejs npm \
  wmctrl x11-utils lsof git
```

Cài Google Chrome bằng gói chính thức của Google, sau đó kiểm tra:

```bash
google-chrome --version
npx --version
wmctrl --version
xprop -version
lsof -v
```

### Tùy chọn

- GUI GTK 4:

  ```bash
  sudo apt install -y python3-gi gir1.2-gtk-4.0 zenity
  ```

- Ollama cho hội thoại/AI cục bộ. Mặc định Jarvis gọi:

  ```text
  http://127.0.0.1:11434
  ```

  với model:

  ```text
  qwen3-vl:4b-instruct
  ```

  Đây là giá trị mặc định trong mã nguồn. Nếu `.env` đặt `OLLAMA_MODEL` hoặc
  `OLLAMA_TEXT_MODEL`, Jarvis dùng model được cấu hình ở đó; log khởi động sẽ
  in tên model thực tế đã nạp.

- VieNeu-TTS cho giọng nói tiếng Việt. Đây là submodule có dependency và môi trường riêng; xem tài liệu trong `tts/VieNeu-TTS` trước khi cài vì yêu cầu CPU/GPU phụ thuộc máy.
- Vosk và model tiếng Việt cho cảm biến vỗ/búng tay rồi nhận lệnh giọng nói.

## 3. Tải và cài nhánh YouTube/Zalo

Trang dự án:

<https://github.com/jocelyngiyyuuu/jarvis-assistant>

### Cách dễ nhất: dùng Git

Cách này tải đúng nhánh có tính năng YouTube/Zalo và lấy luôn TTS submodule.

1. Mở Terminal.
2. Sao chép toàn bộ khối lệnh dưới đây, dán vào Terminal rồi nhấn Enter. Khối
   lệnh sẽ dừng ngay nếu thư mục đích đã tồn tại hoặc một bước cài đặt thất bại;
   nó không đóng cửa sổ Terminal hiện tại.

   ```bash
   (
     set -e
     TARGET="$HOME/Projects/jarvis"

     if [ -e "$TARGET" ]; then
       printf 'DỪNG: %s đã tồn tại. Không có file nào trong đó bị thay đổi.\n' "$TARGET"
       exit 1
     fi

     sudo apt update
     sudo apt install -y git python3 python3-venv python3-pip nodejs npm \
       wmctrl x11-utils lsof

     mkdir -p "$HOME/Projects"
     git clone --recurse-submodules \
       --branch agent/jarvis-v1.0.21-tts --single-branch \
       https://github.com/jocelyngiyyuuu/jarvis-assistant.git \
       "$TARGET"

     cd "$TARGET"
     bash scripts/repair-jarvis-env.sh
   )
   ```

3. Khi Terminal trở lại dấu nhắc mà không báo lỗi, chạy:

   ```bash
   cd "$HOME/Projects/jarvis"
   .venv/bin/python -c 'import discord, dotenv, mcp; print("Cài đặt Python: OK")'
   .venv/bin/python -m unittest discover -s tests -q
   ```

Kết quả đúng có dòng `Cài đặt Python: OK`, một dòng `Ran ... tests in ...` và
kết thúc bằng `OK`:

```text
Cài đặt Python: OK
Ran ... tests in ...
OK
```

Sau đó chuyển đến mục [Cấu hình `.env`](#5-cấu-hình-env).

Nếu khối lệnh báo `DỪNG`, không xóa thư mục cũ. Kiểm tra nó bằng:

```bash
cd "$HOME/Projects/jarvis"
git status --short
```

Nếu đây là một bản Jarvis cũ, hãy backup rồi làm theo mục
[Backup, cập nhật và rollback](#14-backup-cập-nhật-và-rollback). Nếu không biết
thư mục đó là gì, dừng tại đây thay vì xóa hoặc ghi đè.

### Nếu đã clone nhưng thiếu TTS

Chạy trong thư mục Jarvis:

```bash
cd "$HOME/Projects/jarvis"
git submodule update --init --recursive
```

### Tải ZIP để xem mã nguồn

Bản ZIP chỉ phù hợp để đọc hoặc tham khảo mã nguồn. Không dùng bản ZIP cho các
bước cài đặt và vận hành phía dưới vì:

- ZIP không tải VieNeu-TTS submodule;
- ZIP không có lịch sử Git để cập nhật an toàn;
- các lệnh còn lại trong README dùng đường dẫn `~/Projects/jarvis` được tạo bởi
  cách Git ở trên.

Cách tải:

1. Mở trang <https://github.com/jocelyngiyyuuu/jarvis-assistant>.
2. Bấm danh sách nhánh đang hiện tên `main`.
3. Chọn nhánh `agent/jarvis-v1.0.21-tts`.
4. Bấm **Code**, sau đó bấm **Download ZIP**.
5. Giải nén vào một thư mục mới để xem mã nguồn.
6. Không kéo hoặc chép nội dung ZIP vào một bản Jarvis đã cài.

Muốn cài, chạy service, dùng YouTube/Zalo hoặc cập nhật về sau, hãy quay lại
[Cách dễ nhất: dùng Git](#cách-dễ-nhất-dùng-git).

Không chạy `git reset --hard` hoặc `git clean` khi chưa kiểm tra thay đổi cục bộ.

## 4. Tạo môi trường Python

Cách nhanh nhất:

```bash
cd ~/Projects/jarvis
bash scripts/repair-jarvis-env.sh
```

Hoặc cài thủ công:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
```

Kiểm tra import:

```bash
.venv/bin/python -c 'import discord, dotenv, mcp; print("Dependencies OK")'
```

## 5. Cấu hình `.env`

Tạo file `.env` trong thư mục dự án:

```dotenv
# Bắt buộc nếu dùng Discord
DISCORD_TOKEN=thay_bang_bot_token
DISCORD_USER_ID=thay_bang_user_id_duoc_phep

# Khuyến nghị: giới hạn Jarvis vào đúng một channel
DISCORD_CHANNEL_ID=thay_bang_channel_id
DISCORD_VOICE_CHANNEL_ID=thay_bang_voice_channel_id
DISCORD_VOICE_ENABLED=0

# Tùy chọn: AI cục bộ
OLLAMA_URL=http://127.0.0.1:11434
OLLAMA_MODEL=qwen3-vl:4b-instruct
OLLAMA_TEXT_MODEL=qwen3-vl:4b-instruct
OLLAMA_VISION_MODEL=qwen3-vl:4b-instruct
OLLAMA_KEEP_ALIVE=2m
OLLAMA_VISION_KEEP_ALIVE=2m

# Tùy chọn: cảm biến âm thanh (mặc định bật khi đã có model)
VOICE_TRIGGER_ENABLED=1
# VOICE_TRIGGER_SOURCE=alsa_input.pci-0000_06_00.6.analog-stereo
# VOICE_TRIGGER_SERIAL_PORT=/dev/ttyACM0
VOICE_COMMAND_CAPTURE_ENABLED=0
CLAP_PC_CONTROL_ENABLED=1
```

Khi `DISCORD_VOICE_ENABLED=1` và `DISCORD_VOICE_CHANNEL_ID` được cấu hình, Jarvis tự vào kênh thoại và chỉ
nhận giọng nói của tài khoản `DISCORD_USER_ID`. Bắt đầu mỗi lệnh bằng từ đánh
thức `Jarvis`, ví dụ: `Jarvis tình trạng hệ thống`, `Jarvis mở YouTube cá nhân`
hoặc `Jarvis tóm tắt Gmail`.

Trong channel chat được cấu hình bởi `DISCORD_CHANNEL_ID`, chủ tài khoản cũng
có thể bấm nút micro và gửi Discord Voice Message dài tối đa 15 giây. Voice
Message là một yêu cầu chủ động nên không cần nói từ đánh thức; chỉ cần nói
thẳng `tình trạng hệ thống`, `mở YouTube cá nhân` hoặc lệnh khác. Kết quả và file
đính kèm được trả về chính channel chat đó. Lệnh nguy hiểm không chạy ngay;
Jarvis gửi nút xác nhận chỉ chủ tài khoản dùng được và tự hết hạn sau 60 giây.
Lệnh đọc bí mật hoặc xóa vĩnh viễn vẫn luôn bị từ chối.

Siết quyền file:

```bash
chmod 600 .env
```

Lưu ý bảo mật:

- Không commit `.env`.
- Không gửi token vào Discord, issue hoặc log.
- Nếu token từng bị lộ, reset token trong Discord Developer Portal.
- Bật **Message Content Intent** cho bot Discord.
- `DISCORD_USER_ID` là allowlist người điều khiển.
- Cần cấu hình `DISCORD_USER_ID` và `DISCORD_CHANNEL_ID`. Khi cài mới hoặc khi cấu hình quyền bị hỏng, Jarvis khóa điều khiển từ xa và lệnh nguy hiểm. Bật lại từng quyền trong giao diện Ubuntu.

## 6. Chạy thử trong Terminal

Dừng service trước để tránh khóa một tiến trình:

```bash
systemctl --user stop jarvis.service 2>/dev/null || true
cd ~/Projects/jarvis
.venv/bin/python jarvis.py
```

Gõ `help` để xem lệnh. Nhấn `Ctrl+C` để dừng.

Nếu TTS chưa được cài, Jarvis có thể báo không tìm thấy Python TTS nhưng các tính năng không phụ thuộc giọng nói vẫn có thể chạy.

### Cài cảm biến vỗ/búng tay và nhận lệnh giọng nói

Chạy một lần:

```bash
cd ~/Projects/jarvis
bash scripts/install-voice-trigger.sh
systemctl --user restart jarvis.service
```

Khi log báo `Cảm biến âm thanh đã bật`, hãy:

1. Vỗ tay hai lần, cách nhau khoảng 0,12–0,85 giây; hoặc búng tay một lần.
2. Chờ Jarvis nói `Jarvis đang nghe` xong.
3. Nói một lệnh tiếng Việt trong tối đa 9 giây, ví dụ `mở YouTube`.

Nếu đổi ý trong lúc Jarvis đang chờ lệnh, vỗ tay hai lần nữa. Jarvis sẽ nói
`Jarvis đã tắt chế độ nghe` và không thực hiện nội dung vừa thu.

Trong ứng dụng Jarvis, công tắc `🎙 Giọng nói` ở cuối thanh bên cho phép tạm
tắt hoặc bật lại cảm biến. Cũng có thể dùng lệnh `tắt giọng nói tạm thời` và
`bật giọng nói`; việc tạm tắt không làm gián đoạn Discord, Gmail hoặc TTS.

Khi Jarvis thực hiện lệnh `tắt màn hình`, cảm biến được mở tạm thời dù giọng
nói đang tạm tắt. Vỗ tay hai lần hoặc búng tay một lần sẽ bật màn hình; Jarvis
không chuyển cử chỉ đó thành phiên nhận lệnh. Nếu giọng nói vẫn tạm tắt, luồng
microphone được đóng lại ngay sau khi màn hình sáng.

Công tắc `👏 Vỗ tay bật màn hình` trong ứng dụng điều khiển riêng hành vi này.
Cũng có thể dùng `tắt vỗ tay`, `bật vỗ tay` và `trạng thái vỗ tay bật màn hình`.
Lựa chọn được lưu qua lần khởi động lại. Khi tắt, lệnh `tắt màn hình` không mở
microphone để chờ cử chỉ âm thanh; công tắc giọng nói vẫn hoạt động độc lập.

### Bật một PC khác bằng Wake-on-LAN

Đặt PC đích nối dây Ethernet cùng mạng với thiết bị chạy Jarvis, bật Wake-on-LAN
trong BIOS/hệ điều hành, rồi thêm cấu hình cục bộ vào `.env`:

```dotenv
WOL_PC_MAC=00:11:22:33:44:55
WOL_BROADCAST=192.168.1.255
WOL_PORT=9
PC_SSH_USER=WindowsUser
PC_SSH_HOST=192.168.1.100
```

Sau khi khởi động lại dịch vụ, dùng `bật PC`, `đánh thức PC` hoặc `wake PC`.
Jarvis gửi ba magic packet và phản hồi `Đã bật PC`; PC đích vẫn cần cắm điện,
nối LAN và giữ nguồn chờ cho card mạng. Dùng `tắt PC` để chạy lệnh Windows
`shutdown /s /t 0` qua SSH. PC phải bật OpenSSH Server, SSH key phải hoạt động
không cần mật khẩu và host key phải có sẵn trong `known_hosts`. Tin nhắn
`tắt PC` hoặc `tat pc` từ `DISCORD_USER_ID` trong `DISCORD_CHANNEL_ID` chạy ngay
khi điều khiển Discord và lệnh nguy hiểm được bật. Khi Windows nhận lệnh qua
SSH, Ubuntu ngủ sâu. Dùng `tắt PC, Ubuntu` để tắt hẳn cả hai máy với cùng
điều kiện tài khoản và kênh. Khi SSH thất bại, Ubuntu vẫn chạy. Tắt Windows
bằng Win + X → U → U cũng cho Ubuntu ngủ sau khi dịch vụ theo dõi nhận
sự kiện tắt Windows, Deskflow ngắt kết nối và SSH đóng. Nhắn `bật` để ESP32
đánh thức PC và laptop đang ngủ qua LAN. Laptop đã tắt hẳn cần nút nguồn.

Sau khi Ubuntu thức dậy từ chế độ ngủ, kể cả khi nhấn nút nguồn, Jarvis
gửi Wake-on-LAN đến PC Windows và báo “🟢 Ubuntu đã bật máy.” trong kênh
Discord của Jarvis. Thông báo xác nhận Ubuntu đã thức dậy. Khởi động lại
bot hoặc kết nối lại Discord không kích hoạt thao tác này.

Lệnh thoại và hẹn giờ tắt PC
qua Discord vẫn cần xác nhận.

Có thể hẹn giờ tắt Windows PC bằng `tắt PC sau 30p`, `tắt PC sau 2h15` hoặc
`tắt PC lúc 23:30`. Dùng `lịch tắt PC` để xem thời điểm đã đặt và
`hủy lịch tắt PC` để hủy. Jarvis lưu lịch này để khôi phục sau khi dịch vụ
khởi động lại, miễn là thời điểm hẹn chưa qua.

Jarvis cũng điều khiển âm lượng output mặc định của Windows qua Core Audio và
SSH, không cần cài NirCmd. Lệnh phải có từ `PC` để không nhầm với âm lượng của
Ubuntu: `âm lượng PC hiện tại`, `tăng âm lượng PC`, `giảm âm lượng PC 10`,
`âm lượng PC 50`, `tắt tiếng PC` hoặc `bật tiếng PC`. Các lệnh không có từ
`PC` vẫn chỉ điều khiển Ubuntu như trước.

Toàn bộ âm thanh được nhận dạng cục bộ bằng Vosk. Jarvis không lưu file thu âm.
Để chọn microphone khác, đặt `VOICE_TRIGGER_SOURCE` trong `.env` bằng tên lấy từ
`pactl list short sources`. Đặt `VOICE_TRIGGER_ENABLED=0` để tắt cảm biến.

## 7. Cài dịch vụ `systemd --user`

Tạo unit:

```bash
mkdir -p ~/.config/systemd/user
cat > ~/.config/systemd/user/jarvis.service <<'EOF'
[Unit]
Description=Jarvis AI Assistant
After=network-online.target

[Service]
Type=simple
ExecStartPre=/bin/sh -c 'until test -x %h/Projects/jarvis/.venv/bin/python; do sleep 2; done'
TimeoutStartSec=2min
WorkingDirectory=-%h/Projects/jarvis
ExecStart=%h/Projects/jarvis/.venv/bin/python %h/Projects/jarvis/jarvis.py
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
EOF
```

`WorkingDirectory=-...` cho phép `ExecStartPre` chạy ngay cả khi ổ chứa repository
chưa được mount. Bước này chờ Python xuất hiện trước khi Jarvis khởi động.

Lịch `tắt PC sau ...` được lưu trong `.jarvis_data/pc_shutdown_schedule.sqlite3`.
Jarvis khôi phục lịch còn ở tương lai sau khi restart. Lịch đã quá hạn trong lúc
Jarvis không chạy được đánh dấu là bỏ lỡ để tránh tắt PC bất ngờ khi đăng nhập.

Nếu repository nằm ở đường dẫn khác, sửa `WorkingDirectory` và `ExecStart` trước khi khởi động.

Nạp và bật service:

```bash
systemctl --user daemon-reload
systemctl --user enable --now jarvis.service
systemctl --user is-active jarvis.service
```

Theo dõi log:

```bash
journalctl --user -u jarvis.service -f
```

Restart sau khi cập nhật mã:

```bash
systemctl --user restart jarvis.service
systemctl --user is-active jarvis.service
journalctl --user -u jarvis.service -n 120 --no-pager
```

## 8. Cài và mở GUI

Cài launcher desktop:

```bash
cd ~/Projects/jarvis
bash scripts/install-jarvis-desktop.sh
```

Sau đó mở **Jarvis** từ menu ứng dụng. Launcher sẽ dùng `jarvis.service` làm tiến trình nền và kết nối GUI qua Unix socket.

Nếu `.venv` bị thiếu hoặc hỏng:

```bash
bash scripts/repair-jarvis-env.sh
```

## 9. Chrome riêng cho YouTube, Zalo và Gmail

Kiểm tra Gmail nền dùng Chrome riêng ở chế độ **ẩn** (`--headless=new`), không
bật cửa sổ lên. Khi bạn yêu cầu mở một trang, Jarvis dừng đúng tiến trình Chrome
ẩn đã xác minh rồi mở Chrome hiển thị bằng cùng profile để dùng lại đăng nhập.
Hai chế độ không chạy đồng thời trên cùng profile. Khi bạn đóng cửa sổ, lần
kiểm tra nền tiếp theo có thể chạy Chrome ẩn, không tự bật lại cửa sổ. Nếu Chrome
hiển thị đang mở, kiểm tra nền dùng tab Gmail có sẵn và không tự đưa nó lên trước.


Jarvis tự tạo profile:

```text
~/.config/jarvis-chrome
```

với quyền `0700`, và khởi động Chrome bằng:

```text
--remote-debugging-address=127.0.0.1
--remote-debugging-port=9223
```

MCP kết nối trực tiếp đến:

```text
http://127.0.0.1:9223
```

Thiết kế này tránh phải bấm **Allow** mỗi lần MCP kết nối và không mở DevTools ra LAN.

DevTools loopback không có cơ chế xác thực riêng: một tiến trình khác chạy dưới
cùng tài khoản Linux vẫn có thể thử truy cập endpoint khi Chrome Jarvis đang mở.
Không chạy phần mềm không tin cậy dưới cùng tài khoản và luôn khóa phiên desktop
khi rời máy. Quyền `0700` bảo vệ thư mục profile khỏi tài khoản khác, nhưng không
thay thế việc kiểm soát các tiến trình của chính tài khoản hiện tại.

### Đăng nhập lần đầu

1. Gửi `mở zalo`, `mở youtube` hoặc `mở gmail`.
2. Đăng nhập trong đúng cửa sổ Chrome Jarvis vừa mở.
3. Không xóa `~/.config/jarvis-chrome` nếu muốn giữ phiên đăng nhập.

Không tự động click hộp quyền, nhập mật khẩu hoặc vượt qua cơ chế bảo mật của Chrome bằng automation.

### Kiểm tra bảo mật profile

Trước tiên gửi `mở youtube`, `mở zalo` hoặc `mở gmail` để Chrome Jarvis khởi động, sau đó chạy:

```bash
stat -c '%a %n' ~/.config/jarvis-chrome
lsof -nP -iTCP:9223 -sTCP:LISTEN
curl -fsS http://127.0.0.1:9223/json/version
```

Kỳ vọng:

- quyền profile là `700`;
- listener chỉ ở `127.0.0.1:9223`;
- metadata trả về Chrome/Chromium và WebSocket cùng port `9223`.

## 10. Lệnh sử dụng thường gặp

### YouTube

```text
youtube
mở youtube
tìm youtube <từ khóa>
tìm video <từ khóa>
mở video 3
tạm dừng youtube
phát tiếp youtube
youtube đang phát gì?
đóng youtube
```

Các lệnh YouTube không ghi profile sẽ dùng Chrome Jarvis ngay, không hỏi profile Học/Cá nhân.

`youtube đang phát gì?` chỉ đọc metadata và trạng thái video; lệnh này không click, đổi focus, điều hướng, gọi `play()` hoặc `pause()`.

Với Windows PC: `tạm dừng video youtube pc` (hoặc `tắt video ytb pc`)
và `phát tiếp youtube pc` chạy qua SSH đã cấu hình bằng `PC_SSH_USER` và
`PC_SSH_HOST`. Tính năng cần Chrome đang chạy với cổng debug 9222 và
`--user-data-dir` riêng, thuộc đúng tài khoản Windows đó. Jarvis chỉ thao tác khi
xác định được duy nhất một tab YouTube có video, rồi kiểm tra trạng thái phát/dừng.
Nếu không truy cập hoặc xác minh được, Jarvis báo lỗi; không tự khởi động lại
Chrome hay gửi phím media toàn hệ thống. Cần khởi động lại Jarvis để nạp mã mới.

### Zalo

```text
mở zalo
tóm tắt zalo công việc
tóm tắt zalo ngày 13/08/2026
hỏi zalo nhóm <tên nhóm> hôm nay về <câu hỏi>
đóng zalo
```

`tắt zalo`, `đóng zalo` và `thoát zalo` chỉ đóng các tab có URL chính xác của
Zalo trong Chrome Jarvis; tab YouTube và website khác không bị đóng. Nếu Zalo là
toàn bộ tab còn lại, Jarvis chuyển tab Zalo cuối cùng về New Tab để giữ Chrome
và phiên đăng nhập.

### Gmail

```text
mở gmail
tóm tắt gmail
tóm tắt gmail chưa đọc
gmail mới
tóm tắt thư rác
tắt gmail
```

Lần đầu, hãy đăng nhập Google trực tiếp trong cửa sổ Chrome Jarvis. Jarvis không
nhập hoặc lưu mật khẩu. Sau khi tab Gmail đã mở và đăng nhập, Jarvis kiểm tra thư
chưa đọc khoảng mỗi 2 phút. Lần quét đầu chỉ tạo mốc và không báo hàng loạt thư
cũ; những thư chưa đọc xuất hiện sau đó sẽ được tóm tắt bằng Ollama local, kèm
việc cần làm và gửi đến `DISCORD_CHANNEL_ID` (hoặc kênh Discord hợp lệ gần nhất).
Sau khi bản tóm tắt đã được trả hoặc gửi thành công, Jarvis đánh dấu đúng các thư
vừa xử lý là đã đọc để không tóm tắt lại. Lệnh `tóm tắt gmail` mặc định chỉ lấy
thư chưa đọc; dùng `tóm tắt gmail gần đây` nếu muốn xem cả thư đã đọc.

Jarvis chỉ đọc các dòng đang hiện gồm người gửi, tiêu đề, đoạn xem trước và thời
gian; không mở nội dung đầy đủ, xóa hoặc di chuyển thư. Với Spam, Jarvis lọc các
thư có ý nghĩa như bảo mật, giao dịch, học tập hoặc công việc rồi quay lại Inbox.
File trạng thái
`.jarvis_data/gmail_state.json` chỉ lưu tối đa 500 mã thư đã thấy, không lưu tiêu
đề hoặc nội dung. Bản tóm tắt Gmail không được ghi vào stdout hay lịch sử hội
thoại local.

### Giao việc cho Codex qua Jarvis

Gửi `mở terminal bật codex để kiểm tra và sửa lỗi Jarvis rồi chạy test` hoặc
`mở codex để <yêu cầu>`. Jarvis mở Terminal trên Ubuntu và chuyển nguyên nội
dung yêu cầu vào Codex CLI đã đăng nhập. Có hỗ trợ cách gõ `mwor terminal bật
codex đề ...`. Các lệnh Codex qua Discord chạy ngay, không hỏi xác nhận.

Mặc định Codex làm việc trong thư mục dự án Jarvis; có thể đặt
`JARVIS_CODEX_WORKDIR` trong `.env` rồi khởi động lại Jarvis để đổi thư mục.
Codex chạy với `workspace-write` và `--ask-for-approval never`. `mở codex` mở
phiên không kèm yêu cầu và chụp ảnh màn hình gửi về Discord ngay.
Jarvis giữ một phiên Codex riêng trong tmux; mở lại sẽ dùng phiên này.

- `codex: <nội dung>`: nhập nguyên văn và nhấn Enter trong Codex đang chạy.
- `codex: /model`, `codex: /help`, `codex: /status`: dùng lệnh `/` của Codex đã cài.
- `xem codex`: đọc nội dung Terminal và gửi kèm ảnh màn hình hiện tại.
- `codex nhấn lên`, `codex nhấn xuống`, `codex nhấn enter`, `codex nhấn esc`:
  điều khiển menu/xác nhận giống bàn phím. `dừng codex` gửi Escape để ngắt lượt.
- `tắt codex`: đóng phiên Codex do Jarvis quản lý; không thao tác phiên khác.

Lệnh mở/nhập/phím/đóng Codex qua Discord chạy ngay, không dùng nút xác nhận.
Trong Codex, thao tác vượt quyền sandbox sẽ báo lỗi thay vì hỏi cấp quyền.
Nếu Codex đã thoát,
Jarvis yêu cầu mở lại thay vì gửi nội dung vào shell. Ảnh `codex-screen-*.png`
được dọn mỗi 30 phút khi Jarvis chạy, xóa ảnh đã quá 30 phút (thường giữ 30–60
phút); không xóa ảnh khác. Lúc mở/chụp Codex cũng dọn ảnh quá hạn. Ảnh đã gửi
lên Discord vẫn theo lịch sử của Discord. Kết quả sửa file cần xem trong Codex;
thông báo nhập thành công của Jarvis chỉ xác nhận đã gửi thao tác.

### Cặp lệnh mở và đóng

Khi Jarvis có lệnh mở một cửa sổ hoặc website, hãy dùng `tắt`, `đóng` hoặc
`thoát` với cùng tên. Ví dụ:

```text
mở terminal                 → tắt terminal
mở downloads                → tắt downloads
mở vscode                   → tắt vscode
mở system monitor           → tắt system monitor
mở đường dẫn /home/...      → tắt đường dẫn /home/...
mở chatgpt học              → tắt chatgpt học
mở gmail                    → đóng gmail
mở drive học                → thoát drive học
mở calendar học             → tắt calendar học
mở github                   → tắt github
mở github cá nhân           → đóng github cá nhân
mở youtube                  → tắt youtube
mở zalo                     → tắt zalo
```

GitHub không ghi profile sẽ mặc định dùng Profile 1 (học) cho cả mở và đóng;
bạn vẫn có thể nói rõ `github cá nhân` để dùng profile cá nhân. Jarvis mở GitHub
trong một app window riêng để `tắt github` chỉ đóng đúng window Jarvis vừa mở,
không đóng cửa sổ GitHub có sẵn của bạn. Các website
Chrome khác phải nói đúng profile `học` hoặc `cá nhân`; Jarvis không đoán profile
khi đóng. Jarvis chỉ đóng cửa sổ/tab đã xác định được duy nhất. Terminal và thư
mục cũng chỉ đóng cửa sổ mà Jarvis vừa mở và theo dõi, không dùng `pkill` để
đóng tất cả cửa sổ cùng loại. Với file manager native Wayland không cung cấp
window identity cho `wmctrl`, Jarvis sẽ báo không theo dõi được và từ chối lệnh
đóng thay vì đoán hoặc đóng nhầm cửa sổ.

`tắt tất cả` đóng mọi cửa sổ ứng dụng GUI và các tab trong đó, kể cả cửa sổ
người dùng tự mở; Jarvis và Terminal được giữ lại. Jarvis kiểm tra lại cửa sổ,
tiến trình và profile Chrome trước khi đóng. Cửa sổ không xác minh được sẽ được
báo là chưa đóng. Để theo dõi cả ứng dụng Wayland, cài cầu nối GNOME bằng
`python3 scripts/install-window-bridge.py`. Lệnh `liệt kê cửa sổ` hiển thị
cửa sổ đang mở; `tắt cửa sổ <số>` đóng đúng cửa sổ đã liệt kê.

Để Jarvis theo dõi từng tab Chrome do bạn hoặc Jarvis mở, chạy
`python3 scripts/install-tab-bridge.py`, sau đó vào `chrome://extensions`, bật
Developer mode và chọn Load unpacked từ thư mục `packaging/chrome-tab-bridge`.
Lặp lại trong mỗi Chrome profile muốn theo dõi. Dùng `liệt kê tab`, rồi
`tắt tab <số>` hoặc `tắt tab <tên>`. Nếu nhiều tab trùng tên, Jarvis yêu cầu
chọn số. Mỗi lệnh đóng kiểm tra lại ID, cửa sổ, URL và tên tab ngay trước khi
thực hiện.

Nếu chưa bật Tab Bridge trong một profile, `liệt kê tab` chỉ thấy tab Chrome
Jarvis và các profile đã kết nối; Jarvis sẽ ghi rõ phạm vi này thay vì coi đó
là toàn bộ tab Chrome đang mở.

Tóm tắt Zalo chỉ đọc các hội thoại trong phạm vi được yêu cầu. Jarvis trả nội
dung cho kênh yêu cầu nhưng stdout/systemd journal chỉ ghi trạng thái hoàn thành,
không ghi nội dung chat hay bản tóm tắt. Dù vậy, không chia sẻ journal hoặc dữ
liệu runtime nếu chưa kiểm tra nội dung và quyền truy cập.

### Tin nhắn Zalo hẹn giờ

Ví dụ:

```text
sau 10 phút gửi tin nhắn cho Minh với nội dung kiểm tra đơn
nhắn zalo cho Minh lúc 19:30 ngày 14/08/2026: kiểm tra đơn
```

Jarvis lưu lịch nhưng vẫn yêu cầu xác nhận trong Discord trước khi gửi thật. Không dùng người nhận thật khi kiểm thử nếu chưa có sự đồng ý rõ ràng.

## 11. Ollama

Cài và chạy Ollama theo tài liệu chính thức, sau đó tải model mặc định:

```bash
ollama pull qwen3-vl:4b-instruct
ollama pull embeddinggemma
ollama serve
```

Kiểm tra:

```bash
curl -fsS http://127.0.0.1:11434/api/tags
```

Có thể đổi endpoint/model trong `.env` bằng `OLLAMA_URL`, `OLLAMA_MODEL`,
`OLLAMA_TEXT_MODEL`, `OLLAMA_VISION_MODEL` và `OLLAMA_EMBED_MODEL`.
`OLLAMA_TEXT_MODEL` quyết định model hội thoại thực tế nếu được đặt.

Khi một yêu cầu chưa khớp lệnh cố định, AI có thể dùng công cụ chỉ đọc để xem
trạng thái máy, tìm tên file, đọc tài liệu `.md`/`.txt`/`.rst` được phép, tìm
bộ nhớ và xem lời nhắc đang chờ. Lịch sử hội thoại đưa vào AI được giới hạn theo
Terminal, ứng dụng GTK hoặc Discord. Tìm bộ nhớ dùng embedding cục bộ; nếu
Ollama embedding không sẵn sàng, Jarvis tìm theo từ khóa. File bí mật và đường
dẫn ngoài home/dự án không được công cụ đọc tài liệu mở.

Đo việc model chọn công cụ với 30 tình huống không gây tác động lên máy
(`--quick` chạy 5 câu đại diện):

```bash
.venv/bin/python scripts/eval_local_ai.py qwen3-vl:4b-instruct
```

Mỗi tình huống ghi thời gian thực tế, số token đầu vào/đầu ra, thời gian nạp
model, thời gian xử lý prompt và tốc độ sinh token nếu Ollama trả các số đo đó.
Dùng `--output <đường-dẫn.json>` để lưu kết quả chi tiết và so sánh các lần đo.

Trên máy phát triển ngày 09/10/2026, bài đo chọn công cụ ở lượt đầu đạt
`30/30` với `qwen3-vl:4b-instruct`, `28/30` với `qwen3-vl:4b` và `20/30` với
`qwen2.5:3b`. Bản Instruct vẫn là Qwen3-VL 4.4B, nhưng không sinh phần thinking
ẩn nên phản hồi nhanh hơn trên máy này. Đây là số liệu của bộ câu
hỏi nhỏ, không đo độ đúng của toàn bộ câu trả lời. Với câu hỏi rõ ràng về trạng thái máy hoặc lời nhắc, Jarvis lấy dữ liệu bằng
công cụ trước rồi chỉ gọi model để viết câu trả lời. Các yêu cầu dữ liệu khác
vẫn yêu cầu model gọi công cụ; nếu model bỏ qua, Jarvis nhắc lại một lần và
không dùng câu trả lời thiếu dữ kiện.

### Tổng kết Gmail lúc 22:00 hằng ngày

Jarvis tự gửi bản tổng kết Gmail vào kênh Discord đang cấu hình, lúc 22:00 theo
`Asia/Ho_Chi_Minh`. Khoảng tổng kết là **22:00 hôm trước → 22:00 hôm nay** để
không bỏ sót hai giờ cuối ngày. Lấy cả thư đã đọc/chưa đọc và thư đã lưu trữ;
không gồm Spam, Thùng rác và thư do bạn gửi.

Bản tổng kết dùng người gửi, tiêu đề, đoạn xem trước và nêu việc cần làm nếu
email nói rõ. Tối đa 500 luồng thư mỗi kỳ; nếu vượt giới hạn sẽ báo rõ bản chưa
đầy đủ. Không mở từng email, không đánh dấu đã đọc và **không phát TTS**.
Lịch này không thêm nội dung email vào lịch sử trò chuyện của ứng dụng.

Gmail được đọc trong một tab nền tạm thời trên Chrome riêng đã xác minh; tab đó
được đóng sau khi đọc. Không đổi tab Gmail người dùng đang xem, không đưa cửa
sổ lên trước. Chrome chạy ẩn nếu không có cửa sổ đang mở.

```text
lịch tổng kết gmail
bật tổng kết gmail hằng ngày
tắt tổng kết gmail hằng ngày
```

Lịch và tiến độ gửi được lưu riêng trong `.jarvis_data/gmail_digest.sqlite3` với
quyền truy cập của tài khoản máy. Bản đã gửi xong không tự gửi lại khi Jarvis
khởi động lại; nếu gửi nhiều phần, lần thử sau tiếp tục phần chưa gửi. Một sự cố
đúng giữa lúc Discord nhận tin và lưu tiến độ vẫn có thể gây lặp phần cuối.

Máy cần bật, Jarvis đang chạy, Gmail đăng nhập và Discord kết nối để gửi đúng
lịch. Nếu bị gián đoạn, Jarvis thử lại kỳ 22:00 gần nhất khi hoạt động trở lại.
Bật lịch mới sau 22:00 sẽ bắt đầu từ 22:00 ngày hôm sau.

### Trò chuyện và yêu cầu tự nhiên

Câu đời thường, lời cảm ơn, lời sửa ý và câu hỏi giả định đi thẳng tới phần trò
chuyện, không qua bước đoán lệnh. Jarvis dùng tối đa 20 tin gần nhất của đúng
kênh, trong ngân sách 12.000 ký tự; tin dài giữ phần đầu và cuối khi rút gọn.
Câu hỏi tiếp nối về dữ liệu máy vẫn phải có kết quả công cụ thật. Hội thoại
thông thường không tự tạo ghi nhớ lâu dài.

Bạn có thể nói tự nhiên, chẳng hạn:

```text
Hôm nay mình hơi mệt, chẳng muốn học gì cả.
Không, ý mình là Python, không phải Java.
Nói dễ hiểu hơn, lấy ví dụ gần gũi nhé.
Jarvis ơi, bạn mở YouTube giúp mình với nhé.
Bạn tìm tài liệu NWC trong Downloads giúp mình nhé.
Nhạc hơi to, giảm âm lượng xuống một chút giúp mình.
Cho mình nghe bài thứ hai nhé.
Bạn bật quạt giúp mình nhé.
```

Các câu chức năng rõ ràng dùng bộ xử lý hiện có. Yêu cầu chưa khớp có thể được
model chuyển thành kế hoạch có kiểu cho tìm YouTube/file, chọn kết quả hoặc âm
lượng; chỉ các thao tác được cho phép mới được thực thi. Ngữ cảnh kết quả được
lấy theo kênh, có thời hạn và kiểm tra lại trước khi mở. Câu phủ định, giả định
và câu hỏi cách làm không cấp quyền thực hiện thao tác. Những yêu cầu gửi tin,
điện nguồn và xóa vẫn dùng luồng riêng đang có.

Trên Discord, trò chuyện hiển thị trạng thái đang gõ và một câu trả lời cuối.
Tìm file không còn yêu cầu chọn Chrome profile. Nói “tạm biệt” chỉ nhận lời chào,
không thoát dịch vụ.

Chạy bài đánh giá với model đang cấu hình, chỉ sinh câu trả lời/kế hoạch và không
thực thi kế hoạch:

```bash
.venv/bin/python scripts/eval_dialogue.py --output /tmp/jarvis-dialogue.json
```

Bài đánh giá chứa 4 tình huống trò chuyện cần đọc đánh giá bằng tay và 6 tình
huống kế hoạch có kết quả mong đợi. Đây là bộ mẫu nhỏ; chất lượng câu trả lời
vẫn phụ thuộc model, không phải một chứng nhận độ chính xác hội thoại.

### Lệnh tiếp nối và quy trình nhiều bước

Jarvis giữ danh sách file/YouTube riêng theo từng kênh trong 5 phút. Sau khi
mở hoặc tìm YouTube, có thể nói `tìm bài về mạng`, `mở cái thứ hai`, rồi
`tiếp đi` hoặc `đổi sang cái khác`. Nếu danh sách bị thay đổi bởi kênh khác,
Jarvis yêu cầu tìm lại trước khi mở video. `mở cái đó` chỉ tự mở khi danh sách
có đúng một kết quả.

Các quy trình hỗ trợ tối đa 4 bước tìm/mở file hoặc YouTube, ví dụ:

```text
mở youtube rồi tìm bài về mạng rồi mở cái thứ hai
tìm tài liệu NWC trong Downloads rồi mở bản mới nhất
```

Tìm file theo phạm vi hỗ trợ `Downloads`, `Documents`, `Desktop`. Jarvis quét
phạm vi đọc được, giữ tối đa 20 kết quả mới nhất theo thời gian sửa file. Lệnh
`mở bản mới nhất` kiểm tra lại file còn tồn tại và dùng bộ mở file có xác minh
cửa sổ. Một bước thất bại sẽ dừng các bước sau; quy trình không hoàn tác những
bước trước đã thành công. Những thao tác khác dùng lệnh riêng.

Giao diện GTK hiển thị bước đang xử lý và số giây chờ. Nút **Dừng AI** xuất hiện
khả dụng trong giai đoạn AI chỉ đọc; nó ngăn thực hiện bước tiếp theo và trả lại
giao diện. Yêu cầu Ollama đang chạy có thể còn xử lý đến khi trả lời hoặc hết
thời gian kết nối. Nút này không hủy một thao tác desktop đã bắt đầu.

Mở video chỉ báo thành công sau khi kiểm tra URL, mã video trong trình phát và
trạng thái tải trên đúng tab Jarvis quản lý. Nếu chưa kiểm tra được, Jarvis báo
đang chờ xác minh; mở video không đồng nghĩa âm thanh đang phát.

Phần thực thi được tách thành `command_execution.py`, `ai_execution.py`,
`action_verification.py`, `ipc_commands.py` và `ipc_client.py` trong `jarvis_core`.
Client IPC cũ vẫn nhận một phản hồi cuối; client mới có thể yêu cầu các bản tin
trạng thái bằng `progress: true` và đặt `request_id` để dừng giai đoạn AI.

## 12. Kiểm thử trước khi vận hành hoặc cập nhật

Dùng đúng Python trong `.venv`:

```bash
cd ~/Projects/jarvis
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m compileall -q jarvis.py jarvis_gui.py jarvis_core tests
bash -n scripts/*.sh
git diff --check
git diff --cached --check
```

Sau đó restart và kiểm tra service:

```bash
systemctl --user restart jarvis.service
systemctl --user is-active jarvis.service
journalctl --user -u jarvis.service -n 120 --no-pager
```

## 13. Xử lý lỗi thường gặp

### `Một phiên Jarvis khác đang chạy`

Jarvis đã được service hoặc một Terminal khác giữ lock:

```bash
systemctl --user status jarvis.service --no-pager
```

Chọn một trong hai cách chạy, không chạy cả hai.

### Discord không kết nối

```bash
journalctl --user -u jarvis.service -n 120 --no-pager
```

Kiểm tra:

- `DISCORD_TOKEN` tồn tại và chưa bị reset;
- `DISCORD_USER_ID` là số hợp lệ;
- `DISCORD_CHANNEL_ID` đúng channel;
- bot có quyền xem/gửi tin và đã bật Message Content Intent.

### Jarvis vẫn hỏi profile khi mở YouTube

Đảm bảo service đang chạy mã mới nhất:

```bash
systemctl --user restart jarvis.service
journalctl --user -u jarvis.service -n 40 --no-pager
```

### Không mở hoặc không focus đúng Chrome Jarvis

```bash
command -v google-chrome wmctrl xprop lsof
lsof -nP -iTCP:9223 -sTCP:LISTEN
wmctrl -lx | grep -i chrome
```

Jarvis chỉ báo mở thành công khi xác minh được đúng PID Chrome sở hữu DevTools và đúng cửa sổ YouTube/Zalo. Nếu không xác định chắc chắn, Jarvis sẽ báo thất bại thay vì focus nhầm Chrome cá nhân.

### Port `9223` bị chiếm

```bash
lsof -nP -iTCP:9223 -sTCP:LISTEN
```

Không kill tiến trình khi chưa xác định chủ sở hữu. Đóng Chrome automation cũ hoặc restart Jarvis/Chrome Jarvis sau khi đã bảo toàn phiên cần thiết.

### Tóm tắt Zalo không có nội dung

- Đảm bảo đã đăng nhập trong profile Chrome Jarvis.
- Kiểm tra Zalo có nhãn **Công việc**.
- Chạy `mở zalo`, chờ giao diện tải, rồi thử lại.
- Không xóa profile nếu chưa backup phiên đăng nhập.

### MCP không kết nối

Kiểm tra Node/npm, Chrome và endpoint:

```bash
npx --version
google-chrome --version
curl -fsS http://127.0.0.1:9223/json/version
```

Không đổi remote debugging sang `0.0.0.0` để “sửa nhanh”; việc đó làm lộ quyền điều khiển Chrome ra mạng.

### TTS không hoạt động

Lệnh từ Discord và GUI/Terminal đều phải được đọc trên loa máy. Nếu chỉ Discord có tiếng, restart `jarvis.service` sau khi cập nhật.

Kiểm tra:

```bash
test -x tts/VieNeu-TTS/.venv/bin/python && echo 'TTS Python OK'
test -f tts/tts_engine.py && echo 'TTS engine OK'
command -v paplay || command -v pw-play || command -v aplay
journalctl --user -u jarvis.service -n 120 --no-pager
```

TTS worker giữ model trong RAM để phản hồi nhanh; mức RAM cao sau khi model đã load không tự động đồng nghĩa với memory leak.

## 14. Backup, cập nhật và rollback

Trước khi cập nhật:

```bash
git status --short
git -C tts/VieNeu-TTS status --short
```

Backup file đang sửa bằng cách copy trạng thái trên đĩa, không lấy từ `HEAD` nếu đang có thay đổi chưa commit.

Cập nhật an toàn:

```bash
git fetch origin
git pull --ff-only
.venv/bin/python -m unittest discover -s tests -v
systemctl --user restart jarvis.service
```

Rollback một file từ backup:

```bash
cp backups/<ten-backup>/jarvis.py jarvis.py
systemctl --user restart jarvis.service
systemctl --user is-active jarvis.service
```

Không commit các dữ liệu sau:

- `.env`;
- database và dữ liệu runtime;
- log;
- backup;
- profile Chrome;
- token/credential;
- thay đổi cục bộ trong submodule TTS nếu không thuộc phạm vi commit.

## 15. Nguyên tắc an toàn

- Chỉ bind Chrome DevTools vào loopback.
- Không tự động click dialog quyền hoặc nhập secret.
- Discord phải kiểm tra cả user allowlist và channel khi channel được cấu hình.
- Không gửi tin Zalo thật trong test nếu chưa có xác nhận.
- Không công bố nội dung Zalo hoặc exception MCP nội bộ.
- Không báo thao tác thành công trước khi runtime xác minh xong.

### Hẹn mở máy bằng Discord

Lệnh `bật` hoặc sự kiện iPhone `home` đánh thức hai máy qua Wake-on-LAN,
bật máy lạnh Turbo ở nhiệt độ đã lưu và bật quạt mức 3 kèm đảo gió. Sau 15 phút
ESP32 chỉ tắt quạt. Bộ đếm chạy trên bo kể cả khi mất Wi-Fi và mất khi
bo khởi động lại. Gửi lại `bật` để tính lại 15 phút. Gửi `bật quạt` hoặc
`mở quạt` để chạy liên tục. `quay quạt` giữ nguyên bộ đếm.
Lịch bật PC và nút vật lý chỉ đánh thức máy. Xem [cách đặt lịch riêng cho quạt và máy lạnh](esp32/ir_bridge/MAINTENANCE.md) và [cài đặt iPhone](esp32/ir_bridge/IPHONE.md).
Lệnh `tắt` hoặc `away` tắt ngay quạt và máy lạnh, hủy hẹn giờ quạt và để Jarvis trên Ubuntu xử lý `tắt pc`
(tắt Windows rồi cho Ubuntu ngủ sâu). Hai phần chạy độc lập. Ubuntu cần
đang thức và cho phép điều khiển nguồn qua Discord. Lệnh `tắt pc` không
tác động đến quạt hay máy lạnh, còn `tắt quạt` không tác động đến hai máy.

Lệnh Discord `bật quạt`, `mở quạt`, `quay quạt` (đổi chế độ đảo gió) và `tắt quạt` dùng ESP32 phát IR trực tiếp,
không cần MQTT. Xem [sơ đồ một LED và cách chuyển từ USB sang Discord](esp32/ir_bridge/MAINTENANCE.md#quạt-inverteck-qua-discord)
trước khi bật tính năng. Khóa Jarvis trên Ubuntu không khóa ESP32.

ESP32 nhận lệnh của chủ tài khoản trong kênh điều khiển, kể cả khi Ubuntu đang
ngủ S3. Cấp nguồn riêng cho ESP32 và giữ kết nối Wi-Fi cùng mạng LAN với hai
máy. Chờ tin xác nhận của ESP32 trước khi cho laptop ngủ.

- `mở máy lúc 9h30` hoặc `bật lúc 9h30` để đánh thức hai máy.
- `mở máy lúc 9h30 và bật báo thức` để phát lặp video iGJuDHh3blQ ở mức 100%
  trên đầu ra âm thanh mặc định của Ubuntu. Kiểm tra tai nghe trước khi dùng.
- `lịch bật` để xem lịch, `hủy lịch bật` để bỏ lịch.
- `tắt báo thức` hoặc đóng cửa sổ video để dừng và trả lại âm lượng.

Một lịch dùng một lần, tính theo giờ Việt Nam. Giờ đã qua được đặt cho ngày
mai. Lịch mới thay lịch cũ. Lịch lưu trong NVS; sau khi mất điện, ESP32 cần
đồng bộ giờ trước khi chạy. Khi đến giờ ESP32 phát Wake-on-LAN và gửi thông
báo qua Discord nếu có báo thức. Jarvis kiểm tra lại các tin gần nhất khi kết
nối, chỉ nhận thông báo từ chính bot trong kênh đã đặt trong tối đa ba phút.
Báo thức cần Discord, Jarvis và phiên Ubuntu đang đăng nhập. Nếu trình phát
YouTube lỗi, Jarvis dùng chuông cục bộ. Tắt hẳn Ubuntu sẽ không nhận được
Wake-on-LAN trên laptop này.

Khi báo thức đang phát, mở khóa Ubuntu sẽ dừng cả video và chuông dự phòng,
rồi khôi phục âm lượng đã lưu. Nếu Discord kết nối chậm và gửi báo thức sau
khi bạn đã mở khóa, Jarvis bỏ qua báo thức đã đến giờ đó. Bạn vẫn có thể nhắn
`tắt báo thức` khi màn hình đang khóa.

### Tài liệu đầu ngày trên Windows

Tác vụ Windows `Jarvis-DailyDoc` mở tài liệu trong trình duyệt mặc định của
tài khoản đã đăng nhập, trễ 8 giây. Tệp `%LOCALAPPDATA%\Jarvis\DailyDoc\last.txt`
lưu ngày Windows nhận lệnh mở. Đăng nhập lại trong ngày sẽ bỏ qua. Lịch tự chạy
trên Windows ngay cả khi Ubuntu tắt. Cần đăng nhập Google để xem tài liệu riêng.

Trong Jarvis → Nguồn & lịch hoặc Discord, dùng `mở tài liệu PC` để mở ngay qua
tác vụ `Jarvis-DailyDoc-Open`, kể cả khi lịch tắt. Lệnh này cũng ghi nhận ngày
đã mở. Dùng `lịch mở tài liệu PC`, `bật lịch mở tài liệu PC`, `tắt lịch mở tài liệu PC`
để kiểm tra hoặc thay đổi lịch. Lệnh từ Ubuntu cần Windows đang kết nối SSH.

### Deskflow sau khi Ubuntu thức dậy

Jarvis ghi nhận phiên Deskflow Flatpak khi Ubuntu vừa thức. Sau khi mở khóa,
Jarvis khởi động lại phiên đó một lần để làm mới kết nối chia sẻ clipboard.
Chuột và bàn phím dùng chung có thể ngắt vài giây. Nếu Deskflow đã tắt hoặc
bạn đã mở phiên mới trong lúc chờ, Jarvis giữ nguyên trạng thái đó.

### Cấu hình riêng trên từng máy

- Trong `esp32/ir_bridge/src`, chép `wake_targets.example.h` thành
  `wake_targets.local.h` và điền địa chỉ MAC thật trước khi nạp ESP32.
  Nếu thiếu file này, bản build dùng địa chỉ mẫu. Git bỏ qua file cấu hình riêng.
- Đặt `JARVIS_DAILY_DOC_URL` trong `.env` trước khi tạo tác vụ Windows bằng
  `windows_daily_doc.installation_script()`. Lệnh xem, bật, tắt và mở tài liệu
  sử dụng tác vụ đã cài trên Windows.
- `OLLAMA_KEEP_ALIVE=2m` và `OLLAMA_VISION_KEEP_ALIVE=2m` cho phép Ollama giải
  phóng mô hình sau hai phút không nhận yêu cầu AI. Kiểm tra bằng `ollama ps`.
- Trong cửa sổ trò chuyện, chọn **Thu gọn** hoặc **Mở rộng** cạnh **Có gì mới?**.
  Jarvis ghi nhớ lựa chọn khi mở lại giao diện.
- Hai mẫu trong `packaging/jarvis-pc-power.service` và
  `packaging/jarvis-pc-follow-poweroff.sudoers` cần thay `@USER@` bằng tên
  tài khoản Ubuntu trước khi cài. Kiểm tra đường dẫn ổ Projects trên máy.
