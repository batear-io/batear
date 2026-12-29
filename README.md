<div align="center">
  <img src="icon.png" alt="Batear Logo" width="200"/>
  
  <h1>Batear</h1>
  <p><strong>An ultra-low-cost, edge-only acoustic drone detector on ESP32-S3 with encrypted LoRa or wired Ethernet/PoE alerting.</strong></p>

<p align="center">
  <a href="https://opencollective.com/batear"><img src="https://img.shields.io/opencollective/all/batear?label=Sponsors&color=blue" alt="Sponsors"></a>
  <a href="https://hackaday.com/2026/03/23/acoustic-drone-detection-on-the-cheap-with-esp32/"><img src="https://img.shields.io/badge/Featured%20on-Hackaday-black?logo=hackaday" alt="Featured on Hackaday"></a>
  <a href="https://github.com/batear-io/batear/stargazers"><img src="https://img.shields.io/github/stars/batear-io/batear?style=flat-square" alt="Stars"></a>
</p>

<p align="center">
  <a href="https://github.com/batear-io/batear/actions/workflows/esp-idf-build.yml"><img src="https://github.com/batear-io/batear/actions/workflows/esp-idf-build.yml/badge.svg" alt="Firmware Build"></a>
  <a href="https://github.com/batear-io/batear/releases/latest"><img src="https://img.shields.io/github/v/release/batear-io/batear" alt="Latest Release"></a>
  <a href="https://github.com/batear-io/batear/actions/workflows/host-tests.yml"><img src="https://github.com/batear-io/batear/actions/workflows/host-tests.yml/badge.svg?branch=main" alt="Host Unit Tests"></a>
  <a href="https://github.com/batear-io/batear/actions/workflows/cppcheck.yml"><img src="https://github.com/batear-io/batear/actions/workflows/cppcheck.yml/badge.svg" alt="Static Analysis"></a>
</p>

  <br>
  <p><em>"Built for defense, hoping it becomes unnecessary. We believe in a world where no one needs to fear the sky."</em></p>
</div>

---

## 🧠 Models

