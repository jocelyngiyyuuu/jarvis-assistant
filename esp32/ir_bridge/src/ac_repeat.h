#pragma once
#include <stdint.h>
#include <string.h>

// Arduino loop only. Replay the exact full-state IR frame, never a toggle.
struct AcRepeat {
  uint8_t frame[13] = {};
  uint32_t started = 0;
  bool active = false;

  void arm(const uint8_t (&data)[13], uint32_t now) {
    memcpy(frame, data, sizeof(frame));
    started = now;
    active = true;
  }
  void cancel() { active = false; }
  bool take(uint32_t now) {
    const uint32_t age = now - started;
    if (!active || age < 3000) return false;
    active = false;
    return age < 10000;  // Never resend a stale command after a long stall.
  }
};

// Leave a quiet interval after the fan, without blocking Wi-Fi or USB.
struct FanIrGap {
  uint32_t last = 0;
  bool waiting = false;
  void mark(uint32_t now) { last = now; waiting = true; }
  bool ready(uint32_t now) {
    if (waiting && uint32_t(now - last) >= 2000) waiting = false;
    return !waiting;
  }
};
