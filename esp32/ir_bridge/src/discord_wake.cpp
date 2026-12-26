#include <Arduino.h>
#include <HTTPClient.h>
#include <Preferences.h>
#include <WiFiClientSecure.h>
#include <cJSON.h>
#include <time.h>
#include "wake_schedule.h"
#include "device_schedule.h"
#include <mutex>
#include <atomic>
#include "discord_fan.h"
#include "discord_ac.h"
#include "phone_presence.h"

std::atomic<AcRequest> pendingAc{AcCommand::None}, completedAc{AcCommand::None};

std::atomic<FanCommand> pendingFan{FanCommand::None}, completedFan{FanCommand::None};

extern const char discordRoot[] asm("_binary_discord_root_pem_start");
namespace {
constexpr char kNamespace[] = "discord-wol";
constexpr uint64_t kDiscordEpochMs = 1420070400000ULL;
constexpr unsigned kPollSeconds = 2;
constexpr size_t kMaxBody = 24576;
QueueHandle_t wakeQueue;
std::atomic<int> lastStatus{0};
std::atomic<uint32_t> validPolls{0}, lastPollMs{0};

bool validId(const String &id) {
  return id.length() >= 17 && id.length() <= 20 &&
         strspn(id.c_str(), "0123456789") == id.length();
}

const char *textField(cJSON *object, const char *key) {
  cJSON *field = cJSON_GetObjectItemCaseSensitive(object, key);
  return cJSON_IsString(field) ? field->valuestring : "";
}

// Positive timestamps mean wake only. Negative timestamps include the alarm.
std::atomic<int32_t> scheduled{0};
std::atomic<int32_t> ringing{0};
String reply;
bool saveWake(int32_t value) {
  Preferences store;
  if (!store.begin("wake-clock", false)) return false;
  bool saved=store.putInt("next",value)==sizeof(int32_t);
  store.end();
  if(saved) scheduled.store(value);
  return saved;
}

void scheduleCommand(const String &cmd, int64_t created) {
  int seconds=0;
  Operation op=parseWake(cmd.c_str(),seconds);
  if(op==Operation::Ignore) return;
  if(op==Operation::Invalid) {
    reply="Dùng `mở máy lúc 9h30` hoặc `mở máy lúc 9h30 và bật báo thức`.";
    return;
  }
  if(op!=Operation::Show) {
    int32_t due=op==Operation::Cancel?0:nextWake(created,seconds);
    if(!saveWake(op==Operation::Alarm?-due:due)) {
      reply="ESP32 không lưu được lịch. Hãy thử lại."; return;
    }
  }
  int32_t value=scheduled.load();
  if(!value) reply=op==Operation::Cancel?"Đã hủy lịch bật máy.":"Chưa có lịch bật máy.";
  else reply=String("⏰ ESP32 sẽ mở máy <t:")+String(abs(value))+":F>"+
       (value<0?" và bật báo thức YouTube trên Ubuntu, loa 100%.":" (không báo thức).");
}

bool postNotice(const String &channel, const String &token, const String &content) {
  WiFiClientSecure tls; tls.setCACert(discordRoot);
  HTTPClient http; http.setConnectTimeout(5000); http.setTimeout(5000);
  if(!http.begin(tls,"https://discord.com/api/v10/channels/"+channel+"/messages")) return false;
  http.setUserAgent("DiscordBot (https://localhost, 1.0)");
  http.addHeader("Authorization","Bot "+token);
  http.addHeader("Content-Type","application/json");
  // Only fixed phrases and decimal timestamps are inserted.
  int result=http.POST(String("{\"content\":\"")+content+"\",\"allowed_mentions\":{\"parse\":[]}}");
  http.end();
  return result>=200 && result<300;
}

std::mutex deviceMutex;
device_clock::Slots deviceSlots;
String deviceReply;

bool saveDevices(const device_clock::Slots &slots) {
  if (slots == deviceSlots) return true;
  Preferences prefs;
  if (!prefs.begin("wake-clock", false)) return false;
  bool saved = prefs.putBytes("ir-times-v2", &slots, sizeof(slots)) == sizeof(slots);
  prefs.end();
  if (saved) deviceSlots = slots;
  return saved;
}

// The Discord API may return recent messages in either order.
struct DeviceBatch {
  struct Item { uint64_t id; device_clock::Request request; };
  Item items[4];  // matches the Discord poll limit
  size_t count = 0;
  void consider(uint64_t id, const char *text, int64_t created) {
    auto request = device_clock::parse(text, created);
    if (request.op == Operation::Ignore || count == 4) return;
    size_t i = count++;
    while (i && items[i-1].id > id) { items[i] = items[i-1]; --i; }
    items[i] = {id, request};
  }
  void commit() {
    if (!count) return;
    std::lock_guard<std::mutex> guard(deviceMutex);
    auto next = deviceSlots;
    uint8_t targets = 0;
    bool invalid = false;
    for (size_t i = 0; i < count; ++i) {
      const auto &r = items[i].request;
      if (r.op == Operation::Invalid) { invalid = true; continue; }
      next.apply(r);
      targets |= r.targets;
    }
    if (!saveDevices(next)) {
      deviceReply = "ESP32 không lưu được lịch thiết bị. Hãy thử lại.";
      return;
    }
    deviceReply = invalid ? "Dùng `bật quạt sau 15 phút` hoặc `bật máy lạnh lúc 19h30`. " : "";
    auto show = [](const char *name, uint32_t due) {
      deviceReply += name;
      if (due) deviceReply += String(" <t:") + String(due) + ":F>. ";
      else deviceReply += " chưa đặt lịch. ";
    };
    if (targets & device_clock::Fan) show("Bật quạt", next.fan);
    if (targets & device_clock::FanOff) show("Tắt quạt", next.fanOff);
    if (targets & device_clock::Ac) show("Bật máy lạnh Turbo", next.ac);
    if (targets & device_clock::AcOff) show("Tắt máy lạnh", next.acOff);
  }
};

void readCommands(cJSON *messages, const String &owner, const String &channel,
                  uint64_t &lastId) {
  uint64_t newest = lastId;
  static PhonePresence presence;
  uint64_t powerId = 0, phoneId = 0;
  bool wake = false;
  bool home = false;
  DeviceBatch devices;
  FanBatch fan;
  AcBatch ac;
  uint64_t scheduleId=0;
  String action;
  int64_t actionTime=0;
  cJSON *message;
  cJSON_ArrayForEach(message, messages) {
    const uint64_t id = strtoull(textField(message, "id"), nullptr, 10);
    if (id <= lastId) continue;
    if (id > newest) newest = id;
    cJSON *author = cJSON_GetObjectItemCaseSensitive(message, "author");
    if (channel != textField(message, "channel_id") ||
        !cJSON_IsNull(cJSON_GetObjectItemCaseSensitive(message, "edited_timestamp"))) continue;
    const int64_t created = ((id >> 22) + kDiscordEpochMs) / 1000;
    const int64_t age = static_cast<int64_t>(time(nullptr)) - created;
    if (age < -2 || age > 30) continue;
    if (cJSON_GetObjectItemCaseSensitive(message, "webhook_id")) {
      const char *event = textField(message, "content");
      if (id > phoneId && presence.matches(textField(message, "webhook_id"), event)) {
        phoneId = id;
        home = !strcmp(event, "home");
      }
      continue;
    }
    if (cJSON_IsTrue(cJSON_GetObjectItemCaseSensitive(author, "bot")) ||
        owner != textField(author, "id")) continue;
    String command(textField(message, "content"));
    command.trim();
    command.toLowerCase();
    command.replace("Ở","ở"); command.replace("Ậ","ậ"); command.replace("Ủ","ủ");
    command.replace("Ị","ị"); command.replace("Ú","ú"); command.replace("Á","á");
    command.replace("Ứ","ứ"); command.replace("À","à"); command.replace("Ỷ","ỷ");
    command.replace("Ạ","ạ"); command.replace("Ắ","ắ");
    command.replace("Ờ","ờ"); command.replace("Ù","ù");
    command.replace("Đ","đ"); command.replace("Ộ","ộ"); command.replace("Ă","ă");
    command.replace("Ả","ả"); command.replace("Ê","ê");
    devices.consider(id, command.c_str(), created);
    fan.consider(id, command.c_str());
    ac.consider(id, command.c_str());
    int seconds=0;
    if (id>scheduleId && parseWake(command.c_str(),seconds)!=Operation::Ignore) {
      scheduleId=id; action=command; actionTime=created;
    }
    if (id > powerId && (command == "bật" || command == "tắt")) {
      powerId = id;
      wake = command == "bật";
    }
  }
  devices.commit();
  if(scheduleId) scheduleCommand(action,actionTime);
  lastId = newest;
  if (phoneId && presence.changed(home, phoneId >> 22)) {
    fan.consider(phoneId, home ? "bật" : "tắt");
    ac.consider(phoneId, home ? "bật" : "tắt");
    if (phoneId > powerId) wake = home;
  }
  if (wake) {
    const uint8_t signal = 1;
    xQueueSend(wakeQueue, &signal, 0);
  }
  if (ac.newest) pendingAc.store(AcRequest(ac.action, ac.celsius, ac.repeatOnce));
  else if (ac.query || ac.invalid) {
    AcRequest empty;
    pendingAc.compare_exchange_strong(empty, ac.query ? AcCommand::Show : AcCommand::Invalid);
  }
  if (fan.newest) pendingFan.store(fan.action);
}

void listen(void *) {
  Preferences prefs;
  prefs.begin(kNamespace, true);
  const String owner = prefs.getString("owner");
  const String channel = prefs.getString("channel");
  const String token = prefs.getString("token");
  prefs.end();
  if (!validId(owner) || !validId(channel) || token.isEmpty()) {
    vTaskDelete(nullptr);
    return;
  }
  uint32_t lastClockAttempt = 0;
  uint64_t lastId = 0;
  while (true) {
    if (WiFi.status() != WL_CONNECTED) { lastStatus = 0; delay(1000); continue; }
    if (time(nullptr) < 1700000000) {
      if (!lastClockAttempt || millis() - lastClockAttempt >= 15000) {
        configTime(0, 0, "time.google.com", "pool.ntp.org", "time.cloudflare.com");
        lastClockAttempt = millis();
      }
      delay(1000);
      continue;
    }
    if (!lastId) {
      // Include commands sent during Wi-Fi setup, but skip previous boots.
      struct timeval now;
      gettimeofday(&now, nullptr);
      const uint64_t nowMs = uint64_t(now.tv_sec) * 1000 + now.tv_usec / 1000;
      const uint64_t bootMs = nowMs - esp_timer_get_time() / 1000;
      lastId = (bootMs - kDiscordEpochMs) << 22;
    }
    int32_t event=ringing.load();
    if(event && (time(nullptr)-event>180 || postNotice(channel,token,String("⏰ Báo thức Ubuntu · <t:")+String(event)+":T>"))) {
      ringing.compare_exchange_strong(event,0);
    }
    if(reply.length() && postNotice(channel,token,reply)) reply="";
    WiFiClientSecure tls;
    tls.setCACert(discordRoot);
    HTTPClient http;
    http.setConnectTimeout(6000);
    http.setTimeout(6000);
    http.setReuse(false);
    String url = "https://discord.com/api/v10/channels/" + channel +
                 "/messages?limit=4&after=" + String(lastId);
    if (!http.begin(tls, url)) { delay(1000); continue; }
    http.setUserAgent("DiscordBot (https://localhost, 1.0)");
    http.addHeader("Authorization", "Bot " + token);
    const char *headers[] = {"Retry-After"};
    http.collectHeaders(headers, 1);
    const int status = http.GET();
    int outcome = status;
    unsigned wait = kPollSeconds;
    if (status == 200) {
      outcome = -101;  // oversized or incomplete body
      if (http.getSize() <= int(kMaxBody)) {
        String body = http.getString();
        if (body.length() <= kMaxBody && (http.getSize() < 0 || body.length() == size_t(http.getSize()))) {
          cJSON *messages = cJSON_Parse(body.c_str());
          if (cJSON_IsArray(messages)) {
            readCommands(messages, owner, channel, lastId);
            lastPollMs.store(millis());
            ++validPolls;
            outcome = 200;
          } else {
            outcome = -100;
          }
          cJSON_Delete(messages);
        }
      }
    } else if (status == 429) {
      wait = max(10L, http.header("Retry-After").toInt() + 1);
    } else {
      wait = (status == 401 || status == 403) ? 300 : 15;
    }
    http.end();
    lastStatus.store(outcome);
    if(reply.length() && postNotice(channel,token,reply)) reply="";
    if (deviceReply.length() && postNotice(channel,token,deviceReply)) deviceReply="";
    for(unsigned i=0;i<wait*5;i++) {
      delay(200);
      const auto sent = completedFan.exchange(FanCommand::None);
      if (sent != FanCommand::None) {
        const char *notice = "ESP32 đã phát tín hiệu tắt quạt.";
        if (sent == FanCommand::TxError) notice = "ESP32 gặp lỗi phát IR quạt.";
        else if (sent == FanCommand::TimedOn)
          notice = "ESP32 đã phát tín hiệu bật quạt kèm đảo gió, hẹn tắt quạt sau 15 phút.";
        else if (sent == FanCommand::On)
          notice = "ESP32 đã phát tín hiệu bật quạt.";
        else if (sent == FanCommand::Swing)
          notice = "ESP32 đã phát tín hiệu đổi chế độ đảo gió của quạt.";
        postNotice(channel, token, notice);
      }
      const auto sentAc = completedAc.exchange(AcCommand::None);
      if (sentAc.action != AcCommand::None) {
        String notice;
        const String degree = String(int(sentAc.celsius)) + "°C";
        switch (sentAc.action) {
          case AcCommand::Off: notice = "ESP32 đã phát tín hiệu tắt máy lạnh."; break;
          case AcCommand::On: case AcCommand::Turbo:
            notice = String("ESP32 đã phát tín hiệu máy lạnh ") + degree +
                     (sentAc.action == AcCommand::Turbo ? ", có Turbo." : ", không Turbo.");
            break;
          case AcCommand::Show: notice = String("ESP32 đang nhớ mức đặt ") + degree + "."; break;
          case AcCommand::Saved: notice = String("Đã lưu ") + degree + " cho lần bật tới, không phát IR."; break;
          case AcCommand::TxError: notice = "ESP32 gặp lỗi phát IR máy lạnh."; break;
          case AcCommand::Error: notice = "ESP32 không lưu được cài đặt máy lạnh."; break;
          default: notice = "Mức đặt phải từ 16 đến 32°C. Không thay đổi nhiệt độ."; break;
        }
        if (sentAc.repeatOnce)
          notice += " Đã phát IR 2 lần. Chưa xác nhận máy lạnh đã nhận.";
        postNotice(channel, token, notice);
      }
      if(ringing.load() && !event) break;
    }
  }
}
}  // namespace

