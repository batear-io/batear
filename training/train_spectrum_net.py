#!/usr/bin/env python3
"""Train the network in main/spectrum_net.c and write main/spectrum_model.h.

    pip install -r training/requirements.txt
    python training/fetch_public.py <public>
    python training/train_spectrum_net.py <drone-audio> <public> --hold flip   # test on a source it never heard
    python training/train_spectrum_net.py <drone-audio> <public> --write       # train on everything, write the model

About half an hour on a GPU. Each training sample is 5 s of a drone or of
something else, altered so that the network cannot learn microphones and places
instead of drones: other speed (pitch), background from elsewhere mixed in,
shuffled pieces, missing frequency bands. Some samples without a drone are drone
recordings with every tone removed, some of them with mains or fan hum added.

spectrum() must stay in step with whiten() in main/spectrum_net.c.
"""
import argparse
import csv
import json
import math
import re
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import soundfile as sf
import soxr
import torch
import torch.nn as nn
import torch.nn.functional as F

ROOT = Path(__file__).resolve().parents[1]
RATE, N = 16000, 2048
LENGTH = 5 * RATE
BATCH = 64
FIRST, BINS, AROUND = 8, 800, 32
CHANNELS, WIDTHS = (12, 16, 24, 32, 48), (9, 7, 5, 5, 3)
FEATURES = 48
# Recorded without photos, so labelled "no drone", but one was probably airborne.
UNSURE = {"072650", "072800", "072910", "073830", "073940", "074200"}


# --- recordings -----------------------------------------------------------

