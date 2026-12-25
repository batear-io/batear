# Detection Algorithm

## FFT Harmonic Signature

Batear reads audio from an ICS-43434 I2S MEMS microphone at **16 kHz** and runs a **2048-point FFT** (via ESP-DSP SIMD-accelerated routines) to produce a power spectral density (PSD) with **7.8 Hz/bin** resolution.

Multi-rotor drones produce a characteristic acoustic signature: a **fundamental frequency** (f₀, tied to motor/propeller RPM) plus a ladder of **harmonics at 2×f₀, 3×f₀, 4×f₀…**. The fundamental is often *not* the strongest line, so Batear scores the whole ladder instead of a single peak.

## Detection Pipeline

### Background Removal

The spectrum is converted to dB and the local average (~400 Hz wide) is subtracted. Wind rumble and other broadband noise drop out; narrow tones remain.

### Harmonic Comb Score

For each candidate f₀ (150–900 Hz), the detector averages the level at the first 8 harmonics and subtracts the level halfway between them. The best candidate's result, in dB, is the frame score. Each harmonic is capped so that one loud tone can't trigger an alarm on its own.

### Smoothing and Hysteresis

The score is smoothed over ~1.5 s. The alarm is raised at 7.0 dB and cleared after ~1 s below 6.3 dB. Quiet background sits around 5 dB.

### ESP-DSP Accelerated

The ESP32-S3's SIMD instructions accelerate the FFT. Audio is read continuously in 128 ms frames; enable `BATEAR_AUDIO_PERF_LOG` to check the per-frame DSP time.

## Alert Transmission

When a drone signature is confirmed, the detector sends an alert. The path depends on the deployment model:

- **LoRa Detector** — An **AES-128-GCM encrypted** alert is transmitted over LoRa. Any gateway in range receives it directly; relays forward it to gateways further away (up to 3 hops). See the [LoRa Protocol](protocol.md) page for the frame format and mesh relay.
- **Wired Detector** — The `DroneEvent_t` is published directly as JSON to the MQTT broker over Ethernet. No encryption overhead is needed since the network is wired.

## Gateway → Home Assistant

A gateway drops copies of packets it already accepted (heard directly and via a relay), decrypts the rest, checks they're newer than the last packet from that detector, and pushes a `MqttEvent_t` into a FreeRTOS queue. On a separate core, MqttTask publishes it to `batear/det/<XX>/status` (telemetry) and, for alarm/clear, `batear/det/<XX>/state`.

These topics don't depend on which gateway heard the packet, so several gateways can run side by side: Home Assistant sees one device per detector, and a gateway never overwrites a newer state with an event it heard late. See [Configuration → MQTT Topics](configuration.md#mqtt-topics).

## Wired Detector → Home Assistant

The wired detector's EthMqttTask receives `DroneEvent_t` items directly from AudioTask via a FreeRTOS queue and publishes them as JSON over MQTT. No gateway is needed — the detector connects directly to the MQTT broker over Ethernet (optionally via PoE for single-cable deployment). The network interface supports both DHCP (default) and static IP — see [Configuration](configuration.md#wired-detector-config) for setup.

The wired detector also exposes a **REST API** on port 8080 for remote management: device info, detection status, NVS configuration updates, and **OTA firmware updates** — upload a new binary via `POST /api/ota` and the device reboots with automatic rollback protection. See the [REST API reference](api.md) for endpoint reference.

Home Assistant discovers both device types automatically via MQTT Discovery — no manual YAML needed. See [Configuration → MQTT / Home Assistant](configuration.md#mqtt-home-assistant-integration) for topics, payloads, and setup.
