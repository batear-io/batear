# batear

ESP32-S3 acoustic drone detection with encrypted LoRa alerting or direct Ethernet/MQTT. ESP-IDF 6.x.

Same codebase builds as a **LoRa node** or a **Wired Detector** via sdkconfig files. Detector and gateway are presets of the same LoRa node image; what a node does (mic / rx / bridge / relay) is resolved at boot from NVS `node_cfg` (see `main/node_caps.h`).

## Board → Target

| Board | `set-target` | Flash |
|---|---|---|
| Heltec WiFi LoRa 32 V3 | `esp32s3` | 8 MB |
| Heltec WiFi LoRa 32 V4 | `esp32s3` | 16 MB |
| LILYGO T-ETH-Lite S3 | `esp32s3` | 16 MB |

## Build & Flash

`set-target` depends on board chip — see table above and `BOARD_IDF_TARGET` in `pin_config.h`.

```bash
# First time — set target (once per build directory)
idf.py -B build_detector -DSDKCONFIG=build_detector/sdkconfig \
 -DSDKCONFIG_DEFAULTS="sdkconfig.defaults;sdkconfig.detector" set-target esp32s3
idf.py -B build_gateway -DSDKCONFIG=build_gateway/sdkconfig \
 -DSDKCONFIG_DEFAULTS="sdkconfig.defaults;sdkconfig.gateway" set-target esp32s3
idf.py -B build_wired_detector -DSDKCONFIG=build_wired_detector/sdkconfig \
 -DSDKCONFIG_DEFAULTS="sdkconfig.defaults;sdkconfig.wired_detector" set-target esp32s3

# Build
idf.py -B build_detector -DSDKCONFIG=build_detector/sdkconfig build
idf.py -B build_gateway -DSDKCONFIG=build_gateway/sdkconfig build
idf.py -B build_wired_detector -DSDKCONFIG=build_wired_detector/sdkconfig build

# Flash
idf.py -B build_detector -DSDKCONFIG=build_detector/sdkconfig -p PORT flash monitor
idf.py -B build_gateway -DSDKCONFIG=build_gateway/sdkconfig -p PORT flash monitor
idf.py -B build_wired_detector -DSDKCONFIG=build_wired_detector/sdkconfig -p PORT flash monitor
```

## Configuration Files

| File | Purpose |
|---|---|
| `sdkconfig.defaults` | Common ESP-IDF settings (CPU freq, logging, stack) |
| `sdkconfig.detector` | LoRa node, detector preset (mic on, rx off). Board, flash size, device ID, network config |
| `sdkconfig.gateway` | LoRa node, gateway preset (mic off, rx on, bridge auto). Board, flash size, network config |
| `sdkconfig.node_v3` / `sdkconfig.node_v4` | LoRa node, all caps `auto` — what CI builds and releases (`merged_node_v3/v4.bin`). The flasher's LoRa Node tab flashes this image and writes the ticked `node_cfg` caps to NVS (v2.x releases: detector or gateway image, relay / mixed roles blocked) |
| `partitions_lora.csv` | LoRa node partition table: 3 MiB factory app (the combined image is >1 MiB) |
| `sdkconfig.wired_detector` | Board, flash size, role, MQTT config (Ethernet) |

Key parameters in sdkconfig role files:

