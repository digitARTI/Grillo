// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 digitARTI
// Grillo: il display dell'assistente vocale.
//
// Il PC comanda lo stato via USB seriale (una riga JSON per messaggio, vedi
// grillo/device.py); il display disegna l'interfaccia e manda indietro i
// tocchi: tieni premuto per parlare, Annulla / Conferma per le azioni rischiose.
//
// Due disposizioni: a riposo la sfera è al centro con un suggerimento sotto;
// durante una conversazione scivola a sinistra e a destra compare il testo.
// L'ESP32 non ha PSRAM: la sfera ha il suo sprite, che si sposta sullo
// schermo, e il pannello del testo si disegna a strisce.

#include <Arduino.h>
#include <ArduinoJson.h>
#include <Preferences.h>
#include <math.h>

#include <vector>

#include "board.h"
#include "fonts.h"

static LGFX tft;
static LGFX_Sprite bar(&tft), stage(&tft), card(&tft), strip(&tft);

constexpr const char *FW_VERSION = "0.3";
constexpr int W = 320, H = 240, BAR_H = 28;
constexpr int STAGE_W = 168, STAGE_H = 164;
constexpr int CENTER_X = (W - STAGE_W) / 2, CENTER_Y = BAR_H;     // sfera al centro
constexpr int SIDE_X = -4, SIDE_Y = BAR_H + (H - BAR_H - STAGE_H) / 2;  // sfera a sinistra
constexpr int CARD_X = 8, CARD_Y = 194, CARD_W = 304, CARD_H = 42;
constexpr int PANEL_X = 166, PANEL_Y = 34, PANEL_W = 148, PANEL_H = 200, STRIP_H = 40;
constexpr uint32_t PC_TIMEOUT_MS = 8000, CONVERSATION_MS = 30000;
constexpr int BARS = 48;
constexpr int USER_LINE_H = 15, ANSWER_LINE_H = 19;

enum class State { Waiting, Idle, Listening, Thinking, Speaking, Confirm, Error };

// Icona sotto la sfera al posto del testo: verde ok, gialla al lavoro, rossa problema.
enum class Icon { None, Mic, Speaker, Check, Dots, Gear, Question, Alert, Cross };

// --- colori -------------------------------------------------------------------

struct Col {
  float r, g, b;
  uint16_t c565() const { return lgfx::color565(r, g, b); }
  lgfx::rgb888_t c888() const { return lgfx::rgb888_t(r, g, b); }
};

static Col mixc(Col a, Col b, float t) { return {a.r + (b.r - a.r) * t, a.g + (b.g - a.g) * t, a.b + (b.b - a.b) * t}; }

static const Col BG = {5, 8, 16};
static const Col SURFACE = {14, 20, 34};
static const Col BORDER = {32, 42, 64};
static const Col TEXT = {240, 244, 250};
static const Col MUTED = {128, 142, 166};
static const Col WHITE = {255, 255, 255};

// Ogni stato ha due tinte sature: la principale e quella verso cui sfuma.
struct Pal { Col a, b; };

static Pal palOf(State s) {
  switch (s) {
    case State::Idle:      return {{20, 230, 200}, {60, 255, 140}};   // verde acqua → menta
    case State::Listening: return {{0, 205, 255}, {70, 105, 255}};    // ciano → blu elettrico
    case State::Thinking:  return {{180, 90, 255}, {255, 80, 200}};   // viola → fucsia
    case State::Speaking:  return {{40, 255, 130}, {190, 255, 60}};   // verde neon → lime
    case State::Confirm:   return {{255, 184, 0}, {255, 110, 30}};    // ambra → arancio
    case State::Error:     return {{255, 60, 80}, {255, 40, 160}};    // rosso → rosa
    default:               return {{100, 115, 140}, {80, 90, 125}};
  }
}

// --- stato ------------------------------------------------------------------------

static State state = State::Waiting;
static String statusMsg = "In attesa del PC";
static Pal pal = palOf(State::Waiting);
static float level = 0, levelShown = 0, bars[BARS];
static uint32_t lastRx = 0, lastHello = 0, lastConversation = 0;
static Icon icon = Icon::None;
static uint32_t iconSince = 0;

static String clockText, statsText;
static bool barDirty = true;

// Conversazione: ultima domanda e ultima risposta.
static String userText, answerText;
static std::vector<String> userLines, answerLines;
static int answerTotal = 0;      // caratteri (code point) della risposta
static float answerReveal = 0;   // quanti ne sono già visibili

// Disposizione: 0 = sfera al centro, 1 = sfera a sinistra e testo a destra.
static float layoutT = 0;
static int stageX = CENTER_X, stageY = CENTER_Y;
static bool stageShown = false, cardShown = false, panelShown = false;
static int panelFirst = -1, panelLine = -1;  // finestra e riga in scrittura dell'ultimo disegno

struct Rect { int x, y, w, h; bool hit(int px, int py) const { return px >= x && px < x + w && py >= y && py < y + h; } };
static const Rect BTN_NO = {32, 164, 120, 44}, BTN_YES = {168, 164, 120, 44};
static int pressedBtn = 0;  // 0 nessuno, -1 annulla, 1 conferma
static bool confirmDirty = false, touching = false, talkSent = false;

