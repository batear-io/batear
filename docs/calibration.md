# Calibration

When an alarm is active, serial output prints:

```
cal: f0=XXX.X Hz score=X.XX rms=X.XXXXX
```

Record these values with and without a drone present (or play rotor audio through a speaker).

## Tuning Parameters

Key parameters in `main/harmonic_detector.h` and `main/audio_task.c`:

| Symbol | Default | File | Description |
|:---|:---|:---|:---|
| `HD_FFT_SIZE` | `2048` | `harmonic_detector.h` | FFT size (samples per frame, 128 ms) |
| `HD_SCORE_ON` | `0.5` | `harmonic_detector.h` | Score that triggers the alarm. Raise it for fewer false alarms and shorter range |
| `HD_SCORE_OFF` | `-0.5` | `harmonic_detector.h` | Score below which the alarm clears. Keep it above your site's background score or the alarm will not clear |
| `HD_CLEAR_FRAMES` | `8` | `harmonic_detector.h` | Consecutive frames below `HD_SCORE_OFF` to clear (~1 s) |
| `RMS_MIN` | `0.0004` | `audio_task.c` | Minimum windowed RMS — quieter frames count as silence |

To see background scores without an alarm, enable `BATEAR_AUDIO_DEBUG_LOG` and watch `score`.

## Replaying Recordings

`test/host/replay_dataset.py` runs the same C code over [our recordings](https://huggingface.co/datasets/batear-io/drone-audio) on your computer. Use `--on` / `--off` to try thresholds before flashing. CI replays a fixed set of recordings the same way (`test/host/detection_regression.py`) and fails if fewer drones are found or more false alarms are raised.

## Retraining

`training/train_spectrum_net.py` trains the network. With `--hold` it leaves out one source of recordings and tests on it; with `--write` it regenerates `main/spectrum_model.h`. Add recordings of sounds that cause false alarms at your site under `field-tests/ambient/` in the dataset, then retrain. See `training/README.md`.

!!! tip
    Enable `BATEAR_AUDIO_PERF_LOG` in menuconfig for per-frame DSP timing.
