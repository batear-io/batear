# Training the drone classifier

```bash
pip install -r training/requirements.txt huggingface_hub
hf download batear-io/drone-audio --repo-type dataset --local-dir drone-audio --exclude "*.zip"
git clone https://github.com/karolpiczak/ESC-50
python training/fetch_public.py public                                   # ~1.5 GB, slow: Zenodo limits request rates
python training/train_detector.py drone-audio ESC-50 public               # cross-validate
python training/train_detector.py drone-audio ESC-50 public --write       # and update main/drone_model.h
```

Read the cross-validated numbers, not results on the training recordings: they come from recording sources and sound classes the model has not seen. They leave out the background learning in the firmware, so also replay recordings through the C code with `test/host/replay_dataset.py`.

## Data and licences

- Drone and field recordings: [batear-io/drone-audio](https://huggingface.co/datasets/batear-io/drone-audio), MIT.
- [A 16-Channel Acoustic Dataset for Passive Ground-Based Monitoring of Small Drones](https://zenodo.org/records/23613504) (H. Wang et al.; DJI Flip and background; one of the 16 channels is used), CC BY 4.0.
- [Dataset of acoustic signals of unmanned aerial vehicles and speech obtained in external environmental conditions](https://zenodo.org/records/15190811) (M. Mięsikowska, Kielce University of Technology; recordings without speech), CC BY 4.0.
- [ITU ARIS Lab. Acoustic Drone Dataset](https://zenodo.org/records/22682339) (İ. M. Muhacıroğlu, T. Akgül), CC BY 4.0.
- Vehicles, sirens, speech, music and machines: 1,582 clips of [FSD50K](https://zenodo.org/records/4060432) (E. Fonseca et al., *FSD50K: an Open Dataset of Human-Labeled Sound Events*), only those marked CC0 or CC BY. [everyday_sounds.csv](everyday_sounds.csv) lists each clip with its author and licence; the clip is at `https://freesound.org/s/<id>/`.
- Other sounds: [ESC-50](https://github.com/karolpiczak/ESC-50) (K. J. Piczak, *ESC: Dataset for Environmental Sound Classification*, ACM Multimedia 2015). The collection as a whole is CC BY-NC 3.0. Training only uses the individual clips marked CC0 or CC-BY in its `LICENSE` file, which also credits each author. 

The recordings are resampled to 16 kHz mono, and altered copies (pitch, added noise or background) are used as well. The model in `main/drone_model.h` also learned from data that is not public, so the commands above give a similar model but not the same one:

- `--room`: detector inputs, not audio, that a Heltec V3 logged in a room for 11 hours.
- 19 recordings of false alarms from the balcony node of 26 December 2026.

No audio is included in this repository or the firmware.