// --- testo UTF-8 ----------------------------------------------------------------

static int cpCount(const String &s) {
  int n = 0;
  for (unsigned i = 0; i < s.length(); i++) n += (s[i] & 0xC0) != 0x80;
  return n;
}

static String cpPrefix(const String &s, int n) {
  unsigned i = 0;
  for (int seen = 0; i < s.length(); i++) {
    if ((s[i] & 0xC0) != 0x80 && seen++ == n) break;
  }
  return s.substring(0, i);
}

// Divide il testo in righe che stanno in maxW pixel, andando a capo tra le parole.
static std::vector<String> wrap(LGFX_Sprite &g, const String &text, int maxW) {
  std::vector<String> lines;
  String line, word;
  for (unsigned i = 0; i <= text.length(); i++) {
    char ch = i < text.length() ? text[i] : ' ';
    if (ch != ' ' && ch != '\n') { word += ch; continue; }
    if (word.length()) {
      String candidate = line.length() ? line + " " + word : word;
      if (line.length() && g.textWidth(candidate) > maxW) { lines.push_back(line); line = word; }
      else line = candidate;
      word = "";
    }
    if (ch == '\n' && line.length()) { lines.push_back(line); line = ""; }
  }
  if (line.length()) lines.push_back(line);
  return lines;
}

static bool conversationActive(uint32_t now) {
  if (state == State::Waiting) return false;
  if (state == State::Listening || state == State::Thinking || state == State::Speaking) return true;
  return (userText.length() || answerText.length()) && now - lastConversation < CONVERSATION_MS;
}

// --- barra in alto ----------------------------------------------------------------

static void drawLogo(LGFX_Sprite &g, float x, float y, Pal p) {
  for (int side = -1; side <= 1; side += 2) {
    g.drawWideLine(x + side * 2, y - 4, x + side * 6, y - 11, 0.8f, p.a.c565());
    g.drawSpot(x + side * 6, y - 11, 1.6f, p.b.c565());
  }
  lgfx::rgb888_t grad[] = {mixc(p.a, WHITE, 0.55f).c888(), p.a.c888(), p.b.c888()};
  g.drawGradientSpot(x, y, 5.5f, g.createGradient(grad));
}

static void renderBar() {
  bar.fillSprite(BG.c565());
  drawLogo(bar, 14, 17, pal);
  bar.loadFont(font_title);
  bar.setTextDatum(textdatum_t::middle_left);
  bar.setTextColor(TEXT.c565());
  bar.drawString("grillo", 26, 14);
  bar.setTextDatum(textdatum_t::middle_right);
  int right = W - 10;
  if (clockText.length()) {
    bar.drawString(clockText, right, 14);
    right -= bar.textWidth(clockText) + 12;
  }
  bar.unloadFont();
  bar.loadFont(font_small);
  if (state == State::Waiting) {
    bar.setTextColor(lgfx::color565(255, 90, 110));
    bar.drawString("offline", right, 15);
  } else if (statsText.length()) {
    bar.setTextColor(MUTED.c565());
    bar.drawString(statsText, right, 15);
  }
  bar.unloadFont();
  bar.drawFastHLine(10, BAR_H - 1, W - 20, mixc(BORDER, BG, 0.4f).c565());
  bar.pushSprite(0, 0);
}

// --- icone di stato ---------------------------------------------------------------------

static Icon parseIcon(const char *s) {
  static const struct { const char *name; Icon icon; } NAMES[] = {
    {"mic", Icon::Mic}, {"speaker", Icon::Speaker}, {"check", Icon::Check}, {"dots", Icon::Dots},
    {"gear", Icon::Gear}, {"question", Icon::Question}, {"alert", Icon::Alert}, {"cross", Icon::Cross}};
  for (auto &n : NAMES) if (!strcmp(s, n.name)) return n.icon;
  return Icon::None;
}

static Icon defaultIcon(State s) {
  switch (s) {
    case State::Listening: return Icon::Mic;
    case State::Thinking:  return Icon::Dots;
    case State::Speaking:  return Icon::Speaker;
    case State::Error:     return Icon::Alert;
    default:               return Icon::None;
  }
}

static void setIcon(Icon i) {
  if (i != icon) iconSince = millis();
  icon = i;
}

static const Col GREEN = {60, 255, 140}, YELLOW = {255, 205, 40}, RED = {255, 70, 90};
static const Col SPENTA = {44, 54, 74};  // spia spenta

// I disegni delle spie, centrati in (x, y), circa 14 px.
static void glyphPc(LGFX_Sprite &g, float x, float y, uint16_t c) {
  g.fillSmoothRoundRect(x - 6, y - 5, 12, 8, 1, c);
  g.fillRect(x - 4.5f, y - 3.5f, 9, 5, BG.c565());
  g.drawWideLine(x, y + 3, x, y + 5, 0.7f, c);
  g.drawWideLine(x - 3.5f, y + 5.5f, x + 3.5f, y + 5.5f, 0.7f, c);
}

