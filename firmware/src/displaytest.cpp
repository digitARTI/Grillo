// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 digitARTI
// Display test: it goes through 4 configurations of the controller, to find out
// which one the board has. Upload it with:  pio run -e displaytest -t upload
#include <Arduino.h>
#define LGFX_USE_V1
#include <LovyanGFX.hpp>

struct Variant { const char *name, *desc; bool st7789, invert; };
static const Variant VARIANTS[] = {
  {"A", "ILI9341", false, false},
  {"B", "ILI9341 inverted", false, true},
  {"C", "ST7789", true, false},
  {"D", "ST7789 inverted", true, true},
};

class TestLGFX : public lgfx::LGFX_Device {
  lgfx::Panel_ILI9341 ili;
  lgfx::Panel_ST7789 st;
  lgfx::Bus_SPI bus;
  lgfx::Light_PWM light;

 public:
  void use(const Variant &v) {
    auto b = bus.config();
    b.spi_host = HSPI_HOST;
    b.spi_mode = 0;
    b.freq_write = 27000000;
    b.pin_sclk = 14; b.pin_mosi = 13; b.pin_miso = 12; b.pin_dc = 2;
    bus.config(b);
    auto l = light.config();
    l.pin_bl = 21; l.freq = 12000; l.pwm_channel = 7;
    light.config(l);
    lgfx::Panel_Device *p = v.st7789 ? (lgfx::Panel_Device *)&st : (lgfx::Panel_Device *)&ili;
    auto c = p->config();
    c.pin_cs = 15; c.pin_rst = -1; c.pin_busy = -1;
    c.panel_width = 240; c.panel_height = 320;
    c.invert = v.invert; c.bus_shared = false;
    p->config(c);
    p->setBus(&bus);
    p->setLight(&light);
    setPanel(p);
  }
};

static TestLGFX tft;

void setup() { Serial.begin(115200); }

void loop() {
  for (const auto &v : VARIANTS) {
    tft.use(v);
    tft.init();
    tft.setRotation(1);
    tft.setBrightness(200);
    tft.fillScreen(TFT_BLACK);
    int w = tft.width(), h = tft.height();
    tft.fillRect(0, h - 60, w / 3, 60, TFT_RED);
    tft.fillRect(w / 3, h - 60, w / 3, 60, TFT_GREEN);
    tft.fillRect(2 * w / 3, h - 60, w - 2 * w / 3, 60, TFT_BLUE);
    tft.setTextColor(TFT_WHITE);
    tft.setFont(&fonts::FreeSansBold12pt7b);
    tft.drawString("TOP LEFT", 6, 6);
    tft.setFont(&fonts::FreeSansBold24pt7b);
    tft.setTextDatum(textdatum_t::middle_center);
    tft.drawString(v.name, w / 2, h / 2 - 20);
    tft.setTextDatum(textdatum_t::top_left);
    tft.setFont(&fonts::efontJA_16);
    tft.drawString(v.desc, 6, h / 2 + 20);
    tft.setTextColor(TFT_BLACK);
    tft.drawString("RED", 8, h - 40);
    tft.drawString("GREEN", w / 3 + 8, h - 40);
    tft.setTextColor(TFT_WHITE);
    tft.drawString("BLUE", 2 * w / 3 + 8, h - 40);
    Serial.printf("Variant %s (%s)\n", v.name, v.desc);
    delay(6000);
  }
}
