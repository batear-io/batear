# Calibration

When an alarm is active, serial output prints:

```
cal: f0=XXX.X Hz score=X.X score_ema=X.X rms=X.XXXXX
```

Record these values with and without a drone present (or play rotor audio through a speaker).

## Tuning Parameters

Key parameters in `main/harmonic_detector.h`, `main/harmonic_detector.c` and `main/audio_task.c`:

| Symbol | Default | File | Description |
|:---|:---|:---|:---|
| `HD_FFT_SIZE` | `2048` | `harmonic_detector.h` | FFT size (samples per frame, 128 ms) |
| `HD_SCORE_ON` | `7.0` | `harmonic_detector.h` | Smoothed score (dB) that triggers the alarm |
| `HD_SCORE_OFF` | `6.3` | `harmonic_detector.h` | Smoothed score (dB) below which the alarm clears. Keep it above your site's background score or the alarm will not clear |
| `HD_EMA_ALPHA` | `0.0818` | `harmonic_detector.h` | Smoothing factor per frame (~1.5 s time constant) |
| `HD_CLEAR_FRAMES` | `8` | `harmonic_detector.h` | Consecutive frames below `HD_SCORE_OFF` to clear (~1 s) |
| `F0_MIN_HZ` / `F0_MAX_HZ` | `150` / `900` | `harmonic_detector.c` | Fundamental search range (Hz); 8×f₀ must stay below Nyquist |
| `N_HARM` | `8` | `harmonic_detector.c` | Number of harmonics in the comb |
| `RMS_MIN` | `0.0004` | `audio_task.c` | Minimum windowed RMS — quieter frames score 0 |

To see background scores without an alarm, enable `BATEAR_AUDIO_DEBUG_LOG` and watch `score_ema`.

## Replaying Recordings

`test/host/replay_dataset.py` runs the same C code over [batear-datasets](https://github.com/batear-io/batear-datasets) on your computer. Use `--on` / `--off` to try thresholds before flashing.

!!! tip
    Enable `BATEAR_AUDIO_PERF_LOG` in menuconfig for per-frame DSP timing.
