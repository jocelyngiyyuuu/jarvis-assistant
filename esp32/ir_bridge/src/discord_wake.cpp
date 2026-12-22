#include <Arduino.h>
#include <HTTPClient.h>
#include <Preferences.h>
#include <WiFiClientSecure.h>
#include <cJSON.h>
#include <time.h>
#include "wake_schedule.h"
#include <atomic>

extern const char discordRoot[] asm("_binary_discord_root_pem_start");
namespace {
constexpr char kNamespace[] = "discord-wol";
constexpr uint64_t kDiscordEpochMs = 1420070400000ULL;
constexpr unsigned kPollSeconds = 5;
constexpr size_t kMaxBody = 24576;
QueueHandle_t wakeQueue;
volatile int lastStatus = 0;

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

void readCommands(cJSON *messages, const String &owner, const String &channel,
                  uint64_t &lastId) {
  uint64_t newest = lastId;
  bool wake = false;
  uint64_t scheduleId=0;
  String action;
  int64_t actionTime=0;
  cJSON *message;
  cJSON_ArrayForEach(message, messages) {
    const uint64_t id = strtoull(textField(message, "id"), nullptr, 10);
    if (id <= lastId) continue;
    if (id > newest) newest = id;
    cJSON *author = cJSON_GetObjectItemCaseSensitive(message, "author");
    if (owner != textField(author, "id") || channel != textField(message, "channel_id") ||
        cJSON_GetObjectItemCaseSensitive(message, "webhook_id") ||
        !cJSON_IsNull(cJSON_GetObjectItemCaseSensitive(message, "edited_timestamp"))) continue;
    const int64_t created = ((id >> 22) + kDiscordEpochMs) / 1000;
    const int64_t age = static_cast<int64_t>(time(nullptr)) - created;
    if (age < -2 || age > 30) continue;
    String command(textField(message, "content"));
    command.trim();
    command.toLowerCase();
    command.replace("Ở","ở"); command.replace("Ậ","ậ"); command.replace("Ủ","ủ");
    command.replace("Ị","ị"); command.replace("Ú","ú"); command.replace("Á","á");
    command.replace("Ứ","ứ"); command.replace("À","à"); command.replace("Ỷ","ỷ");
    int seconds=0;
    if (id>scheduleId && parseWake(command.c_str(),seconds)!=Operation::Ignore) {
      scheduleId=id; action=command; actionTime=created;
    }
    if (command == "bật" || command == "bẬt") wake = true;
  }
  if(scheduleId) scheduleCommand(action,actionTime);
  lastId = newest;
  if (wake) {
    const uint8_t signal = 1;
    xQueueSend(wakeQueue, &signal, 0);
  }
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
    delay(1000);
    if (WiFi.status() != WL_CONNECTED) continue;
    if (time(nullptr) < 1700000000) {
      if (!lastClockAttempt || millis() - lastClockAttempt >= 15000) {
        configTime(0, 0, "time.google.com", "pool.ntp.org", "time.cloudflare.com");
        lastClockAttempt = millis();
      }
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
    if (!http.begin(tls, url)) continue;
    http.setUserAgent("DiscordBot (https://localhost, 1.0)");
    http.addHeader("Authorization", "Bot " + token);
    const char *headers[] = {"Retry-After"};
    http.collectHeaders(headers, 1);
    const int status = http.GET();
    lastStatus = status;
    unsigned wait = kPollSeconds;
    if (status == 200) {
      if (http.getSize() <= int(kMaxBody)) {
        String body = http.getString();
        if (body.length() <= kMaxBody) {
          cJSON *messages = cJSON_Parse(body.c_str());
          if (cJSON_IsArray(messages)) {
            readCommands(messages, owner, channel, lastId);
          } else {
            lastStatus = -100;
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
    if(reply.length() && postNotice(channel,token,reply)) reply="";
    for(unsigned i=0;i<wait*5;i++) {
      delay(200);
      if(ringing.load() && !event) break;
    }
  }
}
}  // namespace

void startDiscordWake() {
  Preferences store;
  if(store.begin("wake-clock",false)){
    scheduled.store(store.getInt("next",0));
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
  return lastStatus;
}