static void glyphMic(LGFX_Sprite &g, float x, float y, uint16_t c) {
  g.fillSmoothRoundRect(x - 2.5f, y - 7, 5, 9, 2, c);
  for (int k = 0; k < 6; k++) {
    float a0 = k * 3.1416f / 6, a1 = (k + 1) * 3.1416f / 6;
    g.drawWideLine(x + 5 * cosf(a0), y - 2 + 5 * sinf(a0), x + 5 * cosf(a1), y - 2 + 5 * sinf(a1), 0.7f, c);
  }
  g.drawWideLine(x, y + 3, x, y + 6, 0.7f, c);
  g.drawWideLine(x - 3, y + 6, x + 3, y + 6, 0.7f, c);
}

static void glyphDots(LGFX_Sprite &g, float x, float y, Col c, bool on, float t) {
  for (int k = 0; k < 3; k++) {  // accesi in sequenza quando la spia è attiva
    float b = on ? 0.35f + 0.65f * fmaxf(0, sinf(t * 6 - k * 0.9f)) : 1;
    g.drawSpot(x - 5 + k * 5, y, on ? 1.4f + 0.7f * b : 1.6f, mixc(BG, c, b).c565());
  }
}

static void glyphGear(LGFX_Sprite &g, float x, float y, uint16_t c, float rot) {
  for (int k = 0; k < 6; k++) {
    float a = rot + k * 1.0472f;
    g.drawWideLine(x + 3.5f * cosf(a), y + 3.5f * sinf(a), x + 6.5f * cosf(a), y + 6.5f * sinf(a), 1.2f, c);
  }
  g.fillSmoothCircle(x, y, 4.5f, c);
  g.fillSmoothCircle(x, y, 2, BG.c565());
}

static void glyphSpeaker(LGFX_Sprite &g, float x, float y, uint16_t c) {
  g.fillRect(x - 6, y - 2, 3, 5, c);
  g.fillTriangle(x - 4, y, x + 0.5f, y - 5, x + 0.5f, y + 5, c);
  for (float rad : {3.5f, 6.5f})
    for (int k = 0; k < 4; k++) {
      float a0 = -0.9f + k * 0.45f, a1 = a0 + 0.45f;
      g.drawWideLine(x + 1 + rad * cosf(a0), y + rad * sinf(a0), x + 1 + rad * cosf(a1), y + rad * sinf(a1), 0.6f, c);
    }
}

static void glyphResult(LGFX_Sprite &g, float x, float y, uint16_t c, Icon i) {
  switch (i) {
    case Icon::Check:
      g.drawWideLine(x - 5, y, x - 1.5f, y + 4, 1.1f, c);
      g.drawWideLine(x - 1.5f, y + 4, x + 5.5f, y - 4.5f, 1.1f, c);
      break;
    case Icon::Cross:
      g.drawWideLine(x - 4, y - 4, x + 4, y + 4, 1.1f, c);
      g.drawWideLine(x - 4, y + 4, x + 4, y - 4, 1.1f, c);
      break;
    case Icon::Question:
      g.setTextDatum(textdatum_t::middle_center);
      g.setTextColor(c);
      g.drawString("?", x, y + 1);
      break;
    default:  // punto esclamativo
      g.drawWideLine(x, y - 5.5f, x, y + 1, 1.1f, c);
      g.drawSpot(x, y + 4.8f, 1.4f, c);
  }
}

// Cruscotto: sei spie in fila sotto la sfera, accese a seconda dello stato.
static void drawDashboard(LGFX_Sprite &g, float cx, float y, float t, uint32_t now) {
  // Spunta, croce e punto di domanda sono di passaggio: dopo 2,5 s la spia si spegne.
  if ((icon == Icon::Check || icon == Icon::Cross || icon == Icon::Question) && now - iconSince > 2500)
    setIcon(defaultIcon(state));

  bool waiting = state == State::Waiting;
  bool result = icon == Icon::Check || icon == Icon::Cross || icon == Icon::Question || icon == Icon::Alert;
  Col resultCol = icon == Icon::Check ? GREEN : icon == Icon::Question ? YELLOW : RED;
  struct Spia { bool on; Col c; } spie[6] = {
    {!waiting || sinf(t * 5) > 0, waiting ? RED : GREEN},  // PC: rossa lampeggiante se scollegato
    {state == State::Listening, GREEN},
    {icon == Icon::Dots, YELLOW},
    {icon == Icon::Gear, YELLOW},
    {state == State::Speaking, GREEN},
    {result, resultCol},
  };
  // Appena una spia si accende fa un piccolo lampo.
  float flash = 1 + 0.6f * fmaxf(0, 1 - (now - iconSince) / 250.f);

  for (int i = 0; i < 6; i++) {
    float x = cx - 60 + i * 24;
    const Spia &s = spie[i];
    Col c = s.on ? s.c : SPENTA;
    if (s.on) {
      float k = (i == 0 ? 0.28f : 0.38f) * (i == 5 || i == 2 || i == 3 ? flash : 1);
      lgfx::rgb888_t halo[] = {mixc(BG, s.c, fminf(k, 0.7f)).c888(), BG.c888()};
      g.drawGradientSpot(x, y, 11, g.createGradient(halo));
    }
    uint16_t cc = c.c565();
    switch (i) {
      case 0: glyphPc(g, x, y, cc); break;
      case 1: glyphMic(g, x, y, cc); break;
      case 2: glyphDots(g, x, y, c, s.on, t); break;
      case 3: glyphGear(g, x, y, cc, s.on ? t * 1.5f : 0); break;
      case 4: glyphSpeaker(g, x, y, cc); break;
      case 5: glyphResult(g, x, y, cc, result ? icon : Icon::Alert); break;
    }
  }
}