void pollDeviceSchedules() {
  static uint32_t lastCheck = 0;
  const uint32_t tick = millis();
  if (tick - lastCheck < 250) return;
  lastCheck = tick;
  const time_t now = time(nullptr);
  if (now < 1700000000) return;
  std::lock_guard<std::mutex> guard(deviceMutex);
  auto next = deviceSlots;
  const auto ready = next.consume(now);
  // Persist removal before sending IR. A pending manual command takes priority.
  if (!saveDevices(next)) return;
  FanCommand fan = FanCommand::None;
  AcRequest ac;
  if (ready & device_clock::FanOff) pendingFan.compare_exchange_strong(fan, FanCommand::Off);
  if (ready & device_clock::AcOff) pendingAc.compare_exchange_strong(ac, AcCommand::Off);
  if (ready & device_clock::Fan) pendingFan.compare_exchange_strong(fan, FanCommand::On);
  if (ready & device_clock::Ac) pendingAc.compare_exchange_strong(ac, AcCommand::Turbo);
}

void startDiscordWake() {
  Preferences store;
  if(store.begin("wake-clock",false)){
    scheduled.store(store.getInt("next",0));
    if (store.getBytesLength("ir-times-v2") == sizeof(deviceSlots))
      store.getBytes("ir-times-v2", &deviceSlots, sizeof(deviceSlots));
    else
      deviceSlots.restore(store.getULong64("ir-times",0));
    store.end();
  }
  wakeQueue = xQueueCreate(1, sizeof(uint8_t));
  if (!wakeQueue) return;
  Preferences prefs;
  if (!prefs.begin(kNamespace, true)) return;
  bool enabled = prefs.isKey("token");
  prefs.end();
  if (enabled) xTaskCreate(listen, "discord-wol", 12288, nullptr, 1, nullptr);
}

