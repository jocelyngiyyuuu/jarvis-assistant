#pragma once
#include <atomic>
#include <stdint.h>
#include <string.h>

#include "ac_temperature.h"

struct AcBatch {
  uint64_t newest = 0;
  AcCommand action = AcCommand::None;

  uint8_t celsius = 0;
  bool repeatOnce = false;
  bool query = false, invalid = false;

  void consider(uint64_t id, const char *text) {
    const auto temp = parseTemperature(text);
    if (temp.action == AcCommand::Show) { query = true; return; }
    if (temp.action == AcCommand::Invalid) { invalid = true; return; }
    if (id <= newest) return;
    if (!strcmp(text, "bật") || !strcmp(text, "bật máy lạnh") ||
        !strcmp(text, "bat may lanh") || !strcmp(text, "bật turbo") || !strcmp(text, "bat turbo") ||
        !strcmp(text, "bật máy lạnh turbo") || !strcmp(text, "bat may lanh turbo"))
      action = AcCommand::Turbo;
    else if (!strcmp(text, "tắt turbo") || !strcmp(text, "tat turbo"))
      action = AcCommand::On;
    else if (!strcmp(text, "tắt") || !strcmp(text, "tắt máy lạnh") || !strcmp(text, "tat may lanh"))
      action = AcCommand::Off;
    else if (temp.action != AcCommand::None) action = temp.action;
    else return;
    repeatOnce = !strcmp(text, "bật") || !strcmp(text, "tắt");
    celsius = temp.celsius;
    newest = id;
  }
};

extern std::atomic<AcRequest> pendingAc, completedAc;