// --- la sfera ------------------------------------------------------------------------

static float noise(int i, float t) {
  return 0.5f + 0.25f * sinf(i * 1.7f + t * 9.1f) + 0.25f * cosf(i * 0.63f - t * 5.3f);
}

static void drawAntennae(float cx, float cy, float r, float t) {
  float speed = state == State::Listening ? 7 : state == State::Speaking ? 5 : 2;
  for (int side = -1; side <= 1; side += 2) {
    float wob = sinf(t * speed + side * 1.3f) * 4;
    float x0 = cx + side * r * 0.32f, y0 = cy - r * 0.9f;
    float xc = cx + side * r * 0.55f, yc = cy - r - 20;
    float x1 = cx + side * (r * 1.0f + wob), y1 = cy - r - 30 + fabsf(wob);
    float px = x0, py = y0;
    for (int k = 1; k <= 8; k++) {  // curva di Bézier quadratica, sempre più sottile
      float u = k / 8.f, a = (1 - u) * (1 - u), b = 2 * (1 - u) * u, d = u * u;
      float nx = a * x0 + b * xc + d * x1, ny = a * y0 + b * yc + d * y1;
      stage.drawWedgeLine(px, py, nx, ny, 1.7f - (k - 1) * 0.11f, 1.7f - k * 0.11f, mixc(pal.a, pal.b, u).c565());
      px = nx, py = ny;
    }
    lgfx::rgb888_t tip[] = {mixc(pal.b, WHITE, 0.6f).c888(), pal.b.c888(), mixc(pal.b, BG, 0.4f).c888()};
    stage.drawGradientSpot(x1, y1, 4.4f, stage.createGradient(tip));
  }
}

static void drawOrbit(float cx, float cy, float r, float t, bool front) {
  // Tre particelle su ellissi inclinate, con la scia: davanti o dietro la sfera.
  for (int k = 0; k < 3; k++) {
    float tilt = k * 1.047f + 0.3f, ca = cosf(tilt), sa = sinf(tilt);
    float rx = r + 20, ry = (r + 20) * 0.36f;
    Col pc0 = k == 1 ? pal.a : pal.b;
    for (int s = 9; s >= 0; s--) {
      float ph = t * 2.4f + k * 2.094f - s * 0.07f;
      float ex = rx * cosf(ph), ey = ry * sinf(ph);
      bool isFront = sinf(ph) > 0;
      if (isFront != front) continue;
      float fade = 1 - s / 10.f, depth = isFront ? 1 : 0.5f;
      Col pc = mixc(BG, mixc(pc0, WHITE, s == 0 ? 0.5f : 0.05f), fade * depth);
      stage.drawSpot(cx + ex * ca - ey * sa, cy + ex * sa + ey * ca, (s == 0 ? 3.4f : 2.5f) * fade + 0.4f, pc.c565());
    }
  }
}

