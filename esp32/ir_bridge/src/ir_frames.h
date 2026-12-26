#pragma once
#include <stdint.h>
#include <stddef.h>

// One tick = one microsecond. Each RMT half-symbol holds at most 32767 ticks.
namespace pulses {
template<typename Item>
inline void pair(Item &item, unsigned mark, unsigned space) {
  item.level0 = 1; item.duration0 = mark;
  item.level1 = 0; item.duration1 = space;
}
template<typename Item>
inline void silence(Item &item, unsigned us) {
  item.level0 = 0; item.duration0 = us / 2;
  item.level1 = 0; item.duration1 = us - us / 2;
}
// Match IRremoteESP8266 Electra: LSB first per byte, then 100 ms idle.
template<typename Item>
void electra(Item (&out)[108], const uint8_t (&data)[13]) {
  pair(out[0], 9166, 4470);
  for (unsigned i = 0; i < 104; ++i)
    pair(out[i+1], 646, (data[i/8] >> (i%8)) & 1 ? 1647 : 547);
  pair(out[105], 646, 20000);
  silence(out[106], 40000);
  silence(out[107], 40000);
}
// A full NEC frame followed by one short repeat. Each occupies 193 ticks of 560 us.
template<typename Item>
void nec(Item (&out)[39], uint32_t code) {
  pair(out[0],8960,4480);
  unsigned elapsed = 8960 + 4480 + 560;
  for (unsigned i = 0; i < 32; ++i) {
    const unsigned space = (code >> (31-i)) & 1 ? 1680 : 560;
    pair(out[i+1],560,space);
    elapsed += 560 + space;
  }
  pair(out[33],560,20000);
  silence(out[34],108080 - elapsed - 20000);
  pair(out[35],8960,2240);
  pair(out[36],560,16320);
  silence(out[37],40000);
  silence(out[38],40000);
}
}
