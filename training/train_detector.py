#!/usr/bin/env python3
"""Train the drone classifier and write main/drone_model.h.

    pip install -r training/requirements.txt
    python training/train_detector.py <batear-datasets> <ESC-50>          # cross-validate only
    python training/train_detector.py <batear-datasets> <ESC-50> --write  # also write the model

Drone audio comes from batear-datasets, other sounds from ESC-50. Only ESC-50
clips licensed CC0 or CC-BY are used for training (see its LICENSE file); the
CC-BY-NC and Sampling+ clips are only used for testing. Synthetic steady tones
(beeps, hum) are added as negatives because ESC-50 has almost none.

Cross-validation holds out whole recording sources (site, microphone, drone)
together with whole ESC-50 sound classes, so scores are for unseen conditions.
Results are pooled over several random splits of the classes.
features() must stay in step with main/harmonic_detector.c, except that the
firmware also learns and subtracts unmoving tones over minutes; that has little
effect on 10 s clips and is not modelled here (test/host/replay_dataset.py runs it).
"""
import argparse
import collections
import csv
import re
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import soundfile as sf
import soxr
from sklearn.neural_network import MLPClassifier

ROOT = Path(__file__).resolve().parents[1]
RATE, N, BINS = 16000, 2048, 1025
CHUNK = 10 * RATE
EDGES = [13, 17, 22, 29, 37, 49, 64, 83, 109, 142, 185, 242, 315, 412, 537, 706, 922]
WINDOW, LOGIT_ALPHA = 24, 0.16
SEEDS, HIDDEN, SPLITS = 3, 8, 5
RMS_MIN = 0.0004
# Recorded without photos, so labelled "no drone", but one was probably airborne.
UNSURE = {"072650", "072800", "072910", "073830", "073940", "074200"}


# --- features -------------------------------------------------------------

def spread(a):
    p = np.pad(a, ((0, 0), (1, 1)), mode="edge")
    return np.maximum(p[:, 1:-1], np.maximum(p[:, :-2], p[:, 2:]))


def running_mean(a):
    """Mean of the last WINDOW rows (fewer at the start)."""
    s = np.cumsum(np.vstack([np.zeros((1, a.shape[1])), a]), axis=0)
    end = np.arange(1, len(a) + 1)
    start = np.maximum(0, end - WINDOW)
    return (s[end] - s[start]) / (end - start)[:, None]