static void renderStage(uint32_t now, int x, int y) {
  float t = now / 1000.f;
  levelShown += (level - levelShown) * 0.3f;
  float lv = levelShown / 100.f;
  const float cx = STAGE_W / 2, cy = 76;

  float r = 30;
  switch (state) {
    case State::Idle:      r = 30 + 1.5f * sinf(t * 1.8f); break;
    case State::Waiting:   r = 26 + 1.0f * sinf(t * 1.2f); break;
    case State::Listening: r = 31 + lv * 7; break;
    case State::Thinking:  r = 28 + 1.5f * sinf(t * 7); break;
    case State::Speaking:  r = 31 + lv * 6; break;
    case State::Error:     r = 28 + (sinf(t * 10) > 0 ? 1.5f : 0); break;
    default: break;
  }

  stage.fillSprite(BG.c565());

  // Alone di fondo, dalla tinta principale a quella secondaria.
  float glowK = state == State::Waiting ? 0.1f : 0.32f + lv * 0.18f;
  lgfx::rgb888_t glow[] = {mixc(BG, pal.a, glowK).c888(), mixc(BG, pal.b, glowK * 0.45f).c888(), BG.c888()};
  stage.drawGradientSpot(cx, cy, 66 + lv * 8, stage.createGradient(glow));

  // Anello di barre radiali: onda lenta a riposo, voce quando ascolta o parla.
  bool ring = state == State::Idle || state == State::Listening || state == State::Speaking || state == State::Error;
  lgfx::rgb888_t barGrad[] = {mixc(BG, pal.a, 0.7f).c888(), pal.a.c888(), mixc(pal.b, WHITE, 0.25f).c888()};
  for (int i = 0; i < BARS; i++) {
    float target = 0;
    if (state == State::Idle) target = 2 + 3 * (0.5f + 0.5f * sinf(i * 6.283f / BARS * 3 + t * 2));
    else if (state == State::Listening || state == State::Speaking) target = 3 + lv * 22 * noise(i, t);
    else if (state == State::Error) target = 2;
    bars[i] += (target - bars[i]) * (target > bars[i] ? 0.5f : 0.18f);
    if (!ring || bars[i] < 0.5f) continue;
    float a = i * 6.283f / BARS - 1.5708f, ca = cosf(a), sa = sinf(a);
    float r0 = r + 10, r1 = r0 + bars[i];
    stage.drawWideLine(cx + ca * r0, cy + sa * r0, cx + ca * r1, cy + sa * r1, 1.2f, stage.createGradient(barGrad));
  }

  if (state == State::Thinking) drawOrbit(cx, cy, r, t, false);
  if (state != State::Waiting) drawAntennae(cx, cy, r, t);

  // La sfera: quasi bianca al centro, tinta principale, bordo nella secondaria.
  lgfx::rgb888_t core[] = {mixc(pal.a, WHITE, 0.55f).c888(), pal.a.c888(), pal.b.c888(), mixc(pal.b, BG, 0.25f).c888()};
  stage.drawGradientSpot(cx, cy, r, stage.createGradient(core));
  lgfx::rgb888_t shine[] = {mixc(pal.a, WHITE, 0.9f).c888(), mixc(pal.a, WHITE, 0.5f).c888()};
  stage.drawGradientSpot(cx - r * 0.3f, cy - r * 0.34f, r * 0.3f, stage.createGradient(shine));

  if (state == State::Thinking) drawOrbit(cx, cy, r, t, true);

  drawDashboard(stage, cx, STAGE_H - 10, t, now);

  // Lo sprite si sposta: ripulisce la parte di schermo che lascia libera.
  if (stageShown) {
    uint16_t bg = BG.c565();
    if (x < stageX) tft.fillRect(x + STAGE_W, stageY, stageX - x, STAGE_H, bg);
    if (x > stageX) tft.fillRect(stageX, stageY, x - stageX, STAGE_H, bg);
    if (y > stageY) tft.fillRect(stageX, stageY, STAGE_W, y - stageY, bg);
    if (y < stageY) tft.fillRect(stageX, y + STAGE_H, STAGE_W, stageY - y, bg);
  }
  stage.pushSprite(x, y);
  stageX = x, stageY = y, stageShown = true;
}

// --- suggerimento sotto la sfera (disposizione centrale) ------------------------------

static void renderCard() {
  card.fillSprite(BG.c565());
  card.fillSmoothRoundRect(0, 0, CARD_W, CARD_H, 14, BORDER.c565());
  card.fillSmoothRoundRect(1, 1, CARD_W - 2, CARD_H - 2, 13, SURFACE.c565());
  card.setTextDatum(textdatum_t::middle_center);
  card.setTextColor(MUTED.c565());
  card.drawString(state == State::Waiting ? "Avvia Grillo sul PC" : "Tieni premuto lo schermo e parla",
                  CARD_W / 2, CARD_H / 2);
  card.pushSprite(CARD_X, CARD_Y);
}

// --- pannello della conversazione (disposizione laterale) ------------------------------

static int answerTop() {
  int shownUser = min<int>(userLines.size(), 3);
  return shownUser ? 30 + shownUser * USER_LINE_H + 12 : 12;
}

static int answerRows() { return (PANEL_H - answerTop() - 22) / ANSWER_LINE_H; }

// Righe della risposta da mostrare: durante la scrittura la finestra segue il testo.
static void answerWindow(int &first, int &line) {
  int budget = (int)answerReveal, used = 0;
  line = 0;
  for (size_t i = 0; i < answerLines.size(); i++) {
    if (used < budget) line = i;
    used += cpCount(answerLines[i]) + 1;
  }
  first = max(0, line - answerRows() + 1);
}

static void setUserText(const String &text) {
  userText = text;
  answerText = "";
  answerLines.clear();
  answerTotal = 0, answerReveal = 0;
  strip.loadFont(font_small);
  userLines = wrap(strip, text, PANEL_W - 28);
  strip.unloadFont();
  panelFirst = -1;  // da ridisegnare tutto
}

static void setAnswerText(const String &text) {
  answerText = text;
  strip.loadFont(font_body);
  answerLines = wrap(strip, text, PANEL_W - 28);
  strip.unloadFont();
  answerTotal = cpCount(text);
  answerReveal = 0;  // si scrive una lettera alla volta
  panelFirst = -1;
}

