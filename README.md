# pico-ai-assistant

A desk companion for your server, based on the Raspberry Pi Pico (RP2040) with a 1.3-inch LCD.
Plugged into the server by USB (power + data), it shows live CPU / memory / disk / temperature /
fan graphs, or just a pair of friendly eyes.

- **Firmware** (`src/`, this directory): eyes face and server monitor screens.
- **WiFi**: the Pico W/WH can reach the agent over WiFi instead of USB data — see
  [WiFi in service/README.md](service/README.md#wifi-pico-w--wh-no-usb-data-cable).
- **Agent** (`service/`): runs on the server, collects metrics and pushes them to the Pico.
  See [service/README.md](service/README.md) for Docker setup, protocol and API.
- **Android app** (`android/`): pairs with the agent by QR and controls it. See [android/README.md](android/README.md).

Controls: **A** toggles eyes ⇄ monitor. In monitor mode joystick **left/right** changes the
page and **B** switches the theme (minimal ⇄ gauge dashboard). In eyes mode **B / X / Y**
play love / happy / talk animations.

## Requirements

- `cmake` >= 3.12
- `make`
- `arm-none-eabi-gcc` toolchain
- `sudo` (for flashing)

## Getting Started

### 1. Clone with submodules

```bash
git clone --recurse-submodules git@github.com:jooojub/jooojub-pico-ai-assistant.git
```

If you already cloned without submodules:

```bash
git submodule update --init
```

### 2. Build

The WiFi driver and lwIP are SDK submodules; fetch them once:

```bash
git -C pico-sdk submodule update --init lib/cyw43-driver lib/lwip
```

```bash
make
```

The UF2 firmware image will be generated at `build/main.uf2`.

### 3. Flash

Hold the **BOOTSEL** button on the Pico and connect it via USB, then run:

```bash
make flash
```

This will automatically:

1. Detect the Pico (`RPI-RP2` device) — polls for up to 30 seconds
2. Mount it to `./RPI-RP2`
3. Copy `build/main.uf2` to the device
4. Run `sync` and `umount`

### 3b. Update without BOOTSEL

After the first flash, the running firmware can be rebooted into the bootloader over USB,
so later updates need no button:

```bash
make update          # build, flash via picotool, restart the agent container
```

One-time setup on the machine the Pico is plugged into:

```bash
sudo apt install libusb-1.0-0-dev          # picotool needs it, then:
rm -rf build && make                       # rebuild so picotool has USB support
sudo cp service/deploy/99-pico-assistant.rules /etc/udev/rules.d/
sudo udevadm control --reload && sudo udevadm trigger
```

### 4. Clean

```bash
make clean
```

## Project Structure

```
.
├── main.c                  # Application entry point
├── src/
│   ├── app.c               # Eyes face, buttons, serial commands, main loop
│   └── monitor.c           # Server monitor screens (bars, graphs)
├── service/                # Host agent (Python / Docker), see service/README.md
├── android/                # Android app (Kotlin / Compose), see android/README.md
├── CMakeLists.txt
├── Makefile
├── pico_sdk_import.cmake
├── pico-sdk/               # Submodule: raspberrypi/pico-sdk (v2.2.0)
├── lib/
│   ├── Config/             # GPIO, SPI, I2C, PWM config
│   ├── LCD/                # LCD drivers (1.3-inch 240x240)
│   ├── OLED/               # OLED drivers
│   ├── GUI/                # Paint / drawing primitives
│   ├── Fonts/              # Bitmap fonts
│   ├── Icm20948/           # IMU driver
│   └── Infrared/           # Infrared button driver
└── examples/
    ├── LCD_1in3_test.c     # LCD 1.3-inch demo
    └── ImageData.c         # Image assets
```

## Hardware

### Pico-LCD-1.3

![Pico-LCD-1.3](doc/300px-Pico-LCD-1.3-2.jpg)

1.3inch LCD Display Module for Raspberry Pi Pico, 65K Colors, 240 × 240, SPI

| Item      | Value                         |
| --------- | ----------------------------- |
| Board     | Raspberry Pi Pico W / WH (built with `PICO_BOARD=pico_w`) |
| Platform  | RP2040                        |
| Display   | 1.3-inch LCD 240×240 (ST7789) |
| Colors    | 65K (RGB565)                  |
| Interface | SPI                           |

**Reference:** https://www.waveshare.com/wiki/Pico-LCD-1.3
