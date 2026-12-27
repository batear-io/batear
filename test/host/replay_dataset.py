#!/usr/bin/env python3
"""Replay the dataset's recordings through main/harmonic_detector.c.

    pip install numpy soundfile soxr huggingface_hub
    hf download batear-io/drone-audio --repo-type dataset --local-dir drone-audio --exclude "*.zip"
    python test/host/replay_dataset.py drone-audio [--on 0.5 --off -0.5]

Prints, per folder, how long the alarm was active and how many alarms were
raised. The start-up learning period is off because many clips are shorter.
The model was trained on these recordings, so this checks the C code
and thresholds, not accuracy: for that see training/train_detector.py.
Labels are per folder and imperfect: "drone" folders contain silence,
and some ambient/rural/20260428 clips contain an audible drone.
"""
import argparse
import collections
import ctypes
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
import soxr

ROOT = Path(__file__).resolve().parents[2]
RATE, N = 16000, 2048
RMS_MIN = 0.0004  # audio_task.c


class Detector(ctypes.Structure):
    _fields_ = [("history", ctypes.c_float * 23 * 24), ("frames", ctypes.c_int), ("next", ctypes.c_int),
                ("score", ctypes.c_float), ("f0_hz", ctypes.c_float),
                ("below_frames", ctypes.c_int), ("alarm", ctypes.c_bool)]


def build(tmp, on=None, off=None, warmup=False):
    lib = Path(tmp) / "hd.so"
    flags = [f"-DHD_SCORE_{k}=({float(v)}f)" for k, v in (("ON", on), ("OFF", off)) if v is not None]
    subprocess.check_call(["cc", "-std=c11", "-O2", "-shared", "-fPIC", *([] if warmup else ["-DHD_WARMUP_FRAMES=0"]), *flags,
                           str(ROOT / "main/harmonic_detector.c"), "-o", str(lib), "-lm"])
    dll = ctypes.CDLL(str(lib))
    dll.harmonic_detector_process.argtypes = [ctypes.POINTER(Detector), ctypes.c_void_p, ctypes.c_bool]
    return dll


def spectra(path):
    """Power spectrum and RMS of each frame, as audio_task.c computes them."""
    x, sr = sf.read(path, dtype="float32", always_2d=True)
    x = x.mean(axis=1)
    if sr != RATE:
        x = soxr.resample(x, sr, RATE)
    x = x[: len(x) // N * N].reshape(-1, N) * np.hanning(N).astype("f4")
    psd = (np.abs(np.fft.rfft(x, axis=1)) ** 2).astype("f4")
    return psd, np.sqrt((x ** 2).mean(axis=1))


def replay(dll, path):
    psd, rms = spectra(path)
    det, active, alarms = Detector(), 0, 0
    for p, r in zip(psd, rms):
        alarms += dll.harmonic_detector_process(ctypes.byref(det), p.ctypes.data, bool(r < RMS_MIN)) == 1
        active += det.alarm
    return len(psd), active, alarms


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dataset", type=Path)
    ap.add_argument("--on", type=float)
    ap.add_argument("--off", type=float)
    args = ap.parse_args()

    base = args.dataset / "field-tests"
    if not base.exists():   # any folder of recordings
        base = args.dataset
    rows = collections.defaultdict(list)
    with tempfile.TemporaryDirectory() as tmp:
        dll = build(tmp, args.on, args.off)
        for f in sorted(base.rglob("*")):
            if f.suffix.lower() == ".wav":
                rows[str(f.parent.relative_to(base))].append(replay(dll, f))
    print(f"{'folder':32s} {'files':>5s} {'min':>6s} {'active':>7s} {'files w/ alarm':>14s} {'alarms':>6s}")
    for k, v in rows.items():
        frames, active, alarms = (sum(c) for c in zip(*v))
        print(f"{k:32s} {len(v):5d} {frames * N / RATE / 60:6.1f} {100 * active / frames:6.1f}% "
              f"{sum(r[2] > 0 for r in v):14d} {alarms:6d}")


if __name__ == "__main__":
    main()