| Config | Description |
|---|---|
| `CONFIG_BATEAR_BOARD_*` | Board selection (determines GPIO mapping) |
| `CONFIG_ESPTOOLPY_FLASHSIZE_*` | Flash size (must match board hardware) |
| `CONFIG_BATEAR_NET_KEY` | 32-char hex AES-128 LoRa key. Detector + Gateway only — must match on all LoRa devices. Wired Detector role does not need this key. (overridden by NVS) |
| `CONFIG_BATEAR_LORA_FREQ` | LoRa frequency in kHz (detector/gateway only). (overridden by NVS) |
| `CONFIG_BATEAR_LORA_SYNC_WORD` | LoRa network isolation (detector/gateway only). (overridden by NVS) |
| `CONFIG_BATEAR_DEVICE_ID` | Detector/wired detector only, 0–255. (overridden by NVS) |
| `CONFIG_BATEAR_WIFI_SSID` | Gateway Wi-Fi SSID (overridden by NVS) |
| `CONFIG_BATEAR_WIFI_PASS` | Gateway Wi-Fi password (overridden by NVS) |
| `CONFIG_BATEAR_MQTT_BROKER_URL` | MQTT broker URI, e.g. `mqtt://ha.local:1883` |
| `CONFIG_BATEAR_MQTT_USER` | MQTT username (overridden by NVS) |
| `CONFIG_BATEAR_MQTT_PASS` | MQTT password (overridden by NVS) |
| `CONFIG_BATEAR_GW_DEVICE_ID` | Gateway ID for MQTT topics (overridden by NVS) |
| `CONFIG_BATEAR_WIRED_DEVICE_ID` | Wired detector ID for MQTT topics (overridden by NVS) |
| `CONFIG_BATEAR_ETH_STATIC_IP` | Static IP address (empty = DHCP). (overridden by NVS) |
| `CONFIG_BATEAR_ETH_GATEWAY` | Default gateway for static IP. (overridden by NVS) |
| `CONFIG_BATEAR_ETH_NETMASK` | Subnet mask (default 255.255.255.0). (overridden by NVS) |
| `CONFIG_BATEAR_ETH_DNS` | DNS server (empty = use gateway). (overridden by NVS) |
| `CONFIG_BATEAR_HTTP_PORT` | REST API port (wired detector only, default 8080) |
| `CONFIG_BATEAR_HTTP_AUTH_TOKEN` | Bearer token for POST endpoints (empty = no auth). (overridden by NVS) |
| `CONFIG_BATEAR_TELEMETRY_HEARTBEAT_MIN` | LoRa detector only, 1–60. Silent-period telemetry interval in minutes (default 30). Jittered ±10% in firmware. |
| `CONFIG_BATEAR_TF_PREROLL_SEC` | Wired Detector only. Pre-roll seconds kept in PSRAM and flushed on trigger (default 5). Recording is always compiled in for the Wired Detector role and runtime-disabled if no SD card is present. |
| `CONFIG_BATEAR_TF_POSTROLL_SEC` | Seconds to keep recording after `DRONE_EVENT_CLEAR` (default 10). |
| `CONFIG_BATEAR_TF_MAX_MB` | FIFO rotation cap for total recordings size (default 1024 MiB). |
| `CONFIG_BATEAR_TF_RECORD_ALWAYS` | Always-on debug recording in 60 s rotating segments (default off). |
| `CONFIG_BATEAR_TF_MANUAL_ENABLE` | Enable BOOT (GPIO 0) push-to-talk manual capture (default on with TF). |
| `CONFIG_BATEAR_TF_MANUAL_SEC` | Safety-net auto-stop for stuck button (default 30 s). |
| `CONFIG_BATEAR_TF_NTP_SERVER` | NTP server for filename timestamps (default `pool.ntp.org`, overridden by NVS `wired_cfg`→`ntp_server`). |

## Project Structure

