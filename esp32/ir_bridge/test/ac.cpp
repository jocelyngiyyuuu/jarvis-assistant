#include "../src/discord_ac.h"
#include "../src/discord_fan.h"
#include <cassert>

int main() {
  AcBatch ac;
  FanBatch fan;
  ac.consider(12, "bật quạt");
  ac.consider(13, "tắt pc");
  ac.consider(14, "bật lúc 9h30");
  ac.consider(15, "bật máy lạnh 25 độ và tắt pc");
  assert(ac.action == AcCommand::None);
  ac.consider(7, "bật máy lạnh");
  fan.consider(7, "bật máy lạnh");
  assert(ac.action == AcCommand::Turbo && fan.action == FanCommand::None);
  ac.consider(9, "tắt máy lạnh");
  ac.consider(8, "bat may lanh");
  assert(ac.action == AcCommand::Off);
  ac.consider(10, "bat may lanh");
  assert(ac.action == AcCommand::Turbo);
  ac.consider(11, "tat may lanh");
  assert(ac.action == AcCommand::Off);
  ac.consider(12, "bật turbo");
  ac.consider(11, "tắt turbo");
  assert(ac.action == AcCommand::Turbo);
  ac.consider(13, "tắt turbo");
  assert(ac.action == AcCommand::On);
  ac.consider(14, "bật máy lạnh turbo");
  assert(ac.action == AcCommand::Turbo);
  ac.consider(15, "tắt máy lạnh");
  assert(ac.action == AcCommand::Off);
  ac.consider(16, "bật");
  assert(ac.action == AcCommand::Turbo);
  ac.consider(17, "tắt");
  assert(ac.action == AcCommand::Off);
  ac.consider(18, "bật máy lạnh 25 độ");
  assert(ac.action == AcCommand::SetTurbo && ac.celsius == 25);
  AcState state;
  assert(state.apply(parseTemperature("máy lạnh bao nhiêu độ")).celsius == 26);
  assert(state.apply(parseTemperature("máy lạnh 24 độ")).action == AcCommand::Saved);
  assert(!state.powered && state.temp == 24);
  assert(state.apply(parseTemperature("bật máy lạnh 25 độ")).action == AcCommand::Turbo);
  assert(state.apply(parseTemperature("tăng 1 độ")).action == AcCommand::Turbo);
  assert(state.temp == 26);
  assert(state.apply(parseTemperature("giảm 2 độ")).action == AcCommand::Turbo);
  assert(state.temp == 24);
  assert(state.apply(AcCommand::On).celsius == 24 && !state.turbo);
  assert(state.apply(parseTemperature("may lanh 23 do")).action == AcCommand::On);
  assert(state.apply(parseTemperature("giảm 8 độ")).action == AcCommand::Invalid);
  assert(state.temp == 23);
  assert(state.apply(parseTemperature("máy lạnh 33 độ")).action == AcCommand::Invalid);
  assert(state.apply(parseTemperature("tăng 0 độ")).action == AcCommand::Invalid);
  AcState reboot;
  reboot.restore(state.encode());
  assert(reboot.temp == 23 && !reboot.turbo && reboot.powered);
  assert(reboot.apply(AcCommand::Off).action == AcCommand::Off);
  assert(reboot.apply(AcCommand::Turbo).celsius == 23);
  for (int t=16;t<=32;++t) {
    uint8_t frame[13]={0xc3,0x93,0,0,0xa0,0x40,0x20,0,0x80,0x20,0,0x45,0};
    setFrameTemperature(frame,t);
    assert((frame[1]>>3)+8==t && (frame[1]&7)==3 && frame[5]==0x40);
    unsigned sum=0;
    for(int i=0;i<12;i++) sum+=frame[i];
    assert(frame[12]==(sum&255));
  }
}
