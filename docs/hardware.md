# Hardware

## Detector

| Component | Notes |
|:---|:---|
| Heltec WiFi LoRa 32 V3 / V4 | ESP32-S3 + SX1262 on-board |
| ICS-43434 **or** INMP441 I2S MEMS microphone | 3.3 V, L/R → GND (left channel) |

### Enclosure (3D-printable)

[![Two Batear cases, one black and one white, on a mossy log; the white one shows the OLED through its window](assets/batear-case.jpg){ width="360" align="right" }](https://makerworld.com/en/models/3581398-batear-case){ target="_blank" }

A community-designed 3D-printable case for the **Heltec WiFi LoRa 32 V3** is available — thanks to [Nelson Hsu (@nelson8588x2)](https://github.com/nelson8588x2). Download it and print your own:

- **MakerWorld** (print profiles): [Batear Case](https://makerworld.com/en/models/3581398-batear-case)
- **GitHub** (STEP source files): [nelson8588x2/batear-case](https://github.com/nelson8588x2/batear-case)

<div style="clear:both"></div>

### Wiring (ICS-43434 / INMP441 → Heltec V3 / V4)

| Mic pin | GPIO | Function |
|:---|:---|:---|
| VDD | 3.3V | Power |
| GND | GND | Ground |
| SCK | 4 | I2S bit clock (BCLK) |
| WS | 5 | I2S word select (LRCLK) |
| SD | 6 | I2S data input (DIN) |
| L/R | GND | Left channel select |

!!! note "ICS-43434 vs INMP441"
    Both mics share the same pinout and I2S protocol, so they're drop-in
    interchangeable on this wiring. ICS-43434 is preferred for drone detection
    (higher sensitivity at −38 dBFS, 130 dB SPL AOP); INMP441 is cheaper and
    easier to source, but has lower sensitivity (−26 dBFS) and a 120 dB SPL
    AOP, which can clip on close, loud sources.

### Battery monitoring (optional)

Heltec V3 / V4 ship with an on-board LiPo jack, charger, and a resistor divider that taps VBAT onto **GPIO1 (ADC1_CH0)**, gated by **GPIO37 (ADC_Ctrl, active low)**. The firmware drives the gate low only during a ~2 ms measurement window on every LoRa TX, so the divider's ~100 µA current drain is effectively eliminated between reads.

No extra wiring is required — plug a 1S LiPo into the JST connector and the detector reports `battery_v` (plus a low-battery flag below 3.4 V) in every telemetry packet. Boards without this divider can simply leave `BOARD_HAS_VBAT` at `0` in `pin_config.h` and the battery module compiles down to no-ops (readings are reported as 0 V).

## Wired Detector (Ethernet/PoE)

| Component | Notes |
|:---|:---|
| LILYGO T-ETH-Lite S3 | ESP32-S3 + W5500 Ethernet on-board, optional PoE expansion |
| ICS-43434 **or** INMP441 I2S MEMS microphone | 3.3 V, L/R → GND (left channel) |

### Wiring (ICS-43434 / INMP441 → T-ETH-Lite S3)

| Mic pin | GPIO | Function |
|:---|:---|:---|
| VDD | 3.3V | Power |
| GND | GND | Ground |
| SCK | 38 | I2S bit clock (BCLK) |
| WS | 39 | I2S word select (LRCLK) |
| SD | 40 | I2S data input (DIN) |
| L/R | GND | Left channel select |

See the [ICS-43434 vs INMP441 note above](#detector) for sensitivity / AOP
differences when choosing between the two mics.

!!! tip
    GPIO 38/39/40 are on the extension headers of the T-ETH-Lite S3. These pins avoid conflicts with the on-board W5500 Ethernet (GPIO 9–14) and the SD card slot (GPIO 5/6/7/42, see below).

### On-board microSD slot

The T-ETH-Lite S3 routes its TF slot to a 4-pin **SPI** footprint (not SDMMC), and the firmware drives it through the FATFS SDSPI driver on `SPI3_HOST` so it doesn't conflict with W5500 on `SPI2_HOST`.

| Slot pin | GPIO | Function |
|:---|:---|:---|
| MISO | 5 | SDSPI MISO |
| MOSI | 6 | SDSPI MOSI |
| SCK  | 7 | SDSPI clock |
| CS   | 42 | SDSPI chip select (SD's D3 line in 4-bit mode) |

Use a FAT32-formatted card ≤ 32 GB (SDHC). SDXC cards are typically pre-formatted exFAT, which the IDF SDSPI mount won't accept — reformat to FAT32 first. **Don't pull the card while a recording is in progress** — wait for the `REC stop: …_alarm.wav dur=…s` log line on the serial console so the FATFS directory entry is committed.

### Flashing over a cable

Many T-ETH-Lite S3 boards have **no USB port**, so the first install (and any recovery) goes through the serial pins:

1. Wire a **3.3 V** USB-to-serial adapter to the board's serial pins: adapter TX → board RX, adapter RX → board TX, GND → GND. Check the pin labels on your board's silkscreen. If the board is powered over PoE, leave the adapter's 3.3 V/5 V pin unconnected.
2. Hold **BOOT**, press and release **RST**, then release BOOT to enter download mode.
3. Flash with the [Web Flasher](https://docs.batear.io/flasher/) (pick the adapter's serial port) or `idf.py -p <port> flash`.

After that, update over the network with `POST /api/ota`. If an update ever leaves the board unable to accept OTA, the cable is the only way back, so test a new build's OTA on a board you can reach before rolling it out to boards on a pole or a roof.

### BOOT button (push-to-talk)

The on-board **BOOT** button (`GPIO 0`, the small button beside the RST button) doubles as a push-to-talk capture trigger when `BATEAR_TF_MANUAL_ENABLE=y`. Press = start recording, release = stop. The button has internal pull-up enabled at runtime; the strap reading at next reset is unaffected so `idf.py flash` keeps working unattended.

The wired detector connects directly to your network via Ethernet (RJ45). If you use a PoE expansion board, power and data come through a single cable — ideal for permanent outdoor installations.

!!! note "IP addressing"
    By default the wired detector uses DHCP. For fixed installations you can assign a static IP via the [serial console](configuration.md#serial-console) (`set eth_ip 192.168.1.50`) or at build time in `sdkconfig.wired_detector`. See [Configuration → Ethernet static IP](configuration.md#wired-detector-config) for details.

!!! tip "OTA firmware updates"
    The wired detector includes a built-in REST API (port 8080) that supports over-the-air firmware updates with automatic rollback. Upload a new binary with `curl -X POST -H "Authorization: Bearer <token>" --data-binary @ota_wired_detector.bin http://<ip>:8080/api/ota`. See the [REST API reference](api.md) for all endpoints.

## Gateway

| Component | Notes |
|:---|:---|
| Heltec WiFi LoRa 32 V3 / V4 | Uses on-board SX1262, SSD1306 OLED, and LED |

No external wiring needed — everything is on-board.

## Power button (Heltec LoRa nodes)

Hold the **PRG** button for 3 seconds to power a LoRa node off — the OLED shows *Power off: release* (or the LED blinks three times on boards without the display in use); release the button and the board goes dark. Press **PRG** again to turn it back on; it reboots and rejoins the network.

The Heltec boards have no power switch, so "off" is ESP32 deep sleep with the LoRa radio asleep and the OLED, LED and battery divider switched off. Unplug the battery for storage. The hold time is `BATEAR_POWER_OFF_HOLD_S` in menuconfig (`0` disables it).

## Relay

Same board as the gateway, no Wi-Fi needed. A relay listens continuously (~10–15 mA on top of the ESP32-S3), so power it from USB or another mains supply rather than a battery. Put it where it can hear the far detectors and reach a gateway — e.g. high up, halfway between them.