| | Batear mini | Batear large |
|:---|:---|:---|
| **Runs on** | An ESP32-S3 board with about $15 of parts. It is the detector in this firmware | A computer |
| **Finds** | 68 % of the drone pieces | 77 % of the drone pieces |
| **Get it** | **[Download on Hugging Face](https://huggingface.co/batear-io/batear-mini)** (MIT) | **[Try it in your browser](https://huggingface.co/spaces/TINGENLI/batear-try)** · [Results](https://huggingface.co/batear-io/batear-large) |

Both are measured at 3 % false alarms, on 10-second pieces of recordings the networks were not trained on: two kinds of drone, up to 20 m away. The pages describe the test and its limits. The weights of Batear large are not public; for working together, write to [contact@batear.io](mailto:contact@batear.io).

## 🎙️ Share a Recording

**[Upload yours at batear.io/upload](https://www.batear.io/upload/)**. Recordings from new places and drone models make both networks better, and so do everyday sounds without a drone. A phone recording is fine, and you need no account. Everything we publish is in the [open dataset](https://huggingface.co/datasets/batear-io/drone-audio).

---

## 🦇 What Is Batear?

Batear turns an ESP32-S3 board and a MEMS microphone into an always-on acoustic drone detector. It listens on the device itself: no cloud, no subscription, no internet connection. Put one at a window, a fence line or a rooftop, and it alerts you when it hears a drone nearby.

- **LoRa node** (Heltec V3/V4): one firmware that works as a **detector**, a **relay** or a **gateway**, chosen when you flash it. The nodes form a small encrypted mesh, and gateways pass alerts on over MQTT.
- **Wired detector** (LILYGO T-ETH-Lite S3): sends alerts straight over Ethernet/PoE, without LoRa or a gateway.

<div align="center">
  <a href="https://youtu.be/_OXP_MpExm8?si=sbgMLhAHPr7uCMk2">
    <img src="https://img.youtube.com/vi/_OXP_MpExm8/0.jpg" alt="Batear bench test video" width="480">
  </a>
  <br>
  <em>▶️ Watch the bench test</em>
</div>

## 🚀 Get Started

**[Open the Web Flasher](https://docs.batear.io/flasher/)** in Chrome or Edge on a desktop computer, connect a Heltec V3/V4 over USB-C and click Install. You need no toolchain.

> Many LILYGO T-ETH-Lite S3 boards have no USB port. Connect a 3.3 V USB-to-serial adapter to the serial pins for the first install (see [Hardware](https://docs.batear.io/hardware/)); after that, update over the network with `POST /api/ota`.

<details>
<summary><strong>Build from source</strong></summary>

```bash
# Clone
git clone https://github.com/batear-io/batear.git && cd batear

# Build detector  (swap sdkconfig.detector → sdkconfig.gateway or
# sdkconfig.wired_detector for the other roles)
idf.py -B build_detector \
  -DSDKCONFIG=build_detector/sdkconfig \
  -DSDKCONFIG_DEFAULTS="sdkconfig.defaults;sdkconfig.detector" \
  set-target esp32s3
idf.py -B build_detector -DSDKCONFIG=build_detector/sdkconfig build

# Flash (replace PORT)
idf.py -B build_detector -DSDKCONFIG=build_detector/sdkconfig -p PORT flash monitor
```

See the [full build guide](https://docs.batear.io/build-flash/) for all boards and options.

</details>

## 🏠 Home Assistant

Detectors appear in Home Assistant by themselves through MQTT discovery, one device each, with alarm state, signal strength and history. Use them to trigger lights, sirens or notifications.

<img width="720" alt="Batear detectors on a Home Assistant dashboard" src="https://github.com/user-attachments/assets/d57e30c3-9cc5-46db-8cb8-4a87c0076ae3" />

## 🏗️ Architecture

<details>
<summary><strong>Show the wireless and wired layouts</strong></summary>

### Wireless (LoRa mesh → MQTT)

```
                               direct, when in range
          ┌─────────────────────────────────────────────────────────────┐
          │                                                             ▼
┌─────────┴────────┐          ┌──────────────────┐          ┌──────────────────────┐
│ DETECTOR (×N)    │          │ RELAY (×0..N)    │          │ GATEWAY (×1..N)      │
│                  │   LoRa   │ optional         │   LoRa   │                      │
│ ICS-43434 mic    │ ───────► │                  │ ───────► │ SX1262 LoRa RX       │
│ FFT + classifier │          │ re-transmits     │          │ SSD1306 OLED + LED   │
│ Battery monitor  │          │ others' packets  │          │ Wi-Fi + MQTT         │
│ SX1262 LoRa TX   │          │ up to 3 hops     │          │ relay (optional)     │
└──────────────────┘          └──────────────────┘          └───────────┬──────────┘
                                                                        │ MQTT
                                                                        ▼
                                                            ┌──────────────────────┐
                                                            │ HOME ASSISTANT       │
                                                            │                      │
                                                            │ one device per       │
                                                            │ detector, whichever  │
                                                            │ gateway heard it     │
                                                            └──────────────────────┘

Every LoRa box is a Heltec WiFi LoRa 32 V3/V4 running the same node
firmware; its role comes from capabilities set at flash time.
Packets: AES-128-GCM, 38 bytes.
```

### Wired (Ethernet/PoE Detector → MQTT, no gateway)

```
┌──────────────────────┐
│  WIRED DETECTOR (×N) │       Ethernet (PoE)
│                      │ ───────────────────────────► ┌──────────────────────┐
│  ICS-43434 mic       │       MQTT / JSON            │   HOME ASSISTANT     │
│  FFT + classifier    │       + REST API / OTA       │   (auto-discovery)   │
│  W5500 Ethernet      │                              └──────────────────────┘
└──────────────────────┘
   LILYGO T-ETH-Lite S3
```

</details>

## 🧩 3D-Printable Case

<p align="center">
  <a href="https://makerworld.com/en/models/3581398-batear-case">
    <img src="docs/assets/batear-case.jpg" alt="Two Batear cases, one black and one white, on a mossy log; the white one shows the OLED through its window" width="300">
  </a>
</p>

Give your node a proper home. This community-designed enclosure for the **Heltec WiFi LoRa 32 V3** by [@nelson8588x2](https://github.com/nelson8588x2) has a window for the OLED and access to the buttons — **download the model and print your own:**

- 🖨️ **[MakerWorld](https://makerworld.com/en/models/3581398-batear-case)** — ready-to-print profiles
- 📐 **[GitHub](https://github.com/nelson8588x2/batear-case)** — STEP source files to remix

## 📖 Documentation

Everything is at **[docs.batear.io](https://docs.batear.io)**.

| | |
|:---|:---|
| [**Getting Started**](https://docs.batear.io/getting-started/) | Prerequisites and supported boards |
| [**Hardware**](https://docs.batear.io/hardware/) | Parts list, wiring diagrams, pin map |
| [**Build & Flash**](https://docs.batear.io/build-flash/) | Compile and flash the firmware |
| [**Configuration**](https://docs.batear.io/configuration/) | Encryption keys, frequencies, MQTT, device IDs |
| [**How It Works**](https://docs.batear.io/how-it-works/) | The detection network and its test results |
| [**Calibration**](https://docs.batear.io/calibration/) | Tuning detection thresholds |
| [**Training**](training/README.md) | Retrain the network, and credits for the recordings |
| [**Dataset**](https://huggingface.co/datasets/batear-io/drone-audio) | Listen to and download the recordings |
| [**Adding a Board**](https://docs.batear.io/adding-boards/) | Porting to new hardware |

## 💖 Support

Batear is fiscally hosted by the **Open Source Collective**, a 501(c)(6) nonprofit. Contributions pay for sensors and boards to develop and test on, and every receipt is on the [public ledger](https://opencollective.com/batear#category-BUDGET). They are not deductible as charitable contributions for U.S. federal income tax.

[**Become a sponsor on Open Collective**](https://opencollective.com/batear)

## 👤 Maintainers

<a href="https://github.com/TN666">
  <img src="https://images.weserv.nl/?url=https://github.com/TN666.png?v=4&w=200&h=200&fit=cover&mask=circle&maxage=7d" width="100">
</a>

<p><strong>Batear is a community-driven project. We welcome contributions, whether through code, field data, or financial sponsorship.</strong></p>

