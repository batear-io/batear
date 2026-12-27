#!/usr/bin/env python3
"""Train the drone classifier and write main/drone_model.h.

    pip install -r training/requirements.txt
    python training/fetch_public.py <public>
    python training/train_detector.py <drone-audio> <ESC-50> <public>          # cross-validate only
    python training/train_detector.py <drone-audio> <ESC-50> <public> --write  # also write the model

Drone audio comes from batear-io/drone-audio on Hugging Face and three public sets (see README.md),
other sounds from ESC-50. Only ESC-50 clips licensed CC0 or CC-BY are used for
training (see its LICENSE file); the CC-BY-NC and Sampling+ clips are only used
for testing. Synthetic steady tones (beeps, hum) are added as negatives because
ESC-50 has almost none.

Each set was recorded with one microphone at a few sites, and a network happily
learns those instead of drones. So most training clips are altered: shifted in
pitch, and mixed with coloured noise or with background recorded at another site.

Cross-validation holds out whole recording sources (site, drone) together with
whole ESC-50 sound classes, so scores are for unseen conditions.
features() must stay in step with main/harmonic_detector.c, except that the
firmware also learns and subtracts unmoving tones over minutes; that has little
effect on 10 s clips and is not modelled here (test/host/replay_dataset.py runs it).
"""
import argparse
import collections
import csv
import json
import os
import re
import warnings
import zlib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")  # one process per model instead

import numpy as np
import soundfile as sf
import soxr
from sklearn.neural_network import MLPClassifier