bool configureDiscordWake(char *settings) {
  char *channel = strchr(settings, '\t');
  if (!channel) return false;
  *channel++ = 0;
  char *token = strchr(channel, '\t');
  if (!token) return false;
  *token++ = 0;
  if (!validId(settings) || !validId(channel) || strlen(token) < 40 ||
      strspn(token, "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._-") != strlen(token)) return false;
  Preferences prefs;
  if (!prefs.begin(kNamespace, false)) return false;
  bool ok = prefs.clear() && prefs.putString("owner", settings) &&
            prefs.putString("channel", channel) && prefs.putString("token", token);
  prefs.end();
  return ok;
}

bool discordWakePending() {
  int32_t slot=scheduled.load();
  if(slot) {
    const int32_t now=time(nullptr);
    const int32_t due=abs(slot);
    if(now>=due && scheduled.compare_exchange_strong(slot,0)) {
      Preferences store;
      if(store.begin("wake-clock",false)){
        if(store.getInt("next",0)==slot) store.putInt("next",0);
        store.end();
      }
      if(now-due<=180) {
        if(slot<0) ringing.store(due);
        return true;
      }
    }
  }
  uint8_t signal;
  return wakeQueue && xQueueReceive(wakeQueue, &signal, 0) == pdTRUE;
}

int discordWakeStatus() {
  int status = lastStatus.load();
  if (status == 200 && millis() - lastPollMs.load() > 30000) return -102;
  return status;
}

uint32_t discordValidPolls() { return validPolls.load(); }