static void drawPanelStrip(int y0) {
  LGFX_Sprite &g = strip;
  const int dy = -y0;
  g.fillSprite(BG.c565());
  g.fillSmoothRoundRect(0, dy, PANEL_W, PANEL_H, 16, BORDER.c565());
  g.fillSmoothRoundRect(1, 1 + dy, PANEL_W - 2, PANEL_H - 2, 15, SURFACE.c565());
  auto visible = [&](int top, int h) { return top + h > y0 && top < y0 + STRIP_H; };

  g.setTextDatum(textdatum_t::top_left);
  int shownUser = min<int>(userLines.size(), 3);
  if (shownUser) {  // la domanda, in piccolo
    g.loadFont(font_small);
    if (visible(10, 16)) {
      g.setTextColor(MUTED.c565());
      g.drawString("TU", 14, 12 + dy);
    }
    g.setTextColor(mixc(TEXT, MUTED, 0.4f).c565());
    for (int i = 0; i < shownUser; i++) {
      int top = 28 + i * USER_LINE_H;
      if (!visible(top, USER_LINE_H)) continue;
      String s = userLines[i];
      if (i == 2 && userLines.size() > 3) s += "…";
      g.drawString(s, 14, top + dy);
    }
    g.unloadFont();
  }

  if (!answerLines.empty()) {  // la risposta, con la barretta colorata a sinistra
    int top = answerTop(), first, line;
    answerWindow(first, line);
    const Pal sp = palOf(State::Speaking);
    g.loadFont(font_small);
    if (visible(top - 2, 16)) {
      g.setTextColor(sp.a.c565());
      g.drawString("GRILLO", 14, top + dy);
    }
    g.unloadFont();
    top += 18;
    int rows = min<int>(answerRows(), answerLines.size() - first);
    if (visible(top, rows * ANSWER_LINE_H)) {
      lgfx::rgb888_t accentBar[] = {sp.a.c888(), sp.b.c888()};
      g.drawWideLine(8, top + 3 + dy, 8, top + rows * ANSWER_LINE_H - 4 + dy, 1.2f, g.createGradient(accentBar));
    }
    g.loadFont(font_body);
    g.setTextColor(TEXT.c565());
    int budget = (int)answerReveal;
    for (int i = 0; i < first; i++) budget -= cpCount(answerLines[i]) + 1;
    for (int i = first; i < first + rows && budget > 0; i++) {
      int n = cpCount(answerLines[i]), rowTop = top + (i - first) * ANSWER_LINE_H;
      if (visible(rowTop, ANSWER_LINE_H)) g.drawString(budget >= n ? answerLines[i] : cpPrefix(answerLines[i], budget), 16, rowTop + dy);
      budget -= n + 1;
    }
    g.unloadFont();
  }
  g.pushSprite(PANEL_X, PANEL_Y + y0);
}

// Ridisegna solo le strisce che cambiano: tutte se la finestra scorre, altrimenti la riga in scrittura.
static void renderPanel(bool full) {
  int first, line;
  answerWindow(first, line);
  int from = 0, to = PANEL_H;
  if (!full && first == panelFirst && line >= panelLine) {
    int top = answerTop() + 18;
    from = top + (min(line, panelLine) - first) * ANSWER_LINE_H;
    to = top + (line - first + 1) * ANSWER_LINE_H;
  }
  for (int y = 0; y < PANEL_H; y += STRIP_H)
    if (y + STRIP_H > from && y < to) drawPanelStrip(y);
  panelFirst = first, panelLine = line;
}

// --- conferma ---------------------------------------------------------------------

// Lo schermo intero non sta in RAM: la conferma si disegna a strisce di 40 righe.
static void drawConfirm(LGFX_Sprite &g, int dy) {
  const Pal p = palOf(State::Confirm);
  const Col dim = {3, 5, 10};
  g.fillSprite(dim.c565());
  g.fillSmoothRoundRect(14, 32 + dy, 292, 196, 18, mixc(p.a, dim, 0.55f).c565());
  g.fillSmoothRoundRect(15, 33 + dy, 290, 194, 17, SURFACE.c565());

  lgfx::rgb888_t icon[] = {mixc(p.a, WHITE, 0.45f).c888(), p.a.c888(), p.b.c888()};
  g.drawGradientSpot(48, 68 + dy, 16, g.createGradient(icon));
  g.loadFont(font_title);
  g.setTextDatum(textdatum_t::middle_center);
  g.setTextColor(lgfx::color565(40, 20, 0));
  g.drawString("!", 48, 69 + dy);
  g.unloadFont();

  g.loadFont(font_big);
  g.setTextDatum(textdatum_t::middle_left);
  g.setTextColor(TEXT.c565());
  g.drawString("Confermi?", 74, 68 + dy);
  g.unloadFont();

  g.loadFont(font_body);
  g.setTextDatum(textdatum_t::top_left);
  g.setTextColor(mixc(TEXT, MUTED, 0.25f).c565());
  auto lines = wrap(g, statusMsg, 252);
  for (size_t i = 0; i < lines.size() && i < 3; i++) g.drawString(lines[i], 34, 96 + i * 20 + dy);
  g.unloadFont();

  // Pulsanti a pillola: Annulla col bordo, Conferma pieno con sfumatura.
  Col noBorder = pressedBtn == -1 ? MUTED : BORDER;
  g.fillSmoothRoundRect(BTN_NO.x, BTN_NO.y + dy, BTN_NO.w, BTN_NO.h, 22, mixc(noBorder, WHITE, 0.15f).c565());
  g.fillSmoothRoundRect(BTN_NO.x + 1, BTN_NO.y + 1 + dy, BTN_NO.w - 2, BTN_NO.h - 2, 21,
                        (pressedBtn == -1 ? BORDER : SURFACE).c565());
  Col yes = pressedBtn == 1 ? mixc(p.a, WHITE, 0.35f) : p.a;
  g.fillSmoothRoundRect(BTN_YES.x, BTN_YES.y + dy, BTN_YES.w, BTN_YES.h, 22, yes.c565());
  g.loadFont(font_title);
  g.setTextDatum(textdatum_t::middle_center);
  g.setTextColor(TEXT.c565());
  g.drawString("Annulla", BTN_NO.x + BTN_NO.w / 2, BTN_NO.y + BTN_NO.h / 2 + 1 + dy);
  g.setTextColor(lgfx::color565(40, 20, 0));
  g.drawString("Conferma", BTN_YES.x + BTN_YES.w / 2, BTN_YES.y + BTN_YES.h / 2 + 1 + dy);
  g.unloadFont();
}