```
batear/
├── CMakeLists.txt
├── sdkconfig.defaults
├── sdkconfig.detector
├── sdkconfig.gateway
├── sdkconfig.wired_detector
├── main/
│   ├── CMakeLists.txt          # conditional compile by role
│   ├── Kconfig.projbuild       # role / device ID / network / debug config
│   ├── main.cpp                # entry point (role switch)
│   ├── pin_config.h            # board-specific GPIO + hardware traits
│   ├── drone_detector.h        # shared DroneEvent_t + queue
│   ├── lora_crypto.h           # AES-128-GCM packet protocol (PSA API)
│   ├── EspIdfHal.cpp/.h        # RadioLib HAL for ESP-IDF
│   ├── config_console.c/.h     # serial console (show/set/reboot)
│   ├── audio_processor.c/.h    # [detector/wired] ESP-DSP FFT + PSD
│   ├── harmonic_detector.c/.h  # [detector/wired] alarm hysteresis, f0 for reports (host test: test/host/test_harmonic_detector.c)
│   ├── spectrum_net.c/.h       # [detector/wired] drone detection network (plain C, host-testable)
│   ├── spectrum_model.h        # [detector/wired] network weights, generated by training/train_spectrum_net.py; do not edit
│   ├── audio_task.c/.h         # [detector/wired] I2S mic + detection state machine
│   ├── battery.c/.h            # [detector] VBAT ADC + divider gating
│   ├── node_caps.c/.h          # [node]     runtime capabilities (mic / rx / bridge)
│   ├── lora_radio.cpp/.h       # [node]     owns the SX1262: TX own events (heartbeat jittered), RX → node_rx
│   ├── eth_mqtt_task.cpp/.h    # [wired]    W5500 Ethernet + MQTT + HA Discovery
│   ├── http_api.cpp/.h         # [wired]    REST API + OTA (GET info/status/recordings, POST ota/config/reboot, DELETE recordings); its task stack is checked by test/host/check_stack.py in CI
│   ├── tf_recorder.c/.h        # [wired]    microSD WAV capture (ALARM auto + BOOT push-to-talk manual + always-on)
│   ├── support_log.c/.h        # [wired]    recent log kept in PSRAM across restarts, for GET /api/support (host test: test/host/test_support_log.c)
│   ├── manual_capture.c/.h     # [wired]    BOOT (GPIO 0) push-to-talk handler
│   ├── ntp_time.c/.h           # [wired]    SNTP for recording filename timestamps
│   ├── node_rx.cpp/.h          # [node]     decrypt + replay check + OLED + LED → MQTT
│   ├── mesh.c/.h               # [node]     relay: dedup ring, slotted backoff, suppression, hourly budget (host test: test/host/test_mesh.c)
│   ├── mqtt_task.cpp/.h        # [gateway]  WiFi + MQTT + HA Discovery
│   ├── oled.c/.h               # [gateway]  SSD1306 128x64 driver
│   └── idf_component.yml       # RadioLib + ESP-DSP + W5500 dependencies
```

## Pin Map (pin_config.h, Heltec V3 / V4)

| Function | GPIO | Notes |
|---|---|---|
| I2S BCLK | 4 | ICS-43434 SCK (detector only) |
| I2S WS | 5 | ICS-43434 LRCLK |
| I2S DIN | 6 | ICS-43434 SD |
| LoRa SCK | 9 | SX1262, on-board |
| LoRa MOSI | 10 | on-board |
| LoRa MISO | 11 | on-board |
| LoRa CS | 8 | SX1262 NSS |
| LoRa RST | 12 | |
| LoRa BUSY | 13 | |
| LoRa DIO1 | 14 | |
| OLED SDA | 17 | gateway only |
| OLED SCL | 18 | gateway only |
| OLED RST | 21 | gateway only |
| LED | 35 | gateway only |
| Vext | 36 | 3.3V power control (active low) |
| VBAT ADC | 1 | detector only, ADC1_CH0, read through ~4.9× divider |
| VBAT ADC Ctrl | 37 | detector only, active low to enable the divider |

## Pin Map (pin_config.h, LILYGO T-ETH-Lite S3)

