#include "../src/ac_repeat.h"
#include "../src/discord_ac.h"
#include <cassert>

int main() {
  AcBatch batch;
  batch.consider(1, "bật");
  assert(batch.repeatOnce && batch.action == AcCommand::Turbo);
  batch.consider(2, "tắt máy lạnh");
  batch.consider(1, "bật");
  assert(!batch.repeatOnce && batch.action == AcCommand::Off);
  batch.consider(3, "bật máy lạnh");
  assert(!batch.repeatOnce);
  AcRepeat retry;
  uint8_t frame[13] = {0xc3,0x90,0,0,0xa0,0x40,0x20,0,0x80,0x20,0,0x45,0x38};
  setFrameTemperature(frame,24);
  retry.arm(frame,100);
  assert(!retry.take(3099));
  assert(retry.take(3100) && !memcmp(frame,retry.frame,13));
  assert(!retry.take(6100));
  retry.arm(frame,7000);
  retry.cancel();
  assert(!retry.take(10000));
  retry.arm(frame,11000);
  assert(!retry.take(21000));
  retry.arm(frame,UINT32_MAX-1000);
  assert(!retry.take(1998) && retry.take(1999));
  batch.consider(4, "tắt");
  assert(batch.repeatOnce && batch.action == AcCommand::Off);
  batch.consider(5, "tắt turbo");
  assert(!batch.repeatOnce && batch.action == AcCommand::On);
  FanIrGap gap;
  assert(gap.ready(0));
  gap.mark(UINT32_MAX - 100);
  assert(!gap.ready(1898) && gap.ready(1899));
  gap.mark(1000);
  gap.mark(1500);
  assert(!gap.ready(3499) && gap.ready(3500));
}