static void renderConfirm() {
  LGFX_Sprite full(&tft);
  full.setColorDepth(16);
  if (!full.createSprite(W, 40)) return;
  for (int y = 0; y < H; y += 40) {
    drawConfirm(full, -y);
    full.pushSprite(0, y);
  }
  full.deleteSprite();
}

// --- seriale ------------------------------------------------------------------------

static void send(const char *json) { Serial.println(json); }

static State parseState(const char *s) {
  if (!strcmp(s, "listening")) return State::Listening;
  if (!strcmp(s, "thinking")) return State::Thinking;
  if (!strcmp(s, "speaking")) return State::Speaking;
  if (!strcmp(s, "confirm")) return State::Confirm;
  if (!strcmp(s, "error")) return State::Error;
  return State::Idle;
}

static void redrawAll() {
  tft.fillScreen(BG.c565());
  barDirty = true;
  stageShown = cardShown = panelShown = false;
}

static void setState(State s, const String &msg) {
  bool wasConfirm = state == State::Confirm;
  if ((s == State::Waiting) != (state == State::Waiting)) barDirty = true, cardShown = false;  // cambia anche il suggerimento
  state = s;
  statusMsg = msg;
  if (s != State::Idle && s != State::Waiting) lastConversation = millis();
  if (s == State::Confirm) {
    pressedBtn = 0;
    confirmDirty = true;
  } else if (wasConfirm) {
    redrawAll();
  }
  if (s == State::Listening || s == State::Thinking) level = 0;
}

// Calibrazione del touch: crocette agli angoli, i valori restano nella flash.
static void loadTouchCalibration() {
  Preferences prefs;
  uint16_t cal[8];
  prefs.begin("grillo", true);
  if (prefs.getBytes("touch", cal, sizeof cal) == sizeof cal) tft.setTouchCalibrate(cal);
  prefs.end();
}

static void calibrateTouch() {
  tft.fillScreen(BG.c565());
  tft.loadFont(font_body);
  tft.setTextDatum(textdatum_t::middle_center);
  tft.setTextColor(TEXT.c565(), BG.c565());
  tft.drawString("Tocca il centro di ogni crocetta", W / 2, H / 2 - 10);
  tft.setTextColor(MUTED.c565(), BG.c565());
  tft.drawString("con la punta del dito o un pennino", W / 2, H / 2 + 12);
  tft.unloadFont();
  uint16_t cal[8];
  tft.calibrateTouch(cal, palOf(State::Idle).a.c565(), BG.c565(), 14);
  tft.setTouchCalibrate(cal);
  Preferences prefs;
  prefs.begin("grillo", false);
  prefs.putBytes("touch", cal, sizeof cal);
  prefs.end();
  send("{\"t\":\"calibrated\"}");
  lastRx = millis();
  redrawAll();
}

static void handleLine(const String &line) {
  JsonDocument doc;
  if (deserializeJson(doc, line)) return;
  lastRx = millis();
  const char *t = doc["t"] | "";
  if (!strcmp(t, "state")) {
    State s = parseState(doc["s"] | "idle");
    setState(s, doc["msg"] | "");
    Icon i = parseIcon(doc["icon"] | "");
    setIcon(i != Icon::None ? i : defaultIcon(s));
  } else if (!strcmp(t, "text")) {
    String role = doc["role"] | "", msg = doc["msg"] | "";
    if (role == "user") setUserText(msg);
    else setAnswerText(msg);
    lastConversation = millis();
  } else if (!strcmp(t, "level")) {
    level = doc["v"] | 0;
  } else if (!strcmp(t, "calibrate")) {
    calibrateTouch();
  } else if (!strcmp(t, "ping")) {
    String clk = doc["time"] | "";
    String stats;
    if (doc["cpu"].is<int>()) stats = "CPU " + String((int)doc["cpu"]) + "%   RAM " + String((int)doc["ram"]) + "%";
    if (clk != clockText || stats != statsText) { clockText = clk; statsText = stats; barDirty = true; }
  }
  // Qualsiasi messaggio dice che il PC c'è.
  if (state == State::Waiting) setState(State::Idle, ""), setIcon(Icon::None);
}

static void pollSerial() {
  static String buf;
  while (Serial.available()) {
    char ch = Serial.read();
    if (ch == '\n') { handleLine(buf); buf = ""; }
    else if (ch != '\r' && buf.length() < 1024) buf += ch;
  }
  uint32_t now = millis();
  if (state != State::Waiting && now - lastRx > PC_TIMEOUT_MS) {
    if (state == State::Confirm) setState(State::Idle, "");
    setState(State::Waiting, "In attesa del PC");
    setIcon(Icon::None);
  }
  if (state == State::Waiting && now - lastHello > 2000) {
    lastHello = now;
    char hello[64];
    snprintf(hello, sizeof hello, "{\"t\":\"hello\",\"fw\":\"grillo\",\"ver\":\"%s\"}", FW_VERSION);
    send(hello);
  }
}

