# Training the drone classifier

```bash
git clone https://github.com/batear-io/batear-datasets && (cd batear-datasets && git lfs pull)
git clone https://github.com/karolpiczak/ESC-50
pip install -r training/requirements.txt
python training/fetch_public.py public                                   # ~1 GB, slow: Zenodo limits request rates
python training/train_detector.py batear-datasets ESC-50 public           # cross-validate
python training/train_detector.py batear-datasets ESC-50 public --write   # and update main/drone_model.h
```

Read the cross-validated numbers, not results on the training recordings: they come from recording sources and sound classes the model has not seen. They leave out the background learning in the firmware, so also replay recordings through the C code with `test/host/replay_dataset.py`.

## Data and licences

- Drone and field recordings: [batear-datasets](https://github.com/batear-io/batear-datasets), MIT.
- [A 16-Channel Acoustic Dataset for Passive Ground-Based Monitoring of Small Drones](https://zenodo.org/records/23613504) (H. Wang et al.; DJI Flip and background; one of the 16 channels is used), CC BY 4.0.
- [Dataset of acoustic signals of unmanned aerial vehicles and speech obtained in external environmental conditions](https://zenodo.org/records/15190811) (M. Mięsikowska, Kielce University of Technology; recordings without speech), CC BY 4.0.
- [ITU ARIS Lab. Acoustic Drone Dataset](https://zenodo.org/records/22682339) (İ. M. Muhacıroğlu, T. Akgül), CC BY 4.0.
- Other sounds: [ESC-50](https://github.com/karolpiczak/ESC-50) (K. J. Piczak, *ESC: Dataset for Environmental Sound Classification*, ACM Multimedia 2015). The collection as a whole is CC BY-NC 3.0. Training only uses the individual clips marked CC0 or CC-BY in its `LICENSE` file, which also credits each author. 

The recordings are resampled to 16 kHz mono, and altered copies (pitch, added noise or background) are used as well. No audio is included in this repository or the firmware.
