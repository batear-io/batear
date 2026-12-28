# Detection Algorithm

## Acoustic Signature

Batear reads audio from an ICS-43434 I2S MEMS microphone at **16 kHz** and runs a **2048-point FFT** (via ESP-DSP SIMD-accelerated routines) to produce a power spectral density (PSD) with **7.8 Hz/bin** resolution.

Multi-rotor drones produce a characteristic acoustic signature: a **fundamental frequency** (f₀, tied to motor/propeller RPM) plus a ladder of **harmonics at 2×f₀, 3×f₀, 4×f₀…**. The fundamental is often *not* the strongest line, so Batear looks at persistent tones across the whole spectrum instead of a single peak.

## Detection Pipeline

### Background Removal

The spectrum is converted to dB and the local average (~400 Hz wide) is subtracted. Wind rumble and other broadband noise drop out; narrow tones remain.

### Steady Background

Tones that never change (fans, transformers, electrical interference) are learned and subtracted. For the first 30 s after power-on the detector only learns and never alarms; after that it adapts over about a minute. A machine sits in the same FFT bin all the time, while the pitch of rotors wanders, so only the level that a bin holds most of the time is subtracted. Learning slows down during an alarm so that a drone in flight is not learned away. A loud machine that starts nearby can still raise an alarm, which clears by itself within about 5 minutes. A drone that is already hovering at power-on, or a faint and very steady one, can be learned too.

### Persistent Tones

Only tones that stay within one FFT bin for three frames in a row are kept. The strongest one in each of 16 frequency bands (100 Hz – 7.2 kHz) is averaged over ~3 s, together with how many such tones there are and how well they fit one harmonic series. Rotors hold their tones; voices, animals and knocks mostly don't.

### Classifier

A very small neural network (23 inputs, 96 hidden units, ~2,400 weights) turns these values into a score from −6 to +6. It is trained on [our recordings](https://huggingface.co/datasets/batear-io/drone-audio) and [public recordings](https://github.com/batear-io/batear/tree/main/training#data-and-licences) of drones, streets and everyday sounds. See [Calibration](calibration.md#retraining) to retrain it.

### Hysteresis

The score is smoothed over ~1 s. The alarm is raised at +0.5 and cleared after ~1 s below −0.5.

### Known Limits

Steady machines (vacuum cleaners, engines, chainsaws), loud insects and some steady pure tones can still trigger an alarm. Range depends on the drone and the surroundings. In replayed recordings that the network was not trained on, a quiet DJI Flip was mostly found up to 20–30 m in a quiet place but only up to about 10 m next to a road, and a Mini 4 Pro or Mavic Pro was mostly found within 80 m and missed beyond. It is less reliable in new places: on DJI Mavic 3 recordings from a site it had never heard, 38 % of the 10-second pieces raised the alarm at 10 m and 14 % at 20 m. Models unlike those in the training data may be missed at any distance.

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