// --- touch ------------------------------------------------------------------------

static void pollTouch() {
  static int hits = 0, misses = 0, lx = 0, ly = 0;
  lgfx::touch_point_t tp;
  if (tft.getTouch(&tp) > 0) { hits++; misses = 0; lx = tp.x; ly = tp.y; }
  else { misses++; hits = 0; }

  if (!touching && hits >= 2) {  // pressione stabile
    touching = true;
    if (state == State::Confirm) {
      pressedBtn = BTN_YES.hit(lx, ly) ? 1 : BTN_NO.hit(lx, ly) ? -1 : 0;
      if (pressedBtn) confirmDirty = true;
    } else if (state != State::Waiting) {
      send("{\"t\":\"talk\",\"s\":\"down\"}");
      talkSent = true;
    }
  } else if (touching && misses >= 3) {  // rilascio
    touching = false;
    if (talkSent) {
      send("{\"t\":\"talk\",\"s\":\"up\"}");
      talkSent = false;
    } else if (state == State::Confirm && pressedBtn) {
      send(pressedBtn == 1 ? "{\"t\":\"confirm\",\"v\":true}" : "{\"t\":\"confirm\",\"v\":false}");
    }
  }
}

// --- LED --------------------------------------------------------------------------

static void setLed(Col c, float f) {  // LED RGB sul retro, attivo basso e soffuso
  f = constrain(f, 0.f, 1.f) * 0.12f;
  analogWrite(PIN_LED_R, 255 - int(c.r * f));
  analogWrite(PIN_LED_G, 255 - int(c.g * f));
  analogWrite(PIN_LED_B, 255 - int(c.b * f));
}

// --- avvio --------------------------------------------------------------------------

void setup() {
  Serial.begin(115200);
  Serial.setRxBufferSize(2048);
  pinMode(PIN_LED_R, OUTPUT);
  pinMode(PIN_LED_G, OUTPUT);
  pinMode(PIN_LED_B, OUTPUT);
  tft.init();
  tft.setRotation(1);
  tft.setBrightness(200);
  loadTouchCalibration();
  tft.fillScreen(BG.c565());
  for (auto *s : {&bar, &stage, &card, &strip}) s->setColorDepth(16);
  bar.createSprite(W, BAR_H);
  stage.createSprite(STAGE_W, STAGE_H);
  card.createSprite(CARD_W, CARD_H);
  strip.createSprite(PANEL_W, STRIP_H);
  stage.loadFont(font_body);
  card.loadFont(font_body);
}

void loop() {
  static uint32_t lastFrame = 0, lastTick = 0;
  pollSerial();
  pollTouch();
  uint32_t now = millis();

  if (state == State::Confirm) {
    if (confirmDirty) { confirmDirty = false; renderConfirm(); }
    setLed(palOf(State::Confirm).a, 0.6f + 0.4f * sinf(now / 200.f));
    delay(5);
    return;
  }
  if (now - lastFrame < 33) { delay(1); return; }  // ~30 fps
  lastFrame = now;
  float dt = min<uint32_t>(now - lastTick, 100);
  lastTick = now;

  // I colori sfumano in qualche fotogramma verso quelli dello stato nuovo.
  Pal target = palOf(state);
  Col prev = pal.a;
  pal = {mixc(pal.a, target.a, 0.14f), mixc(pal.b, target.b, 0.14f)};
  if (fabsf(prev.r - pal.a.r) + fabsf(prev.g - pal.a.g) + fabsf(prev.b - pal.a.b) > 1.5f) barDirty = true;

  // Cambio di disposizione: prima si libera lo spazio, poi la sfera scivola.
  bool side = conversationActive(now);
  if (side && cardShown) { tft.fillRect(CARD_X, CARD_Y, CARD_W, CARD_H, BG.c565()); cardShown = false; }
  if (!side && panelShown) { tft.fillRect(PANEL_X, PANEL_Y, PANEL_W, PANEL_H, BG.c565()); panelShown = false; }
  layoutT += ((side ? 1.f : 0.f) - layoutT) * 0.16f;
  if (fabsf(layoutT - (side ? 1 : 0)) < 0.01f) layoutT = side ? 1 : 0;
  float e = layoutT * layoutT * (3 - 2 * layoutT);  // smoothstep
  renderStage(now, CENTER_X + (SIDE_X - CENTER_X) * e, CENTER_Y + (SIDE_Y - CENTER_Y) * e);

  if (barDirty) { barDirty = false; renderBar(); }

  if (layoutT == 0 && !cardShown) { renderCard(); cardShown = true; }
  if (layoutT == 1) {
    bool revealing = answerReveal < answerTotal;
    if (revealing) answerReveal = min<float>(answerTotal, answerReveal + dt * 0.045f);  // ~45 caratteri al secondo
    if (!panelShown || panelFirst < 0) { renderPanel(true); panelShown = true; }
    else if (revealing) renderPanel(false);
  }
  setLed(pal.a, state == State::Waiting ? 0.3f : 0.5f + levelShown / 200.f);
}
