#!/usr/bin/env python3
"""Fail when the detector finds fewer drones or raises more false alarms.

    pip install numpy soundfile soxr
    python test/host/detection_regression.py <cache folder>

Downloads the recordings in detection_clips.csv from the Batear dataset and plays
each one through main/harmonic_detector.c with the firmware's settings, after
45 s of rural background, as on a device that has been running for a while.

The limits sit just below what the current model reaches. The model was trained on some of
these recordings, so this catches regressions and does not measure accuracy.
After a deliberate trade-off or a better model, update LIMITS in the same PR.
"""
import collections
import csv
import ctypes
import sys
import tempfile
import urllib.parse
import urllib.request
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

from replay_dataset import RMS_MIN, Detector, build, spectra

DATASET = "https://huggingface.co/datasets/batear-io/drone-audio/resolve/59b2342c9cecd5ffd03e7ca5f19b5cad0706a8da/"
LEAD_IN_FRAMES = 352  # 45 s

# group: (files with an alarm, % of time in alarm). Minimum for drones, maximum for background.
# Most FPV 5in recordings last only 3 to 11 s, hardly longer than the 5 s the network looks at.
DRONES = {"DJI <80 m": (13, 60), "FPV 4in": (6, 85), "FPV 5in": (7, 28), "FPV 7in": (8, 85)}
BACKGROUND = {"fireworks": (0, 0), "rural": (0, 0), "balcony": (1, 1)}


def fetch(cache, path):
    out = cache / path
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        part = out.with_suffix(".part")
        with urllib.request.urlopen(DATASET + urllib.parse.quote(path), timeout=60) as r:
            part.write_bytes(r.read())
        part.rename(out)


def run(job):
    lib, lead_in, path = job
    process = ctypes.CDLL(lib).harmonic_detector_process
    process.argtypes = [ctypes.POINTER(Detector), ctypes.c_void_p, ctypes.c_bool]
    det = Detector()
    for psd, rms in zip(*(a[:LEAD_IN_FRAMES] for a in spectra(lead_in))):
        process(ctypes.byref(det), psd.ctypes.data, bool(rms < RMS_MIN))
    active = 0
    frames = list(zip(*spectra(path)))
    for psd, rms in frames:
        process(ctypes.byref(det), psd.ctypes.data, bool(rms < RMS_MIN))
        active += det.alarm
    return active / len(frames)


def main():
    cache = Path(sys.argv[1])
    clips = list(csv.DictReader(open(Path(__file__).with_name("detection_clips.csv"))))
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda c: fetch(cache, c["path"]), clips))
    lead_in = cache / next(c["path"] for c in clips if c["group"] == "lead-in")
    clips = [c for c in clips if c["group"] != "lead-in"]

    with tempfile.TemporaryDirectory() as tmp:
        build(tmp)
        # Processes, not threads: the detector keeps its state in static buffers.
        with ProcessPoolExecutor() as pool:
            active = list(pool.map(run, [(f"{tmp}/hd.so", lead_in, cache / c["path"]) for c in clips]))
    groups = collections.defaultdict(list)
    for clip, share in zip(clips, active):
        groups[clip["group"]].append(share)

    failed = False
    print("| Recordings | Files | With alarm | Limit | Time in alarm | Limit | |")
    print("|---|--:|--:|--:|--:|--:|---|")
    for limits, sign in ((DRONES, "≥"), (BACKGROUND, "≤")):
        for name, (files, share) in limits.items():
            shares = groups[name]
            n, pct = sum(s > 0 for s in shares), 100 * sum(shares) / len(shares)
            ok = (n >= files and pct >= share) if sign == "≥" else (n <= files and pct <= share)
            failed |= not ok
            print(f"| {name} | {len(shares)} | {n} | {sign} {files} | {pct:.1f}% | {sign} {share}% | {'ok' if ok else '**FAIL**'} |")
    return failed


if __name__ == "__main__":
    sys.exit(main())