| Function | GPIO | Notes |
|---|---|---|
| I2S BCLK | 38 | ICS-43434 SCK (extension header) |
| I2S WS | 39 | ICS-43434 LRCLK |
| I2S DIN | 40 | ICS-43434 SD |
| ETH SCLK | 10 | W5500, on-board |
| ETH MOSI | 12 | on-board |
| ETH MISO | 11 | on-board |
| ETH CS | 9 | W5500 chip select |
| ETH INT | 13 | W5500 interrupt |
| ETH RST | 14 | W5500 reset |
| SD MOSI | 6 | on-board microSD slot, SDSPI on SPI3_HOST (TF recorder); W5500 owns SPI2_HOST |
| SD MISO | 5 | on-board |
| SD SCK  | 7 | on-board |
| SD CS   | 42 | on-board (SD's D3 in 4-bit nomenclature) |
| BOOT button | 0 | strap pin, configured input-only AFTER Ethernet is up so `idf.py flash` is unaffected. Push-to-talk: hold to record, release to stop. |

## Calibration

When alarm is active, serial prints:
`cal: f0=XXX.X Hz score=X.XX rms=X.XXXXX`

Tune detection in `harmonic_detector.h` (`HD_SCORE_ON/OFF`, `HD_CLEAR_FRAMES`) and `audio_task.c` (`RMS_MIN`). `whiten()` in `spectrum_net.c`
must match `spectrum()` in `training/train_spectrum_net.py`; retrain after changing either.
Enable `BATEAR_AUDIO_PERF_LOG` in menuconfig for per-frame DSP timing.

## Telemetry & LoRa protocol

The detector transmits AES-128-GCM encrypted packets to the gateway on three triggers:

| Event type | Byte | Trigger |
|---|---|---|
| `CLEAR` | `0x00` | audio state machine ALARM → SAFE transition |
| `ALARM` | `0x01` | audio state machine SAFE → ALARM transition |
| `TELEMETRY` | `0x02` | silent-period heartbeat (`BATEAR_TELEMETRY_HEARTBEAT_MIN`, ±10% jitter) |

Every packet carries the same telemetry fields (battery voltage, firmware version, uptime, free heap, cumulative TX failure counter, flags) so alarm/clear events piggyback diagnostics without extra airtime.

Wire format (frame v2, firmware v3.0+) is 38 bytes: `[6B header: ver|ttl, orig_id, boot_id, seq][16B ciphertext][16B GCM tag]`. The GCM IV is built from `(orig_id, boot_id, seq)` and the header (minus TTL) is authenticated as AAD. `boot_id` is persisted in NVS and bumped every boot. See `main/lora_crypto.h` and `docs/protocol.md`. **Not backward compatible** with the pre-3.0 36-byte frame — detectors and gateways must be upgraded together.

Alarm/clear events get **one local retry** with a 150–300 ms randomised backoff if `SX1262->transmit()` reports a local error. Heartbeats are fire-and-forget (the next interval refreshes the same snapshot). There is **no ACK** — the gateway accepts a packet only if its `(boot_id, seq)` is newer than the last one from that detector, which dedups retries and rejects replays.

## TF Card Recording (Wired Detector)

microSD audio capture on the LILYGO T-ETH-Lite S3. Always compiled in for the Wired Detector role. If no card is inserted, the recorder marks itself unmounted at boot and the whole pipeline quietly no-ops — detector, MQTT, HTTP API are all unaffected.

### Triggers

| Trigger | Filename suffix | Duration |
|---|---|---|
| `DRONE_EVENT_ALARM` | `_alarm.wav` | until `DRONE_EVENT_CLEAR` + `BATEAR_TF_POSTROLL_SEC` |
| BOOT button held (push-to-talk) | `_manual.wav` | release OR `BATEAR_TF_MANUAL_SEC` safety timeout |
| Always-on (`BATEAR_TF_RECORD_ALWAYS=y`) | `_always.wav` | 60 s rotating segments |

All paths flush a `BATEAR_TF_PREROLL_SEC` PSRAM ring into the file head so audio just before the trigger is captured.

### Files

`/sdcard/rec/<wired_id>/<YYYYMMDD-HHMMSS>_<seq>_<suffix>.wav` — 16-bit signed mono PCM @ 16 kHz. Pre-NTP boots use `bootNNNNNNNNN` instead of the wall-clock timestamp.

### Pipeline

`AudioTask` (Core 1) downsamples each 2048-sample 32-bit I2S frame to int16 and pushes it into an `xRingbuffer`. `TfWriterTask` (Core 0, low priority) drains the ring into the PSRAM pre-roll and into the open WAV file, never blocking audio. WAV `data_size` is rewritten and `fsync()`'d every ~10 s and at close so a power loss / yanked-card leaves a parseable file at the previous 10 s boundary.

### Hot-plug failure handling

`tf_recorder.c` watches every SDSPI syscall for `EIO`/`ENODEV`/`ENXIO`. The first such error after a successful mount flips `s_mounted` to false and closes any open WAV — every subsequent SD path becomes a silent no-op (no diskio retry storm in the log). Detector / MQTT / HTTP keep running; recordings endpoints return `503`. Recovery requires reboot.

If the ICS-43434 mic itself latches up after the 3.3 V transient of a card yank (rare but possible), `audio_task.c` retries `i2s_channel_disable/enable` once after 30 s of silence, then leaves it alone — the mic recovers on its own in 1–3 minutes.

### REST endpoints (added to existing API on `CONFIG_BATEAR_HTTP_PORT`)

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/recordings` | JSON list `[{name,size,mtime},…]` |
| `GET` | `/api/recordings/storage` | mounted/recording flags, used/free MiB, file count, drops, last file |
| `GET` | `/api/recordings/<file>` | stream WAV (`audio/wav`, chunked) |
| `DELETE` | `/api/recordings/<file>` | unlink (Bearer auth required) |

`<file>` whitelist: `[A-Za-z0-9_.-]+`, no leading dot, no `..`. Returns `503` if the SD card isn't mounted, `400` on a bad name, `404` if missing.

### HA Discovery sensors (added to existing `binary_sensor.batear_<id>_drone`)

`tf_used_mb`, `tf_free_mb`, `last_recording` — all diagnostic, fed from JSON keys on `batear/nodes/<id>/status` (already published on every alarm/clear event).

## Release Tagging

Tags MUST be **annotated** (`git tag -a`), never lightweight. Format: `v<MAJOR>.<MINOR>.<PATCH>`.

### Tag annotation format

```
v1.3.2: Short summary under 60 chars

Bug fixes:
- Fix I2S read tight loop that could spin-lock Core 1

Hardware:
- Add Heltec WiFi LoRa 32 V4 as supported board

CI:
- Parallelize detector and gateway builds
```

- Title line: `v<VERSION>: <summary>`
- Group changes under: `Bug fixes`, `Features`, `Hardware`, `CI`, `Docs`, `Breaking changes` (omit empty categories)
- Each bullet starts with a verb: Fix, Add, Remove, Update, Refactor
- Cover ALL non-merge commits since previous tag: `git log --oneline --no-merges <prev_tag>..HEAD`

### Semver

| Bump | When |
|------|------|
| PATCH | Bug fixes, docs, CI — no new features |
| MINOR | New features, new board support, new config options |
| MAJOR | Breaking changes (protocol, packet format, NVS schema) |

### CI integration

`.github/workflows/esp-idf-build.yml` reacts to tags:

- **`v*` tag push** → build → GitHub Release with tag annotation as body, marked `latest`
- **`main` push** → build → update `firmware-latest` pre-release

Tag on `main` or on a branch **after** merging, so `firmware-latest` and the versioned release stay in sync.

### Checklist

```bash
git tag -l 'v*' --sort=-v:refname | head -1        # previous tag
git log --oneline --no-merges <prev_tag>..HEAD      # changes to document
git tag -a v<X.Y.Z> -m "<annotation>"               # create
git tag -l -n99 v<X.Y.Z>                            # verify
git push origin v<X.Y.Z>                            # push
```
