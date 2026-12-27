# Contributing

## Current Status

**Batear is functioning as a flashable baseline and has been successfully tested against prerecorded drone audio.** We need real-world testing! Acoustic drone detection in real environments depends heavily on distance, wind, background noise, and drone type.

## Areas We Need Help

If you have a micro drone, a soldering iron, and some free time, we would love your help:

- Real-world threshold calibration per drone type
- Noise filtering improvements
- Real-world mesh testing (relay placement, multi-gateway setups)
- Battery/solar power optimizations

## Getting Started

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Submit a pull request

See the [Build & Flash](https://docs.batear.io/build-flash/) guide to set up your development environment.

## Share Recordings

The detector learns from recordings, so new places and drone models make it better. Drones help most, and so do everyday sounds that could fool it: traffic, sirens, tools, wind.

**[Share a recording](https://www.batear.io/upload/)**. A phone recording is fine, and you need no account. We listen to every recording before it is published.

## Dataset

All published recordings are in **[batear-io/drone-audio](https://huggingface.co/datasets/batear-io/drone-audio)** on Hugging Face. You can play them in the browser or [download everything as a zip](https://huggingface.co/datasets/batear-io/drone-audio/resolve/main/drone-audio.zip). To train the detector on them, see [Calibration](calibration.md#retraining).
