#include <initializer_list>
#include "../src/device_schedule.h"
#include <cassert>
using namespace device_clock;
int main() {
  const uint32_t now = 1700000000;
  for (auto s : {"bật quạt", "tắt", "bật máy lạnh turbo", "bật lúc 9h", "hủy lịch bật", "bật quạt 2"})
    assert(parse(s, now).op == Operation::Ignore);
  for (auto s : {"bật quạt sau 0p", "bật quạt sau -1", "bật quạt lúc 24h", "bật máy lạnh lúc 9:60",
                 "bật quạt sau 25h", "bật quạt sau 1h60", "bật máy lạnh sau 30 phút và bật máy",
                 "bật quạt sau 9999999999999p","bật quạt lúc 8:"})
    assert(parse(s, now).op == Operation::Invalid);
  Slots a;
  a.apply(parse("bật quạt sau 15 phút", now));
  a.apply(parse("bật máy lạnh sau 1h30", now));
  assert(a.fan == now + 900 && a.ac == now + 5400);
  Slots b; b.restore(a.packed());
  assert(!b.consume(now+899) && b.consume(now+900)==Fan && !b.consume(now+901));
  assert(b.ac == now+5400);
  b.apply(parse("hủy lịch bật máy lạnh", now));
  assert(!b.ac);
  b.apply(parse("bật quạt và máy lạnh lúc 9h30",9000));
  assert(b.fan == 95400 && b.ac == 95400 && b.consume(95401)==Both);
  b.apply(parse("bật quạt/máy lạnh sau 1 giờ 20 phút",now));
  assert(b.ac==now+4800 && b.fan==b.ac);
  b.apply(parse("bat quat sau 5p",now));
  assert(b.fan==now+300 && !b.consume(now+481) && !b.fan && b.ac==now+4800);
  assert(parse("lịch quạt",now).op==Operation::Show);
  assert(parse("bật máy lạnh lúc 19:30",now).due==nextWake(now,70200));
  Slots both;
  both.apply(parse("bật quạt và máy lạnh sau 5 phút", now));
  both.apply(parse("tắt quạt và máy lạnh sau 1h", now));
  assert(both.fanOff == now+3600 && both.acOff == now+3600);
  assert(both.consume(now+300) == Both);
  assert(both.consume(now+3600) == (FanOff | AcOff));
  both.apply(parse("tắt quạt lúc 9h",now));
  both.apply(parse("tắt máy lạnh lúc 23:30",now));
  both.apply(parse("bật máy lạnh lúc 20h",now));
  both.apply(parse("hủy lịch tắt máy lạnh",now));
  assert(!both.acOff && both.ac && both.fanOff);
  both.apply(parse("hủy lịch máy lạnh",now));
  assert(!both.ac && both.fanOff);
  both.apply(parse("bật quạt lúc 9h",now));
  assert(both.consume(both.fanOff)==FanOff);
}
