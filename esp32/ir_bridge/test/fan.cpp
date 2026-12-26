#include "../src/discord_fan.h"
#include <cassert>

int main() {
  FanBatch batch;
  batch.consider(8, "bật lúc 9h30");
  batch.consider(9, "tắt pc");
  batch.consider(10, "bật quạt lúc 9h");
  batch.consider(11, "tắt báo thức");
  batch.consider(12, "tat");
  batch.consider(13, "quay quạt lúc 9h");
  assert(batch.action == FanCommand::None);
  batch.consider(2, "bật");
  assert(batch.action == FanCommand::TimedOn);
  FanTimer timer;
  assert(!timer.expired(900000));
  timer.start(100);
  assert(!timer.expired(900099) && timer.expired(900100));
  timer.start(800000);
  assert(!timer.expired(900100));
  timer.cancel();
  assert(!timer.expired(1700000));
  timer.start(UINT32_MAX - 1000);
  assert(!timer.expired(898998) && timer.expired(898999));
  batch.consider(4, "tắt");
  batch.consider(3, "bật");
  assert(batch.action == FanCommand::Off);
  batch.consider(5, "mở quạt");
  batch.consider(5, "tắt quạt");
  assert(batch.action == FanCommand::On);
  batch.consider(6, "tat quat");
  assert(batch.action == FanCommand::Off);
  batch.consider(7, "quay quạt");
  assert(batch.action == FanCommand::Swing);
  batch.consider(8, "tat quat");
  batch.consider(7, "quay quạt");
  assert(batch.action == FanCommand::Off);
  batch.consider(9, "quay quat");
  assert(batch.action == FanCommand::Swing);
  batch.consider(10, "bat quat");
  assert(batch.action == FanCommand::On);
}
