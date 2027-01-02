# Detection Algorithm

## Acoustic Signature

Batear reads audio from an ICS-43434 I2S MEMS microphone at **16 kHz** and runs a **2048-point FFT** (via ESP-DSP SIMD-accelerated routines) to produce a power spectral density (PSD) with **7.8 Hz/bin** resolution.

Multi-rotor drones produce a characteristic acoustic signature: a **fundamental frequency** (f₀, tied to motor/propeller RPM) plus a ladder of **harmonics at 2×f₀, 3×f₀, 4×f₀…**. The fundamental is often *not* the strongest line, so Batear looks at the whole spectrum instead of a single peak.

## Detection Pipeline

### Background Removal

The logarithm of the spectrum is taken and each line is compared with the average of the lines around it (±250 Hz). Loudness, wind rumble and the microphone's own colour drop out; narrow tones remain.

### Neural Network

A small convolutional network (about 65,000 weights, 8 bits each) reads the 800 lines from 62.5 Hz to 6.3 kHz directly. For every 128 ms frame it looks for patterns across the frequencies, together with the two frames before. A second stage follows how these patterns develop over the last 5 s and gives a score from −6 to +6. Nothing is learned on the device, so it is ready about 5 s after power-on.

It is trained on [our recordings](https://huggingface.co/datasets/batear-io/drone-audio) and [public recordings](https://github.com/batear-io/batear/tree/main/training#data-and-licences) of drones, streets and everyday sounds. See [Calibration](calibration.md#retraining) to retrain it.

### Hysteresis

The score is averaged over ~2 s. The alarm is raised at +0.5 and cleared after ~1 s below −0.5.

### Known Limits

Some engines, traffic and other machines can still trigger an alarm. Range depends on the drone and the surroundings. On recordings and places the network was not trained on (DJI Mavic 3 at 10 and 20 m, and an FPV drone; other recordings of such drones are in the training data), 75 % of the 10-second pieces raised the alarm, and 2.8 % of the pieces with other sounds did. The alarm threshold was chosen with the same recordings, so expect somewhat less in practice.

Aeroplanes and helicopters can still cause false alarms. In tests of v3.8.0, on recordings the network was not trained on, the alarm was raised on about 17 % of the 10-second pieces with jets near [an airport](https://zenodo.org/records/8371595), 14 % with turboprops and 8 % with small piston aeroplanes, and on 6 % of other aeroplane and 21 % of helicopter pieces from 47 Freesound recordings. Expect this near an airport or a flight path.

Drones that are heard only briefly are often missed: in the same kind of test, about half of those heard for 6 s and a third of those heard for 3 s raised the alarm. Models unlike those in the training data may be missed at any distance.

The [Batear mini page on Hugging Face](https://huggingface.co/batear-io/batear-mini) compares the network with other public models and has a version for computers.

### ESP-DSP Accelerated

The ESP32-S3's SIMD instructions accelerate the FFT. Audio is read continuously in 128 ms frames; on a Heltec V3 the FFT takes about 3 ms of each frame and the network about 36 ms. Enable `BATEAR_AUDIO_PERF_LOG` to check.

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