def read(paths):
    """One recording as 16-bit, or None. Several paths are 1 s pieces that overlap by half."""
    parts = []
    for i, p in enumerate(paths):
        x, rate = sf.read(p, dtype="float32", always_2d=True)
        x = x.mean(axis=1)
        x = soxr.resample(x, rate, RATE) if rate != RATE else x
        parts.append(x[RATE // 2:] if i else x)
    x = np.concatenate(parts)
    if len(x) < RATE // 2 or np.abs(x).max() < 1e-5:
        return None
    return (np.clip(x, -1, 1) * 32767).astype("i2")


def recordings(dataset, public):
    """(source, group, is a drone, files)"""
    base = dataset / "field-tests"
    dist = {r["wav_file"].lower(): r for r in csv.DictReader(open(dataset / "metadata/audio_drone_distance_20260428.csv"))}
    for f in sorted(p for p in base.rglob("*") if p.suffix.lower() == ".wav"):
        top, kind = f.relative_to(base).parts[:2]
        if top == "ambient":
            if not ("20260428" in f.name and f.stem[-6:] in UNSURE):
                yield "own", kind, False, [f]
        elif top == "FPV":
            yield "own", kind, True, [f]
        elif top == "DJI":
            d = [float(v) for k, v in dist.get(f.name.lower(), {}).items() if k.endswith("d3d_median_m") and v]
            if not (d and min(d) > 200) and "bat" not in kind:      # too far to hear, or two drones and bats
                yield "own", kind, True, [f]
    for r in csv.DictReader(open(public / "flip/recordings.csv", encoding="utf-8-sig")):
        f = [public / f"flip/{r['recording_id']}.wav"]
        if r["has_uav"] != "true" and r["data_origin"] != "controlled_replay":
            yield "flip", r["scene_type"], False, f
        elif r["has_uav"] == "true" and float(r["horizontal_distance_m"]) <= 50:
            yield "flip", r["horizontal_distance_m"], True, f
    for f in sorted((public / "kielce").glob("*.wav")):
        yield "kielce", f.stem.split("_")[2], True, [f]
    flights = defaultdict(list)
    for p in json.load(open(public / "itu/groups.json"))["segments"]:
        if p["label"] == "drone":
            flights[p["group"]].append(public / "itu" / p["file"])
        else:
            yield "itu", "background", False, [public / "itu" / p["file"]]
    for files in flights.values():
        yield "itu", "flights", True, sorted(files)
    for r in csv.DictReader(open(ROOT / "training/everyday_sounds.csv")):
        yield "everyday", r["id"], False, [public / "everyday" / f"{r['id']}.flac"]


class Pool:
    """Random pieces: first a source, then a group in it, then a recording."""

    def __init__(self, items):
        by = defaultdict(lambda: defaultdict(list))
        for source, group, x in items:
            by[source][group].append(x)
        self.sources = {k: list(v.values()) for k, v in by.items()}
        self.names = list(by)
        w = np.array([3.0 if k == "everyday" else 1.0 for k in by])     # many people and places
        self.share = w / w.sum()
        self.weights = {k: self.normal([sum(map(len, g)) ** 0.5 for g in v]) for k, v in self.sources.items()}

    @staticmethod
    def normal(w):
        return np.array(w, float) / np.sum(w)

    def piece(self, r, n):
        k = self.names[r.choice(len(self.names), p=self.share)]
        group = self.sources[k][r.choice(len(self.sources[k]), p=self.weights[k])]
        x = group[r.choice(len(group), p=self.normal([len(a) for a in group]))]
        if len(x) > n:
            s = r.integers(len(x) - n)
            return x[s: s + n].astype("f4") / 32768
        return np.resize(x.astype("f4") / 32768, n)


# --- training samples -----------------------------------------------------

def level(x):
    return np.sqrt((x ** 2).mean()) + 1e-6


def without_tones(x, r):
    """Same colour and loudness over time, but no tones; sometimes hum, which is no drone either."""
    n = len(x)
    p = np.median(np.abs(np.fft.rfft(x[: n // N * N].reshape(-1, N) * np.hanning(N))) ** 2, axis=0) + 1e-14
    w = int(r.integers(12, 40))
    p = np.exp(np.convolve(np.pad(np.log(p), w, mode="edge"), np.ones(2 * w + 1) / (2 * w + 1), "valid"))
    shape = np.sqrt(np.interp(np.linspace(0, 1, n // 2 + 1), np.linspace(0, 1, N // 2 + 1), p))
    y = np.fft.irfft(np.fft.rfft(r.standard_normal(n)) * shape, n)
    y = y / level(y) * (np.sqrt(np.convolve(x ** 2, np.ones(8000) / 8000, "same")) + 1e-6)
    if r.random() < 0.4:
        t, f = np.arange(n) / RATE, r.choice([50, 60, 100, 120, r.uniform(40, 900)])
        for h in range(1, int(r.integers(2, 9))):
            y = y + level(x) * r.uniform(0.02, 0.4) / h * np.sin(2 * np.pi * f * h * t + r.uniform(0, 6.3))
    return y


def sample(pools, drone, r):
    if not drone and r.random() < 0.3:
        x = without_tones(pools[int(r.random() < 0.75)].piece(r, LENGTH), r)
    else:
        n = int(LENGTH * r.uniform(0.85, 1.18)) if r.random() < 0.5 else LENGTH
        x = pools[int(drone)].piece(r, n)
        x = x - x.mean()
        if r.random() < 0.25:   # joins in a recording must say nothing
            k = n // 5
            x = np.concatenate([x[i * k: (i + 1) * k] for i in r.permutation(5)] + [x[5 * k:]])
        if n != LENGTH:
            x = np.interp(np.linspace(0, n - 1, LENGTH), np.arange(n), x)
        if r.random() < 0.7:    # drones and other sounds alike, so mixing says nothing
            b = pools[0].piece(r, LENGTH)
            b = b - b.mean()
            x = x / level(x) + b / level(b) * 10 ** (-r.uniform(-6, 15) / 20)
    return (x / level(x) * 10 ** (r.uniform(-45, -12) / 20)).astype("f4")


class Samples(torch.utils.data.IterableDataset):
    def __init__(self, pools, seed):
        self.pools, self.seed = pools, seed

    def __iter__(self):
        info = torch.utils.data.get_worker_info()
        r = np.random.default_rng([self.seed, info.id if info else 0])
        while True:
            yield torch.from_numpy(np.stack([sample(self.pools, i % 2, r) for i in range(BATCH)]))


# --- network --------------------------------------------------------------

def spectrum(x):
    """Frames of 800 lines: log power against the average of the 65 lines around."""
    n = x.shape[1] // N
    w = torch.hann_window(N, periodic=False, device=x.device)
    p = torch.fft.rfft(x[:, : n * N].reshape(len(x), n, N) * w, dim=2).abs() ** 2
    y = torch.log(p[:, :, : FIRST + BINS + 64] + 1e-9 * p.mean(dim=(1, 2), keepdim=True) + 1e-14)
    y = y - F.avg_pool1d(y, 2 * AROUND + 1, 1, AROUND, count_include_pad=False)
    return y[:, :, FIRST: FIRST + BINS].clamp(-4, 7) / 2


class Net(nn.Module):
    def __init__(self):
        super().__init__()
        layers, before = [], 3      # this frame and the two before
        for c, w in zip(CHANNELS, WIDTHS):
            layers += [nn.Conv1d(before, c, w, 2, w // 2, bias=False), nn.BatchNorm1d(c), nn.ReLU()]
            before = c
        self.f = nn.Sequential(*layers, nn.AvgPool1d(2, 2, ceil_mode=True))
        self.d = nn.Sequential(nn.Flatten(), nn.Linear(before * 13, FEATURES), nn.ReLU())
        self.t = nn.Sequential(nn.Conv1d(FEATURES, FEATURES, 5), nn.ReLU(),
                               nn.Conv1d(FEATURES, FEATURES, 5, dilation=2), nn.ReLU())
        self.h = nn.Sequential(nn.Dropout(0.1), nn.Linear(2 * FEATURES, 1))

    def forward(self, x):
        with torch.no_grad(), torch.autocast(x.device.type, enabled=False):
            y = spectrum(x.float())
            if self.training:
                self.drop_bands(y)
        z = torch.stack([y[:, 2:], y[:, 1:-1], y[:, :-2]], 2)
        e = self.d(self.f(z.flatten(0, 1))).reshape(*z.shape[:2], -1).transpose(1, 2)
        e = self.t(e)
        return self.h(torch.cat([e.mean(2), e.amax(2)], 1)).squeeze(1)

    @staticmethod
    def drop_bands(y):
        def blank(i, a, b):
            y[i, :, a:b] = torch.randn_like(y[i, :, a:b]) * 0.6 - 0.3
        for i in range(len(y)):
            for _ in range(2):
                if np.random.rand() < 0.5:
                    w = np.random.randint(10, 120)
                    a = np.random.randint(0, BINS - w)
                    blank(i, a, a + w)
            if np.random.rand() < 0.3:
                blank(i, np.random.randint(300, 760), BINS)


def train(pools, steps, seed, device):
    torch.manual_seed(seed)
    np.random.seed(seed)
    net = Net().to(device)
    peak = 3e-3
    opt = torch.optim.AdamW(net.parameters(), peak, weight_decay=0.05)
    data = iter(torch.utils.data.DataLoader(Samples(pools, seed), batch_size=None, num_workers=6, prefetch_factor=4))
    y = (torch.arange(BATCH) % 2).float().to(device) * 0.94 + 0.03
    total = 0.0
    for step in range(steps):
        net.train()
        for g in opt.param_groups:
            g["lr"] = peak * min(1, step / 100) * (0.5 + 0.5 * math.cos(math.pi * step / steps))
        loss = F.binary_cross_entropy_with_logits(net(next(data).to(device)), y)
        opt.zero_grad()
        loss.backward()
        nn.utils.clip_grad_norm_(net.parameters(), 1.0)
        opt.step()
        total += loss.item()
        if step % 200 == 199:
            print(f"step {step + 1} of {steps}, loss {total / 200:.3f}", flush=True)
            total = 0.0
    return net.eval()


@torch.no_grad()
def report(net, held, shift, device):
    """Share of 10 s pieces in which a 5 s window passes the alarm threshold."""
    hits = defaultdict(list)
    for source, group, drone, x in held:
        x = np.resize(x, max(len(x), LENGTH)).astype("f4") / 32768
        w = torch.from_numpy(np.stack([x[i: i + LENGTH] for i in range(0, len(x) - LENGTH + 1, LENGTH // 2)])).to(device)
        s = torch.cat([net(b) for b in w.split(64)]).cpu().numpy() - shift
        hits["drone" if drone else "other", group].extend(s[i: i + 3].max() > 0.5 for i in range(0, len(s), 4))
    for (kind, group), v in sorted(hits.items()):
        print(f"{kind:6s} {group:32s} {len(v):5d} pieces  {100 * np.mean(v):4.0f}% alarm")


# --- C header -------------------------------------------------------------

def header(net, shift):
    """8-bit weights with one scale per output; batch normalisation is folded in."""
    d = {k: v.float().cpu().numpy() for k, v in net.state_dict().items()}
    out = ["/* Generated by training/train_spectrum_net.py; do not edit. */", "#pragma once", "", "#include <stdint.h>", "",
           "typedef struct {", "    int in, out, width;", "    const int8_t *w;", "    const float *scale, *bias;", "} SnLayer;", ""]

    def number(v):
        s = f"{v:.8g}"
        return s + ("f" if "." in s or "e" in s else ".f")

    def floats(a):
        return ", ".join(map(number, a))

    def put(name, w, b):
        q = w.reshape(len(w), -1)
        s = np.abs(q).max(axis=1) / 127
        s[s == 0] = 1
        i = np.round(q / s[:, None]).astype(int).ravel()
        out.append(f"static const int8_t {name}_w[{len(i)}] = {{")
        out.extend("    " + ",".join(map(str, i[k: k + 32])) + "," for k in range(0, len(i), 32))
        out.append("};")
        out.append(f"static const float {name}_s[{len(s)}] = {{{floats(s)}}};")
        out.append(f"static const float {name}_b[{len(b)}] = {{{floats(b)}}};")

    def layer(inputs, outputs, width, name):
        return f"{{{inputs}, {outputs}, {width}, {name}_w, {name}_s, {name}_b}}"

    layers = []
    for k in range(5):
        w, p = d[f"f.{3 * k}.weight"], f"f.{3 * k + 1}."
        g = d[p + "weight"] / np.sqrt(d[p + "running_var"] + 1e-5)
        w = w * g[:, None, None]
        put(f"c{k}", w if k == 0 else w.transpose(0, 2, 1), d[p + "bias"] - d[p + "running_mean"] * g)
        layers.append(layer(w.shape[1], w.shape[0], w.shape[2], f"c{k}"))
    put("d", d["d.1.weight"].reshape(FEATURES, CHANNELS[-1], 13).transpose(0, 2, 1), d["d.1.bias"])
    put("n", d["t.0.weight"].transpose(0, 2, 1), d["t.0.bias"])
    put("r", d["t.2.weight"].transpose(0, 2, 1), d["t.2.bias"])
    out += ["static const SnLayer SN_CONV[5] = {", *(f"    {x}," for x in layers), "};",
            f"static const SnLayer SN_DENSE = {layer(CHANNELS[-1] * 13, FEATURES, 1, 'd')};",
            f"static const SnLayer SN_NEAR_LAYER = {layer(FEATURES, FEATURES, 5, 'n')};",
            f"static const SnLayer SN_FAR_LAYER = {layer(FEATURES, FEATURES, 5, 'r')};",
            f"static const float SN_HEAD[{2 * FEATURES}] = {{{floats(d['h.1.weight'][0])}}};",
            f"static const float SN_HEAD_BIAS = {number(d['h.1.bias'][0] - shift)};", ""]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dataset", type=Path)
    ap.add_argument("public", type=Path)
    ap.add_argument("--hold", choices=["own", "flip", "kielce", "itu"], help="leave this source out and test on it")
    ap.add_argument("--shift", type=float, default=1.5, help="subtracted from the score; higher: fewer false alarms, more misses")
    ap.add_argument("--steps", type=int, default=6000)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--write", action="store_true", help="write main/spectrum_model.h")
    args = ap.parse_args()
    if args.write and args.hold:
        ap.error("--write needs a network trained on everything")

    items = list(recordings(args.dataset, args.public))
    with ProcessPoolExecutor() as ex:
        audio = list(ex.map(read, [f for *_, f in items], chunksize=16))
    items = [(*i[:3], x) for i, x in zip(items, audio) if x is not None]
    used = [i for i in items if i[0] != args.hold]
    pools = [Pool([(s, g, x) for s, g, drone, x in used if drone == kind]) for kind in (False, True)]
    print(f"{len(used)} recordings, {sum(len(i[3]) for i in used) / RATE / 60:.0f} minutes")

    device = "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
    net = train(pools, args.steps, args.seed, device)
    if args.hold:
        report(net, [i for i in items if i[0] == args.hold], args.shift, device)
    if args.write:
        (ROOT / "main/spectrum_model.h").write_text(header(net, args.shift))
        print("wrote main/spectrum_model.h")


if __name__ == "__main__":
    main()