def features(x):
    """Per-frame inputs of the network, and the harmonic comb score."""
    x = x[: len(x) // N * N].reshape(-1, N) * np.hanning(N)
    db = 10 * np.log10(np.abs(np.fft.rfft(x, axis=1)) ** 2 + 1e-14)
    c = np.cumsum(np.pad(db, ((0, 0), (1, 0))), axis=1)
    k = np.arange(BINS)
    lo, hi = np.maximum(0, k - 25), np.minimum(BINS, k + 26)
    level = np.clip(db - (c[:, hi] - c[:, lo]) / (hi - lo), -6, 15)
    level[np.sqrt((x ** 2).mean(axis=1)) < RMS_MIN] = 0

    wide = spread(level)
    zero = np.zeros((1, BINS))
    lasting = np.minimum(level, np.minimum(np.vstack([zero, wide[:-1]]), np.vstack([zero, zero, wide[:-2]])[: len(wide)]))
    raw = np.column_stack([lasting[:, a:b].max(axis=1) for a, b in zip(EDGES, EDGES[1:])]
                          + [(lasting[:, 20:900] > 4).sum(axis=1) / 10])
    out = running_mean(raw)

    m, h = np.arange(39, 231)[:, None], np.arange(1, 9)
    gap = np.where(h < 8, 2 * h + 1, 2 * h - 1)
    comb = (wide[:, (m * h + 1) // 2] - wide[:, (m * gap + 2) // 4]).mean(axis=2).max(axis=1)
    return out.astype("f4"), comb.astype("f4")


# --- data -----------------------------------------------------------------

def read(path):
    x, sr = sf.read(path, dtype="float32", always_2d=True)
    x = x.mean(axis=1)
    return soxr.resample(x, sr, RATE) if sr != RATE else x


def load(job):
    kind, path, meta = job
    x = read(path)
    if kind == "esc":  # drop zero padding, then repeat to 10 s
        nz = np.flatnonzero(np.abs(x) > 1e-4)
        if len(nz) < 1600:
            return []
        return [dict(meta, x=features(np.resize(x[nz[0]: nz[-1] + 1], CHUNK)))]
    parts = [x[i: i + CHUNK] for i in range(0, len(x) - CHUNK // 2, CHUNK)]
    return [dict(meta, x=features(np.resize(p, CHUNK))) for p in parts] + [dict(meta, whole=True, x=features(x))]


def pure_tones(seed):
    """10 s of one to three steady or pulsing sines in coloured noise."""
    r = np.random.RandomState(seed)
    t = np.arange(CHUNK) / RATE
    f = np.exp(r.uniform(np.log(120), np.log(6500)))
    freq = np.maximum(np.fft.rfftfreq(CHUNK, 1 / RATE), 20)
    x = np.fft.irfft(np.fft.rfft(r.randn(CHUNK)) * freq ** -r.uniform(0, 0.9), CHUNK)
    x *= 0.01 / x.std()
    count = 1 if r.rand() < 0.6 else r.randint(2, 4)
    on = 1.0 if r.rand() < 0.7 else np.sin(2 * np.pi * r.uniform(0.5, 3) * t) > 0
    for i in range(count):
        g = f * (r.uniform(1.1, 3) if i else 1)
        if g < 7500:
            x = x + on * 0.01 * 10 ** (r.uniform(-15, 20) / 20) * np.sin(2 * np.pi * g * t + r.uniform(0, 6))
    return dict(kind="tone", group=f"tone{seed % 4}", x=features(x))


def jobs(dataset, esc):
    dist = {r["wav_file"]: r for r in csv.DictReader(open(dataset / "metadata/audio_drone_distance_20260428.csv"))}
    base = dataset / "field-tests"
    for f in sorted(base.rglob("*")):
        if f.suffix.lower() != ".wav":
            continue
        rel = str(f.relative_to(base))
        kind = "drone"
        if rel.startswith("ambient"):
            kind = "unsure" if "20260428" in rel and f.stem[-6:] in UNSURE else "ambient"
        fold, group = 2, "/".join(rel.split("/")[:2])
        if f.name in dist and kind == "drone":
            d = float(dist[f.name][rel.split("/")[1] + "_d3d_median_m"])
            group += " <80m" if d < 80 else " 80-160m" if d < 160 else " >450m"
            kind = "far" if d > 450 else kind
        if "FPV/4" in rel or "FPV/7" in rel or "fireworks" in rel:
            fold = 0
        elif "FPV/5" in rel or "bat-overlap" in rel or "rural/2023" in rel:
            fold = 1
        yield "field", f, dict(kind=kind, group=group, fold=[fold] * SPLITS, train=True)
    lic = dict(re.findall(r"^- \[(.+?)\.ogg\].*\[(.+?)\]\s*$", (esc / "LICENSE").read_text(), re.M))
    rows = list(csv.DictReader(open(esc / "meta/esc50.csv")))
    names = sorted({r["category"] for r in rows})
    order = [np.random.RandomState(s).permutation(len(names)) % 3 for s in range(SPLITS)]
    for r in rows:
        free = lic.get("-".join(r["filename"].split("-")[:3])) in ("CC0", "CC-BY")
        yield "esc", esc / "audio" / r["filename"], dict(
            kind="esc", group=r["category"], fold=[int(o[names.index(r["category"])]) for o in order], train=free)


# --- model ----------------------------------------------------------------

def fit(clips):
    groups = collections.Counter(c["group"] for c in clips)
    X, y, w = [], [], []
    for c in clips:
        f, comb = c["x"]
        f = f[WINDOW::4]
        drone = c["kind"] == "drone"
        if drone:  # folders are labelled, not moments: keep frames with an audible comb
            f = f[running_mean(comb[:, None])[WINDOW::4, 0] > 5.5]
        if len(f):
            X.append(f)
            y += [drone] * len(f)
            w += [(2 if c["kind"] == "ambient" else 1) / len(f) / groups[c["group"]]] * len(f)
    X, y, w = np.vstack(X), np.array(y), np.array(w)
    w[y] *= w[~y].sum() / w[y].sum()
    mu, sd = X.mean(axis=0), X.std(axis=0) + 1e-6
    pick = np.random.RandomState(0).choice(len(y), 40000, p=w / w.sum())
    nets = [MLPClassifier((HIDDEN,), alpha=3.0, max_iter=25, batch_size=256, random_state=s)
            .fit(((X - mu) / sd)[pick], y[pick]) for s in range(SEEDS)]
    # Average of the nets' logits, folded into one network on raw features.
    W1 = np.vstack([(n.coefs_[0] / sd[:, None]).T for n in nets])
    b1 = np.concatenate([n.intercepts_[0] - (mu / sd) @ n.coefs_[0] for n in nets])
    W2 = np.concatenate([n.coefs_[1][:, 0] for n in nets]) / SEEDS
    return W1, b1, W2, float(np.mean([n.intercepts_[1][0] for n in nets]))


def scores(model, f):
    W1, b1, W2, b2 = model
    z = np.clip(np.maximum(f @ W1.T + b1, 0) @ W2 + b2, -6, 6)
    out, s = np.empty(len(z)), -6.0
    for i, v in enumerate(z):
        s += LOGIT_ALPHA * (v - s)
        out[i] = s
    return out


def alarms(s, on, off, hold=8):
    active, n, below, total = False, 0, 0, 0
    for v in s:
        if not active and v >= on:
            active, below, n = True, 0, n + 1
        elif active:
            below = below + 1 if v < off else 0
            active = below < hold
        total += active
    return n, total / len(s)


def report(clips, on, off):
    part = [c for c in clips if not c.get("whole")]
    peak = {id(c): c["s"].max() for c in part}
    sel = lambda f: np.array([peak[id(c)] for c in part if f(c)])
    esc, drone, amb = (sel(lambda c, k=k: c["kind"] == k) for k in ("esc", "drone", "ambient"))
    print("\n10 s clips, held-out sources and sound classes\nESC-50 alarms | drone clips found | field ambient alarms | threshold")
    for fa in (0.156, 0.10, 0.05, 0.03, 0.01):
        t = np.quantile(esc, 1 - fa)
        print(f"{100 * fa:12.1f}% | {100 * (drone > t).mean():16.0f}% | {100 * (amb > t).mean():19.1f}% | {t:.2f}")
    print(f"\nat threshold {on}: ESC {100 * (esc >= on).mean():.1f}% "
          f"(non-training licence only: {100 * (sel(lambda c: c['kind'] == 'esc' and not c['train']) >= on).mean():.1f}%), "
          f"drone {100 * (drone >= on).mean():.0f}%, ambient {100 * (amb >= on).mean():.1f}%")
    by = collections.defaultdict(list)
    for c in part:
        if c["kind"] == "esc":
            by[c["group"]].append(peak[id(c)] >= on)
    print("most triggered:", ", ".join(f"{k} {100 * np.mean(v):.0f}%" for k, v in sorted(by.items(), key=lambda i: -np.mean(i[1]))[:12]))
    print("\nwhole recordings               files  with alarm  alarms/h  active  hours")
    by = collections.defaultdict(list)
    for c in clips:
        if c.get("whole"):
            by[c["kind"], c["group"]].append((*alarms(c["s"], on, off), len(c["s"]) * N / RATE / 3600))
    for (k, g), v in sorted(by.items()):
        h = sum(r[2] for r in v)
        print(f"{k:8s}{g:22s} {len(v) // SPLITS:5d} {sum(r[0] > 0 for r in v) / SPLITS:11.1f} {sum(r[0] for r in v) / h:9.1f} "
              f"{100 * sum(r[1] * r[2] for r in v) / h:6.1f}% {h / SPLITS:6.2f}")


def write(model, path):
    W1, b1, W2, b2 = model
    rows = lambda a: ",\n".join("    " + ", ".join(f"{v:.5g}f" if "." in f"{v:.5g}" or "e" in f"{v:.5g}" else f"{v:.5g}.f" for v in a[i: i + 8]) for i in range(0, len(a), 8))
    path.write_text(f"""/* Generated by training/train_detector.py — do not edit. */
#pragma once

#define DM_BANDS   {len(EDGES) - 1}
#define DM_INPUTS  {W1.shape[1]}
#define DM_HIDDEN  {W1.shape[0]}

/* FFT bin edges of the bands: band i is [i], [i + 1) */
static const short DM_EDGES[DM_BANDS + 1] = {{ {", ".join(map(str, EDGES))} }};

/* Hidden layer weights, one row of DM_INPUTS per hidden unit. */
static const float DM_W1[DM_HIDDEN * DM_INPUTS] = {{
{rows(W1.ravel())}
}};
static const float DM_B1[DM_HIDDEN] = {{
{rows(b1)}
}};
static const float DM_W2[DM_HIDDEN] = {{
{rows(W2)}
}};
static const float DM_B2 = {b2:.6f}f;
""")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dataset", type=Path)
    ap.add_argument("esc50", type=Path)
    ap.add_argument("--on", type=float, default=0.5)
    ap.add_argument("--off", type=float, default=-0.5)
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    warnings.filterwarnings("ignore")  # max_iter is reached on purpose

    with ProcessPoolExecutor(8) as ex:
        clips = [c for r in ex.map(load, jobs(args.dataset, args.esc50), chunksize=8) for c in r]
        tones = list(ex.map(pure_tones, range(300), chunksize=10))
        usable = [c for c in clips if c["train"] and not c.get("whole") and c["kind"] in ("drone", "ambient", "esc")]
        sets = [[c for c in usable if c["fold"][s] != f] for s in range(SPLITS) for f in range(3)] + [usable]
        models = list(ex.map(fit, [s + tones[:200] for s in sets]))
    report([dict(c, s=scores(models[3 * s + c["fold"][s]], c["x"][0])) for s in range(SPLITS) for c in clips],
           args.on, args.off)
    hit = [scores(m, c["x"][0]).max() >= args.on for m in models[:-1] for c in tones[200:]]
    print(f"\nunseen synthetic tones that alarm: {100 * np.mean(hit):.1f}%")
    if args.write:
        write(models[-1], ROOT / "main/drone_model.h")
        print("\nwrote main/drone_model.h (trained on all folds)")


if __name__ == "__main__":
    main()
