#pragma once
#include "wake_schedule.h"

namespace device_clock {
enum Target : uint8_t { Fan = 1, Ac = 2, Both = 3, FanOff = 4, AcOff = 8 };
struct Request {
  Operation op = Operation::Ignore;
  uint8_t targets = 0;
  uint32_t due = 0;
};

inline bool take(const char *&s, const char *word) {
  const size_t n = strlen(word);
  if (strncmp(s, word, n)) return false;
  s += n;
  while (*s == ' ') ++s;
  return true;
}
inline int number(const char *&s) {
  if (*s < '0' || *s > '9') return -1;
  int n = 0;
  while (*s >= '0' && *s <= '9') {
    if (n > 1440) return -1;
    n = n * 10 + (*s++ - '0');
  }
  while (*s == ' ') ++s;
  return n;
}
inline int delayMinutes(const char *s) {
  int n = number(s);
  if (n < 0 || n > 1440) return -1;
  if (take(s, "giờ") || take(s, "gio") || take(s, "h")) {
    n *= 60;
    if (*s) {
      int minutes = number(s);
      if (minutes < 0 || minutes > 59) return -1;
      n += minutes;
    } else return n;
  }
  take(s, "phút") || take(s, "phut") || take(s, "p") || take(s, "m");
  return *s ? -1 : n;
}
inline Request parse(const char *s, int64_t created) {
  Request r;
  Operation op;
  if (take(s,"hủy lịch ") || take(s,"huỷ lịch ") || take(s,"huy lich ")) op = Operation::Cancel;
  else if (take(s,"lịch ") || take(s,"lich ")) op = Operation::Show;
  else op = Operation::Set;
  bool prefix = take(s,"bật ") || take(s,"bat ") || take(s,"mở ") || take(s,"mo ");
  bool off = !prefix && (take(s,"tắt ") || take(s,"tat "));
  if (!prefix && !off && op == Operation::Set) return r;
  if (take(s,"quạt") || take(s,"quat")) r.targets = Fan;
  else if (take(s,"máy lạnh") || take(s,"may lanh")) r.targets = Ac;
  else return r;
  if (take(s,"và ") || take(s,"va ") || take(s,"/")) {
    if (r.targets == Fan && (take(s,"máy lạnh") || take(s,"may lanh"))) r.targets = Both;
    else if (r.targets == Ac && (take(s,"quạt") || take(s,"quat"))) r.targets = Both;
    else return {};
  }
  if (off) r.targets <<= 2;
  else if (!prefix) r.targets |= r.targets << 2;
  if (op != Operation::Set) {
    if (!*s) r.op = op;
    return r;
  }
  if (take(s,"sau")) {
    int minutes = delayMinutes(s);
    if (minutes < 1 || minutes > 1440) r.op = Operation::Invalid;
    else { r.due = created + minutes * 60; r.op = Operation::Set; }
  } else if (take(s,"lúc") || take(s,"luc")) {
    int hour = number(s);
    bool colon = *s == ':';
    r.op = Operation::Invalid;
    if (hour < 0 || hour > 23 || !(take(s,"h") || take(s,":"))) return r;
    int minute = (!colon && !*s) ? 0 : number(s);
    if (*s || minute < 0 || minute > 59) return r;
    r.due = nextWake(created, hour * 3600 + minute * 60);
    r.op = Operation::Set;
  }
  return r;
}

struct Slots {
  uint32_t fan = 0, ac = 0, fanOff = 0, acOff = 0;
  void apply(const Request &r) {
    if (r.op != Operation::Set && r.op != Operation::Cancel) return;
    if (r.targets & Fan) fan = r.due;
    if (r.targets & Ac) ac = r.due;
    if (r.targets & FanOff) fanOff = r.due;
    if (r.targets & AcOff) acOff = r.due;
  }
  uint8_t consume(uint32_t now) {
    uint8_t ready = 0;
    auto check = [&](uint32_t &due, Target target) {
      if (due && now >= due) {
        if (now - due <= 180) ready |= target;
        due = 0;
      }
    };
    // On restart, if both times are due, only use the latest (off wins a tie).
    if (fan && fanOff && now >= fan && now >= fanOff) {
      if (fan > fanOff) fanOff = 0; else fan = 0;
    }
    if (ac && acOff && now >= ac && now >= acOff) {
      if (ac > acOff) acOff = 0; else ac = 0;
    }
    check(fanOff, FanOff);
    check(acOff, AcOff);
    check(fan, Fan);
    check(ac, Ac);
    return ready;
  }
  bool operator==(const Slots &other) const {
    return fan == other.fan && ac == other.ac && fanOff == other.fanOff && acOff == other.acOff;
  }
  uint64_t packed() const { return (uint64_t(ac) << 32) | fan; }
  void restore(uint64_t value) { fan = uint32_t(value); ac = uint32_t(value >> 32); }
};
}
