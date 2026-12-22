#include "../src/wake_schedule.h"
#include <cassert>
int main() {
  int s=0;
  assert(parseWake("mở máy lúc 9h30 và bật báo thức",s)==Operation::Alarm);
  assert(s==34200);
  assert(nextWake(0,s)==9000);
  assert(nextWake(9000,s)==86400+9000);
  assert(parseWake("bật lúc9h",s)==Operation::Set && s==32400);
  assert(parseWake("bật lúc 0:00",s)==Operation::Set && !s);
  assert(nextWake(0,s)==17*3600);
  assert(parseWake("bật máy lúc 23h59 và mở ytb",s)==Operation::Alarm);
  assert(parseWake("mở máy lúc 24h",s)==Operation::Invalid);
  assert(parseWake("mở máy lúc 9h60",s)==Operation::Invalid);
  assert(parseWake("mở máy lúc 9h30 và tắt pc",s)==Operation::Invalid);
  assert(parseWake("hủy lịch bật",s)==Operation::Cancel);
  assert(parseWake("lịch bật",s)==Operation::Show);
  assert(parseWake("bật",s)==Operation::Ignore);
}
