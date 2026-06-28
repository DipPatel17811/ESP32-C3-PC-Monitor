#include <Arduino.h>
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>

#define SCREEN_WIDTH 128
#define SCREEN_HEIGHT 64
#define OLED_RESET    -1
#define I2C_ADDR      0x3C
#define SDA_PIN       8
#define SCL_PIN       9

Adafruit_SSD1306 display(SCREEN_WIDTH, SCREEN_HEIGHT, &Wire, OLED_RESET);

// ── Incoming data ───────────────────────────────────────────
static float cpu=0, ram=0, gpu=0, gpuMem=0, downSpd=0, upSpd=0;
static unsigned long lastRx = 0;
static char buf[64];
static uint8_t bufPos = 0;
static char hostname[20] = "DESKTOP";

void parseLine(const char *line) {
  char key; float val; int pos = 0, n;
  while (sscanf(line + pos, " %c:%f%n", &key, &val, &n) >= 2) {
    if      (key == 'C') cpu = val;
    else if (key == 'R') ram = val;
    else if (key == 'G') gpu = val;
    else if (key == 'M') gpuMem = val;
    else if (key == 'D') downSpd = val;
    else if (key == 'U') upSpd = val;
    pos += n;
  }
  char h[20]=""; int hn;
  if (sscanf(line, " H:%n", &hn) > 0) {
    sscanf(line + hn, "%s", h);
    strncpy(hostname, h, sizeof(hostname)-1);
  }
}

// ── Draw ────────────────────────────────────────────────────
void drawRow(uint8_t y, const char *label, float val,
             uint8_t barW) {
  display.setCursor(2, y);
  display.print(label);
  uint8_t bx = strlen(label) * 5 + 6;
  uint8_t fill = (uint8_t)((constrain(val, 0, 100) / 100.0f) * barW);
  display.drawRect(bx, y, barW, 7, SSD1306_WHITE);
  if (fill > 1) display.fillRect(bx + 1, y + 1, fill - 1, 5, SSD1306_WHITE);
  display.setCursor(bx + barW + 3, y);
  display.print((int)val);
  display.print("%");
}

void drawNetRow(uint8_t y, const char *label, float spd,
                uint8_t barW) {
  display.setCursor(2, y);
  display.print(label);
  uint8_t bx = strlen(label) * 5 + 6;
  uint8_t maxMbps = 20;
  uint8_t fill = (uint8_t)((constrain(spd, 0, maxMbps) / maxMbps) * barW);
  display.drawRect(bx, y, barW, 7, SSD1306_WHITE);
  if (fill > 1) display.fillRect(bx + 1, y + 1, fill - 1, 5, SSD1306_WHITE);
  display.setCursor(bx + barW + 3, y);
  if (spd >= 10) display.print((int)spd);
  else if (spd >= 0.1) display.print(spd, 1);
  else display.print("0");
  display.print(" MB");
}

void setup() {
  Serial.begin(115200); delay(500);

  Wire.begin(SDA_PIN, SCL_PIN);
  if (!display.begin(SSD1306_SWITCHCAPVCC, I2C_ADDR))
    for (;;) yield();

  display.clearDisplay();
  display.setTextSize(1);
  display.setTextColor(SSD1306_WHITE);
  display.setCursor(8, 12);
  display.println(F("PC Monitor"));
  display.setCursor(8, 30);
  display.println(F("Start the GUI"));
  display.setCursor(8, 40);
  display.println(F("app on your PC."));
  display.display();
  delay(2000);
}

void loop() {
  while (Serial.available()) {
    char ch = Serial.read();
    if (ch == '\n') {
      buf[bufPos] = 0;
      if (bufPos > 0) { parseLine(buf); lastRx = millis(); }
      bufPos = 0;
    } else if (bufPos < sizeof(buf) - 1)
      buf[bufPos++] = ch;
  }

  static unsigned long lastDraw = 0;
  if (millis() - lastDraw < 100) return;
  lastDraw = millis();

  display.clearDisplay();

  if (millis() - lastRx > 3000) {
    display.setCursor(16, 24);
    display.setTextSize(2);
    display.print(F("NO DATA"));
    display.setTextSize(1);
    display.display();
    return;
  }

  // title
  display.setCursor(2, 0);
  display.setTextSize(1);
  display.print(hostname);
  display.fillCircle(123, 3, 2, SSD1306_WHITE);

  // stats rows
  uint8_t barW = 55;
  drawRow(10,   "CPU", cpu,   barW);
  drawRow(19,   "RAM", ram,   barW);
  drawRow(28,   "GPU", gpu,   barW);
  drawRow(37,   "VRM", gpuMem, barW);
  drawNetRow(47, "DL", downSpd, barW);
  drawNetRow(56, "UL", upSpd,   barW);

  display.display();
}
