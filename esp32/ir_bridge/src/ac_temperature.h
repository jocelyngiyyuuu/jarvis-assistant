#pragma once
#include <stdint.h>
#include <string.h>

enum class AcCommand : uint8_t { None, On, Turbo, Off, Set, SetTurbo, Raise, Lower, Show, Invalid, Saved, Error, TxError };

// Keep the command and its argument together across the two ESP32 tasks.
struct AcRequest {
  AcCommand action;
  uint8_t celsius;
  uint16_t repeatOnce;
  constexpr AcRequest(AcCommand cmd = AcCommand::None, uint8_t value = 0, bool repeat = false)
    : action(cmd), celsius(value), repeatOnce(repeat) {}
};
static_assert(sizeof(AcRequest)==4, "AC request must fit in one atomic word");

inline bool validDegrees(int n) { return n >= 16 && n <= 32; }

inline AcRequest parseTemperature(const char *text) {
  if (!strcmp(text,"máy lạnh bao nhiêu độ") || !strcmp(text,"may lanh bao nhieu do") ||
      !strcmp(text,"máy lạnh bao nhiêu độ?") || !strcmp(text,"may lanh bao nhieu do?"))
    return AcCommand::Show;
  struct Prefix {const char *text; AcCommand action;};
  const Prefix prefixes[] = {
    {"bật máy lạnh ",AcCommand::SetTurbo},{"bat may lanh ",AcCommand::SetTurbo},
    {"máy lạnh ",AcCommand::Set},{"may lanh ",AcCommand::Set},
    {"tăng ",AcCommand::Raise},{"tang ",AcCommand::Raise},
    {"giảm ",AcCommand::Lower},{"giam ",AcCommand::Lower}
  };
  for (auto &p: prefixes) {
    size_t len = strlen(p.text);
    if (strncmp(text,p.text,len)) continue;
    const char *s = text + len;
    if (*s < '0' || *s > '9') return {};
    int n = 0;
    while (*s >= '0' && *s <= '9') {
      if (n < 100) n = 10*n + (*s - '0');
      ++s;
    }
    while (*s == ' ') ++s;
    if (strcmp(s,"độ") && strcmp(s,"do") && strcmp(s,"°c")) return {};
    const bool delta = p.action == AcCommand::Raise || p.action == AcCommand::Lower;
    if (delta ? n < 1 || n > 16 : !validDegrees(n)) return AcCommand::Invalid;
    return {p.action, uint8_t(n)};
  }
  return {};
}

struct AcState {
  uint8_t temp = 26;
  bool turbo = false;
  bool powered = false;
  uint8_t encode() const { return temp | (turbo ? 64 : 0) | (powered ? 128 : 0); }
  void restore(uint8_t value) {
    if (!validDegrees(value & 63)) return;
    temp = value & 63;
    turbo = value & 64;
    powered = value & 128;
  }
  AcRequest apply(AcRequest r) {
    int next = temp;
    switch (r.action) {
      case AcCommand::Show: return {AcCommand::Show,temp};
      case AcCommand::Off: powered = false; return AcCommand::Off;
      case AcCommand::On: turbo = false; powered = true; break;
      case AcCommand::Turbo: turbo = powered = true; break;
      case AcCommand::SetTurbo:
        if (!validDegrees(r.celsius)) return AcCommand::Invalid;
        turbo = powered = true;
        next = r.celsius; break;
      case AcCommand::Set: next = r.celsius; break;
      case AcCommand::Raise: next += r.celsius; break;
      case AcCommand::Lower: next -= r.celsius; break;
      default: return r;
    }
    if (!validDegrees(next)) return AcCommand::Invalid;
    temp = uint8_t(next);
    if (!powered) return {AcCommand::Saved,temp};
    return {turbo ? AcCommand::Turbo : AcCommand::On,temp};
  }
};

// Electra byte 1 stores (temperature - 8) above the three swing bits.
inline void setFrameTemperature(uint8_t (&frame)[13], uint8_t temp) {
  frame[1] = uint8_t((frame[1] & 7) | ((temp-8)<<3));
  uint8_t sum = 0;
  for (int i=0; i<12; ++i) sum += frame[i];
  frame[12] = sum;
}
