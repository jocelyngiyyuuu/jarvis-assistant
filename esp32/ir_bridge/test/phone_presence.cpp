#include <cassert>
#define JARVIS_GPS_WEBHOOK_ID "12345678901234567"
#include "../src/phone_presence.h"

int main() {
  PhonePresence phone;
  assert(!phone.matches("", "away"));
  assert(!phone.matches("other", "home"));
  assert(!phone.matches(JARVIS_GPS_WEBHOOK_ID, "tắt"));
  assert(phone.matches(JARVIS_GPS_WEBHOOK_ID, "home"));
  assert(phone.matches(JARVIS_GPS_WEBHOOK_ID, "away"));
  assert(phone.changed(true, 1000));
  assert(!phone.changed(true, 2000));
  assert(phone.changed(false, 3000));
  assert(!phone.changed(false, 4000));
  assert(phone.changed(false, 65000));
}