ROOT = Path(__file__).resolve().parents[1]
RATE, N, BINS = 16000, 2048, 1025
CHUNK = 10 * RATE
EDGES = [13, 17, 22, 29, 37, 49, 64, 83, 109, 142, 185, 242, 315, 412, 537, 706, 922]
WIDE = [13, 49, 109, 185, 315, 900]     # bands for the density of tones
COMB = 17                               # column of the harmonic comb score
WINDOW, LOGIT_ALPHA = 24, 0.16
SEEDS, HIDDEN, SPLITS, FOLDS = 3, 32, 2, 6
NEVER_HELD_OUT = 99         # fold of recordings that come from a single place
MARGIN = 0.4                # extra score an alarm needs, traded for fewer false alarms
ON, ESC_ALARMS = 0.5, 0.08              # alarm threshold, and the share of ESC-50 clips it lets through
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
    """Per-frame inputs of the network."""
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
    m, h = np.arange(39, 231)[:, None], np.arange(1, 9)
    gap = np.where(h < 8, 2 * h + 1, 2 * h - 1)
    comb = (wide[:, (m * h + 1) // 2] - wide[:, (m * gap + 2) // 4]).mean(axis=2).max(axis=1)
    tones = lasting > 4
    raw = np.column_stack([lasting[:, a:b].max(axis=1) for a, b in zip(EDGES, EDGES[1:])]
                          + [tones[:, 20:900].sum(axis=1) / 10, np.maximum(comb, 0)]
                          + [tones[:, a:b].mean(axis=1) * 50 for a, b in zip(WIDE, WIDE[1:])])
    return running_mean(raw).astype("f4")


# --- data -----------------------------------------------------------------

def read(path):
    x, sr = sf.read(path, dtype="float32", always_2d=True)
    x = x.mean(axis=1)
    return soxr.resample(x, sr, RATE) if sr != RATE else x


def pitch(x, r):
    return soxr.resample(x, RATE, RATE / np.exp(r.uniform(np.log(0.65), np.log(1.6))))


def coloured_noise(r, slope):
    freq = np.maximum(np.fft.rfftfreq(CHUNK, 1 / RATE), 30)
    x = np.fft.irfft(np.fft.rfft(r.randn(CHUNK)) * freq ** -slope, CHUNK)
    return x / x.std()


def alter(x, r, backgrounds):
    """Pitch shift and noise, or background from another site: (samples, site or None)."""
    if backgrounds is None:
        x = np.resize(pitch(x, r), CHUNK)
        return x + coloured_noise(r, r.uniform(0, 1.3)) * max(x.std(), 1e-4) * 10 ** (-r.uniform(-12, 18) / 20), None
    x = np.resize(pitch(x, r) if r.rand() < 0.7 else x, CHUNK)
    site = sorted(backgrounds)[r.randint(len(backgrounds))]
    start = r.randint(len(backgrounds[site]) - CHUNK)
    n = backgrounds[site][start: start + CHUNK]
    return x + n * (x.std() + 1e-5) / (n.std() + 1e-6) * 10 ** (-r.uniform(-9, 20) / 20), site


def share(backgrounds):
    global BACKGROUNDS
    BACKGROUNDS = backgrounds


def load(job):
    """Features of a recording in 10 s clips: as is, and altered meta["alter"] = (noise, mixed) times."""
    path, meta = job
    if meta["src"] == "itu":  # 1 s pieces that overlap by half
        x = np.concatenate([read(p)[0 if i == 0 else RATE // 2:] for i, p in enumerate(path)])
        if len(path) == 1:
            x = np.resize(np.concatenate([x, x[::-1]]), CHUNK)
    else:
        x = read(path)
        if meta["src"] == "everyday":
            x = x[:20 * RATE]
    if meta["src"] == "esc":  # drop zero padding, then repeat to 10 s
        nz = np.flatnonzero(np.abs(x) > 1e-4)
        if len(nz) < 1600:
            return []
        x = x[nz[0]: nz[-1] + 1]
    r = np.random.RandomState(zlib.crc32(str(path if isinstance(path, Path) else path[0]).encode()))
    out = []
    for i in range(0, max(1, len(x) - CHUNK // 2), CHUNK) if meta["src"] != "esc" else [0]:
        out.append(dict(meta, x=features(np.resize(x[i: i + CHUNK], CHUNK)), altered=0))
        for kind, count in enumerate(meta["alter"], 1):
            for _ in range(count):
                y, site = alter(x[i: i + int(1.7 * CHUNK)], r, BACKGROUNDS if kind == 2 else None)
                out.append(dict(meta, x=features(y), altered=kind, site=site))
    return out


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
    return dict(src="tone", kind="tone", group=f"tone{seed % 4}", x=features(x), altered=0)


def own_jobs(dataset):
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
        elif "balcony" in rel:
            fold, group = NEVER_HELD_OUT, "balcony " + f.name[:6]
        elif "FPV/5" in rel or "bat-overlap" in rel or "rural/2023" in rel:
            fold = 1
        train = kind in ("drone", "ambient")
        yield f, dict(src="own", kind=kind, group=group, fold=[fold] * SPLITS, train=train, alter=(3, 4) if train else (0, 0))


def esc_jobs(esc):
    lic = dict(re.findall(r"^- \[(.+?)\.ogg\].*\[(.+?)\]\s*$", (esc / "LICENSE").read_text(), re.M))
    rows = list(csv.DictReader(open(esc / "meta/esc50.csv")))
    names = sorted({r["category"] for r in rows})
    order = [np.random.RandomState(s).permutation(len(names)) % FOLDS for s in range(SPLITS)]
    for r in rows:
        free = lic.get("-".join(r["filename"].split("-")[:3])) in ("CC0", "CC-BY")
        yield esc / "audio" / r["filename"], dict(
            src="esc", kind="esc", group=r["category"], fold=[int(o[names.index(r["category"])]) for o in order],
            train=free, alter=(2, 2) if free else (0, 0))


def everyday_jobs(root):
    """Vehicles, sirens, speech, music and machines by many people; a person is in one fold only."""
    for r in csv.DictReader(open(ROOT / "training/everyday_sounds.csv")):
        fold = zlib.crc32(r["uploader"].encode()) % FOLDS
        yield root / "everyday" / f"{r['id']}.flac", dict(
            src="everyday", kind="ambient", group=f"everyday {r['group']}", fold=[fold] * SPLITS, train=True, alter=(1, 1))


def room_clips(path):
    """Clips from a long recording without drones, logged by a device as detector inputs.

    path: npz with F (frames, inputs) and dev, the score the device gave each frame.
    """
    d = np.load(path)
    F, score = d["F"].astype("f4"), np.nan_to_num(d["dev"], nan=-6)
    size, out = 102, []
    for i in range(1000, len(F) - size, 78):
        near = score[max(0, i - 40): i + size + 40].max()
        level = "hard" if near > -0.5 else "busy" if score[i: i + size].max() > -2 else "calm"
        out.append(dict(src="room", kind="ambient", group=f"room {level}", fold=[NEVER_HELD_OUT] * SPLITS,
                        train=True, altered=0, x=F[i: i + size]))
    return out


def public_jobs(root):
    """Folds 3-5: the other scene (Flip, ITU), or other models (Kielce), stay in training."""
    for r in csv.DictReader(open(root / "flip/recordings.csv", encoding="utf-8-sig")):
        f, scene = root / f"flip/{r['recording_id']}.wav", r["scene_type"]
        quiet = any(w in scene for w in ("quiet", "wind", "insect", "fan", "bus", "real_b"))
        kind, group = "ambient", "Flip set: " + scene
        if r["has_uav"] == "true":
            kind, group = "drone", f"DJI Flip {scene[:5]} {float(r['horizontal_distance_m']):02.0f} m"
        elif r["data_origin"] == "controlled_replay":
            kind = "replay"
        yield f, dict(src="flip", kind=kind, group=group, fold=[3 if quiet else 4] * SPLITS, train=True, alter=(1, 2))
    for f in sorted((root / "kielce").glob("*.wav")):
        model = f.stem.split("_")[2]
        fold = 4 if model in ("mavic2pro", "mavic2zoom", "phantom4", "s900", "y6") else 5
        yield f, dict(src="kielce", kind="drone", group="Kielce " + model, fold=[fold] * SPLITS, train=True, alter=(2, 4))
    flights, pieces = collections.defaultdict(list), []
    for p in json.load(open(root / "itu/groups.json"))["segments"]:
        half = int(re.sub(r"\D", "", str(p["group"]))) % 2
        if p["label"] == "drone":
            flights[p["group"], half].append(root / "itu" / p["file"])
        pieces.append((p["label"], half, root / "itu" / p["file"]))
    for (_, half), files in flights.items():
        yield tuple(sorted(files)), dict(src="itu", kind="drone", group="ITU flights", fold=[3 + half] * SPLITS, train=True, alter=(2, 4))
    # The background comes only as separate 1 s pieces; give drones in the same form too.
    drone = [p for p in pieces if p[0] == "drone"][::4]
    for label, half, f in drone + [p for p in pieces if p[0] != "drone"]:
        kind = "drone" if label == "drone" else "ambient"
        yield (f,), dict(src="itu", kind=kind, group=f"ITU 1 s {kind}", fold=[3 + half] * SPLITS, train=True, alter=(0, 0))


# --- model ----------------------------------------------------------------

# Sets with many groups or clips of one drone would otherwise dominate.
WEIGHT = {"flip": 0.7, "kielce": 0.6, "itu": 2}
# Start of the group name: weight. One place must not outweigh sounds from many places,
# and moments that came close to an alarm teach the most.
BACKGROUND_WEIGHT = {"balcony": 0.4, "everyday": 0.5, "room hard": 3}
ALTERED = (1, 0.3, 1)       # weight of clips as recorded, with noise, mixed


def fit(clips):
    warnings.filterwarnings("ignore")  # max_iter is reached on purpose
    groups = collections.Counter((c["group"], c["altered"]) for c in clips)
    X, y, w = [], [], []
    for c in clips:
        f = c["x"][WINDOW::4]
        drone = c["kind"] == "drone"
        if drone:  # recordings are labelled, not moments: keep frames with an audible comb
            f = f[f[:, COMB] > (5.5 if c["src"] == "own" and not c["altered"] else 6.2)]
        if len(f):
            k = WEIGHT.get(c["src"], 1) if drone else {"ambient": 2, "replay": 0.5}.get(c["kind"], 1)
            if not drone:
                k *= next((v for g, v in BACKGROUND_WEIGHT.items() if c["group"].startswith(g)), 1)
            X.append(f)
            y += [drone] * len(f)
            w += [k * ALTERED[c["altered"]] / len(f) / groups[c["group"], c["altered"]]] * len(f)
    X, y, w = np.vstack(X), np.array(y), np.array(w)
    w[y] *= w[~y].sum() / w[y].sum()
    mu, sd = X.mean(axis=0), X.std(axis=0) + 1e-6
    pick = np.random.RandomState(0).choice(len(y), 80000, p=w / w.sum())
    nets = [MLPClassifier((HIDDEN,), alpha=0.1, max_iter=25, batch_size=256, random_state=s)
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


def report(clips):
    by = collections.defaultdict(list)
    for c in clips:
        by[c["kind"], c["group"]].append(c["s"].max() >= ON)
    print("\n10 s clips that alarm, held-out sources and sound classes")
    for (k, g), v in sorted(by.items()):
        if k != "esc":
            print(f"{k:8s}{g:36s}{len(v) // SPLITS:5d} clips {100 * np.mean(v):5.0f}%")
    field = [x for (k, g), v in by.items() if k == "ambient" and "1 s" not in g for x in v]
    print(f"\nall field background {100 * np.mean(field):.1f}%")
    esc = sorted(((np.mean(v), g) for (k, g), v in by.items() if k == "esc"), reverse=True)
    print("ESC-50 most triggered:", ", ".join(f"{g} {100 * v:.0f}%" for v, g in esc[:14]))


def write(model, path):
    W1, b1, W2, b2 = model
    rows = lambda a: ",\n".join("    " + ", ".join(f"{v:.5g}f" if "." in f"{v:.5g}" or "e" in f"{v:.5g}" else f"{v:.5g}.f" for v in a[i: i + 8]) for i in range(0, len(a), 8))
    path.write_text(f"""/* Generated by training/train_detector.py — do not edit. */
#pragma once

#define DM_BANDS   {len(EDGES) - 1}
#define DM_INPUTS  {W1.shape[1]}
#define DM_HIDDEN  {W1.shape[0]}

#define DM_WIDE    {len(WIDE) - 1}

/* FFT bin edges of the bands: band i is [i], [i + 1) */
static const short DM_EDGES[DM_BANDS + 1] = {{ {", ".join(map(str, EDGES))} }};
/* Same for the wide bands in which tones are counted */
static const short DM_WIDE_EDGES[DM_WIDE + 1] = {{ {", ".join(map(str, WIDE))} }};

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
    ap.add_argument("public", type=Path)
    ap.add_argument("--room", type=Path, help="long device recording without drones, see room_clips()")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    jobs = list(own_jobs(args.dataset)) + list(esc_jobs(args.esc50)) + list(public_jobs(args.public)) + list(everyday_jobs(args.public))
    sites = collections.defaultdict(list)
    for path, m in jobs:
        if m["kind"] == "ambient" and m["src"] in ("own", "flip"):
            if m["fold"][0] < FOLDS or zlib.crc32(path.name.encode()) % 2:  # half of the balcony is plenty
                sites[m["fold"][0]].append(read(path))
    sites = {k: np.concatenate(v).astype("f4") for k, v in sites.items()}
    with ProcessPoolExecutor(6, initializer=share, initargs=(sites,)) as ex:
        clips = [c for r in ex.map(load, jobs, chunksize=8) for c in r]
        tones = list(ex.map(pure_tones, range(240), chunksize=10))
        if args.room:
            clips += room_clips(args.room)
        usable = [c for c in clips if c["train"]]
        # A held-out site must not come back as mixed-in background.
        sets = [[c for c in usable if c["fold"][s] != f and not (c["altered"] == 2 and c["site"] == f)]
                for s in range(SPLITS) for f in range(FOLDS)] + [usable]
        models = list(ex.map(fit, [s + tones[:160] for s in sets]))
    tested = [dict(c, s=scores(models[FOLDS * s + c["fold"][s]], c["x"])) for s in range(SPLITS) for c in clips if not c["altered"] and c["fold"][s] < FOLDS]
    # Put the alarm threshold where the wanted share of unseen everyday sounds passes.
    shift = ON - np.quantile([c["s"].max() for c in tested if c["kind"] == "esc"], 1 - ESC_ALARMS) - MARGIN
    report([dict(c, s=c["s"] + shift) for c in tested])
    hit = [scores(m, c["x"]).max() + shift >= ON for m in models[:-1] for c in tones[160:]]
    print(f"\nunseen synthetic tones that alarm: {100 * np.mean(hit):.1f}%")
    if args.write:
        W1, b1, W2, b2 = models[-1]
        write((W1, b1, W2, b2 + shift), ROOT / "main/drone_model.h")
        print("\nwrote main/drone_model.h (trained on all folds)")


if __name__ == "__main__":
    main()
