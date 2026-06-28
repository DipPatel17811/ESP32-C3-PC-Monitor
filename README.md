# PC Monitor — ESP32-C3 OLED + Windows Tray App

Monitor your PC's CPU, RAM, GPU, VRAM, and network speeds in real-time on an ESP32-C3 with a 128×64 I2C OLED display (SSD1306).

## Hardware

- **MCU:** ESP32-C3 SuperMini (RISC-V, USB-Serial-JTAG)
- **Display:** 128×64 OLED, SSD1306, I2C address 0x3C
- **Wiring:** SDA → GPIO 8, SCL → GPIO 9

## Overview

```
┌─────────────────────┐        ┌──────────────────────┐
│  Windows PC          │        │  ESP32-C3 + OLED     │
│                      │  USB   │                      │
│  pc_monitor_gui.py   │◄──────►│  firmware/src/       │
│  (system-tray app)   │ Serial │  main.cpp            │
│                      │115200  │                      │
│  Sends every 500ms:  │        │  Shows bars for:     │
│  C:45 R:67 G:30 ...  │        │  CPU RAM GPU VRAM   │
└─────────────────────┘        └──────────────────────┘
```

## Quick Start

### 1. Flash the ESP32-C3

Open the `firmware/` folder in PlatformIO and upload:

```bash
cd firmware
pio run --target upload
```

Or flash the pre-built merged binary from a release:

```bash
python -m esptool --chip esp32c3 write_flash 0x0 path\to\firmware.bin
```

### 2. Run the PC App

#### Standalone EXE (recommended)
Download `PC_Monitor.exe` from the [latest release](https://github.com/anomalyco/esp32-c3-pc-monitor/releases/latest) and run it.

#### From source
```bash
cd pc_app
pip install -r requirements.txt
python pc_monitor_gui.py
```

### 3. Connect

1. Launch `PC_Monitor.exe` — a small window appears listing COM ports.
2. Select the ESP32-C3's COM port and click **Connect**.
3. The OLED shows live stats. Close the window to minimize to the system tray.
4. Right-click the tray icon → **Quit** to exit.

## Building from Source

### Firmware
```bash
cd firmware
pio run                          # build only
pio run --target upload          # build + flash
```

### PC App EXE
```bash
cd pc_app
pip install -r requirements.txt
pyinstaller --onefile --noconsole --name "PC_Monitor" pc_monitor_gui.py
```

## Protocol

Serial data is plain text, one line per update:

```
C:45 R:67 G:30 M:22 D:1.5 U:0.3
```

| Key | Meaning |
|-----|---------|
| `C` | CPU usage % |
| `R` | RAM usage % |
| `G` | GPU usage % |
| `M` | VRAM usage % |
| `D` | Download speed (MB/s) |
| `U` | Upload speed (MB/s) |

On connect, the PC app sends the hostname: `H:DESKTOP-ABC123` which is shown on the OLED title bar.

## License

MIT
