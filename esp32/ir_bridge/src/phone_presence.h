#pragma once
#include <string.h>
#include <stdint.h>
#if !defined(JARVIS_GPS_WEBHOOK_ID) && __has_include("phone_presence.local.h")
#include "phone_presence.local.h"
#endif
#ifndef JARVIS_GPS_WEBHOOK_ID
#define JARVIS_GPS_WEBHOOK_ID ""
#endif

struct PhonePresence {
  uint64_t lastMs = 0;
  int previous = -1;
  bool matches(const char *hook, const char *event) const {
    return JARVIS_GPS_WEBHOOK_ID[0] && !strcmp(hook, JARVIS_GPS_WEBHOOK_ID) &&
           (!strcmp(event, "home") || !strcmp(event, "away"));
  }
  bool changed(bool home, uint64_t ms) {
    if (previous == int(home) && ms - lastMs < 60000) return false;
    lastMs = ms;
    previous = int(home);
    return true;
  }
};
