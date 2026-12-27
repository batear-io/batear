#!/usr/bin/env python3
"""Download the public recordings used for training.

    python training/fetch_public.py <folder>

Creates <folder>/flip, /kielce and /itu (drones, CC BY 4.0) and /everyday (other
sounds, listed in everyday_sounds.csv), ~1.5 GB. The Zenodo archives are over
30 GB, so only the needed files are read out of the remote zips: one of the 16
microphones, and one recording per drone position. Audio is stored as 16 kHz
mono. Run it again to resume; Zenodo limits request rates, so it takes a while.
"""
import csv
import io
import json
import re
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

import soundfile as sf
import soxr

FLIP = "https://zenodo.org/api/records/23613504"
KIELCE = "https://zenodo.org/api/records/15190811"
FSD = "https://huggingface.co/datasets/Fhrozen/FSD50k/resolve/main"
ITU = "https://huggingface.co/datasets/imm61/itu-aris-lab-acoustic-drone-dataset"


def get(url, headers=None, tries=6):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=120) as r:
                return r.read(), r.headers
        except OSError:
            if i == tries - 1:
                raise
            time.sleep(30 * (i + 1))


class Remote(io.RawIOBase):
    """Seekable file over HTTP range requests."""
    def __init__(self, url):
        self.url, self.pos = url, 0
        self.size = int(get(url, {"Range": "bytes=0-0"})[1]["Content-Range"].split("/")[1])

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=0):
        self.pos = offset + (0, self.pos, self.size)[whence]
        return self.pos

    def readinto(self, b):
        if self.pos >= self.size:
            return 0
        end = min(self.pos + len(b), self.size) - 1
        data = get(self.url, {"Range": f"bytes={self.pos}-{end}"})[0]
        b[: len(data)] = data
        self.pos += len(data)
        return len(data)


def remote_zip(record, name):
    return zipfile.ZipFile(io.BufferedReader(Remote(f"{record}/files/{name}/content"), 8 << 20))


def save(z, name, out):
    if out.exists():
        return
    x, rate = sf.read(io.BytesIO(z.read(name)), dtype="float32", always_2d=True)
    tmp = out.with_suffix(".tmp")
    sf.write(tmp, soxr.resample(x.mean(axis=1), rate, 16000), 16000, format="WAV", subtype="FLOAT")
    tmp.rename(out)
    print(out, flush=True)


def flip(out):
    out.mkdir(parents=True, exist_ok=True)
    z = remote_zip(FLIP, "UAV_Acoustic_Dataset_v1.1.0_Data_and_Experiments_compressed.zip")
    (out / "recordings.csv").write_bytes(z.read("dataset/metadata/recordings.csv"))
    for n in z.namelist():
        if n.endswith("__ch-00.wav"):
            save(z, n, out / f"{n.split('/')[-2]}.wav")


def kielce(out):
    out.mkdir(parents=True, exist_ok=True)
    for f in json.loads(get(KIELCE)[0])["files"]:
        if not f["key"].endswith(".zip"):
            continue
        z, seen = remote_zip(KIELCE, f["key"]), set()
        for n in sorted(z.namelist()):
            base = n.split("/")[-1].lower()
            place = re.search(r"_(\d+m)_(\d+m)_", base)
            # "sekwencja" recordings contain spoken commands
            if "olympus" in n.lower() and base.endswith(".wav") and "sekw" not in base and place and place.groups() not in seen:
                seen.add(place.groups())
                save(z, n, out / base)


def itu(out):
    from huggingface_hub import snapshot_download
    snapshot_download(ITU.split("datasets/")[1], repo_type="dataset", local_dir=out)


def everyday(out):
    out.mkdir(parents=True, exist_ok=True)
    for r in csv.DictReader(open(Path(__file__).parent / "everyday_sounds.csv")):
        path = out / f"{r['id']}.flac"
        if path.exists():
            continue
        x, rate = sf.read(io.BytesIO(get(f"{FSD}/clips/{r['split']}/{r['id']}.wav")[0]), dtype="float32", always_2d=True)
        tmp = path.with_suffix(".tmp")
        sf.write(tmp, soxr.resample(x.mean(axis=1), rate, 16000), 16000, format="FLAC", subtype="PCM_16")
        tmp.rename(path)
        time.sleep(0.12)  # Hugging Face allows 3,000 files in 5 minutes


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    root = Path(sys.argv[1])
    itu(root / "itu")
    everyday(root / "everyday")
    flip(root / "flip")
    kielce(root / "kielce")
