#pragma once
#include <driver/rmt.h>
#include "ir_frames.h"

// Both encodings fit entirely in the ESP32-S3 hardware buffers. No Wi-Fi
// task, TLS handshake or serial output needs to service an in-flight frame.
struct IrHardware {
  rmt_channel_t channel;
  bool ready = false;
  unsigned errors = 0;
  explicit IrHardware(rmt_channel_t tx) : channel(tx) {}
  void begin(int pin, uint8_t blocks, uint8_t duty) {
    rmt_config_t cfg = {};
    cfg.rmt_mode = RMT_MODE_TX;
    cfg.channel = channel;
    cfg.gpio_num = gpio_num_t(pin);
    cfg.mem_block_num = blocks;
    cfg.clk_div = 80;
    cfg.tx_config.carrier_en = true;
    cfg.tx_config.carrier_freq_hz = 38000;
    cfg.tx_config.carrier_duty_percent = duty;
    cfg.tx_config.carrier_level = RMT_CARRIER_LEVEL_HIGH;
    cfg.tx_config.idle_output_en = true;
    cfg.tx_config.idle_level = RMT_IDLE_LEVEL_LOW;
    ready = rmt_config(&cfg) == ESP_OK && rmt_driver_install(channel, 0, 0) == ESP_OK;
  }
  template<size_t N> bool write(const rmt_item32_t (&items)[N]) {
    if (ready && rmt_write_items(channel,items,N,true)==ESP_OK) return true;
    ++errors;
    return false;
  }
  // Exercise both channels with the LEDs held low (no infrared command).
  bool check() {
    rmt_item32_t items[108] = {};
    for (auto &i:items) pulses::silence(i,100);
    if (channel == RMT_CHANNEL_0) return write(items);
    rmt_item32_t shortItems[39] = {};
    for (auto &i:shortItems) pulses::silence(i,100);
    return write(shortItems);
  }
  bool sendElectraAC(const uint8_t (&data)[13]) {
    rmt_item32_t items[108];
    pulses::electra(items,data);
    return write(items);
  }
  bool sendNEC(uint32_t code) {
    rmt_item32_t items[39];
    pulses::nec(items,code);
    return write(items);
  }
};
