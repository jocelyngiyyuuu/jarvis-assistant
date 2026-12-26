#include "../src/ir_frames.h"
#include <cassert>
#include <initializer_list>
struct Symbol {unsigned duration0,level0,duration1,level1;};
template<size_t N> unsigned check(Symbol (&frame)[N]){
  unsigned us = 0;
  for(auto &s: frame){
    assert(s.duration0 && s.duration0 < 32768 && s.duration1 && s.duration1 < 32768);
    assert(!s.level1);
    us += s.duration0+s.duration1;
  }
  return us;
}
int main() {
  Symbol f[39];
  for (uint32_t code : {0x01FE807Fu,0x01FE40BFu,0x01FEA05Fu}) {
    pulses::nec(f,code);
    assert(check(f)==216160 && f[0].duration0==8960 && f[0].duration1==4480);
    uint32_t decoded=0;
    for(int i=1;i<=32;i++) {
      assert(f[i].level0 && f[i].duration0==560);
      decoded=(decoded<<1)|(f[i].duration1==1680);
    }
    assert(decoded==code && f[35].duration1==2240 && f[36].duration0==560);
  }
  Symbol a[108];
  uint8_t bytes[13]={0xc3,0x90,0,0,0xa0,0x40,0x20,0,0x80,0x20,0,0x45,0x38};
  pulses::electra(a,bytes);
  assert(check(a)>200000 && a[0].duration0==9166 && a[0].duration1==4470);
  for(int i=0;i<13;i++){
    unsigned n=0;
    for(int b=0;b<8;b++){
      const Symbol &s=a[1+i*8+b];
      assert(s.level0 && s.duration0==646);
      n|=unsigned(s.duration1==1647)<<b;
    }
    assert(n==bytes[i]);
  }
  assert(!a[106].level0 && !a[107].level0);
}
