#pragma once
#include <atomic>
#include <stdint.h>
#include <string.h>

enum class FanCommand : uint8_t { None, On, Off, Swing, TimedOn, TxError };

struct FanTimer {
  static constexpr uint32_t durationMs = 15UL * 60 * 1000;
  bool active = false;
  uint32_t started = 0;

  void start(uint32_t now) { started = now; active = true; }
  void cancel() { active = false; }
  bool expired(uint32_t now) const {
    return active && uint32_t(now - started) >= durationMs;
  }
};

struct FanBatch {
  uint64_t newest = 0;
  FanCommand action = FanCommand::None;

  void consider(uint64_t id, const char *text) {
    if (id <= newest) return;
    if (!strcmp(text, "bật"))
      action = FanCommand::TimedOn;
    else if (!strcmp(text, "bật quạt") || !strcmp(text, "mở quạt") ||
        !strcmp(text, "bat quat") || !strcmp(text, "mo quat"))
      action = FanCommand::On;
    else if (!strcmp(text, "tắt") || !strcmp(text, "tắt quạt") || !strcmp(text, "tat quat"))
      action = FanCommand::Off;
    else if (!strcmp(text, "quay quạt") || !strcmp(text, "quay quat"))
      action = FanCommand::Swing;
    else return;
    newest = id;
  }
};

// Only the Arduino loop drives the IR transmitter.
extern std::atomic<FanCommand> pendingFan, completedFan;
