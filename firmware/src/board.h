// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 digitARTI
// Pin e driver dell'ESP32-2432S028 ("Cheap Yellow Display").
#pragma once

#define LGFX_USE_V1
#include <LovyanGFX.hpp>

// LED RGB sul retro, attivo basso.
constexpr int PIN_LED_R = 4;
constexpr int PIN_LED_G = 16;
constexpr int PIN_LED_B = 17;

class LGFX : public lgfx::LGFX_Device {
#ifdef CYD_ST7789
  lgfx::Panel_ST7789 panel;
#else
  lgfx::Panel_ILI9341 panel;
#endif
  lgfx::Bus_SPI bus;
  lgfx::Light_PWM light;
  lgfx::Touch_XPT2046 touch;

 public:
  LGFX() {
    {  // Display su HSPI
      auto cfg = bus.config();
      cfg.spi_host = HSPI_HOST;
      cfg.spi_mode = 0;
      cfg.freq_write = 27000000;  // più alto dà glitch su alcune schede
      cfg.freq_read = 16000000;
      cfg.pin_sclk = 14;
      cfg.pin_mosi = 13;
      cfg.pin_miso = 12;
      cfg.pin_dc = 2;
      bus.config(cfg);
      panel.setBus(&bus);
    }
    {
      auto cfg = panel.config();
      cfg.pin_cs = 15;
      cfg.pin_rst = -1;
      cfg.pin_busy = -1;
      cfg.panel_width = 240;
      cfg.panel_height = 320;
      cfg.readable = true;
      cfg.bus_shared = false;
#ifdef CYD_ST7789
      cfg.invert = false;
#endif
      panel.config(cfg);
    }
    {  // Retroilluminazione
      auto cfg = light.config();
      cfg.pin_bl = 21;
      cfg.freq = 12000;
      cfg.pwm_channel = 7;
      light.config(cfg);
      panel.setLight(&light);
    }
    {  // Touch resistivo XPT2046, su pin separati (VSPI)
      auto cfg = touch.config();
      cfg.spi_host = VSPI_HOST;
      cfg.freq = 1000000;
      cfg.pin_sclk = 25;
      cfg.pin_mosi = 32;
      cfg.pin_miso = 39;
      cfg.pin_cs = 33;
      cfg.pin_int = 36;
      cfg.bus_shared = false;
      // Su questa scheda il touch è ruotato di 180° rispetto allo schermo: entrambi gli assi
      // sono invertiti. Valori di partenza: la calibrazione salvata (calibra_touch.bat) li sostituisce.
      cfg.x_min = 3900;
      cfg.x_max = 300;
      cfg.y_min = 3700;
      cfg.y_max = 200;
      cfg.offset_rotation = 0;
      touch.config(cfg);
      panel.setTouch(&touch);
    }
    setPanel(&panel);
  }
};
