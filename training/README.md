# Training the drone classifier

The model in `main/drone_model.h` is trained on the maintainer's server with more recordings than the commands below use. [Data and licences](#data-and-licences) lists all of them. The commands give a similar, slightly weaker model.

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

Used by the commands above and by the model in this repository:

- Drone and field recordings: [batear-io/drone-audio](https://huggingface.co/datasets/batear-io/drone-audio), MIT.
- [A 16-Channel Acoustic Dataset for Passive Ground-Based Monitoring of Small Drones](https://zenodo.org/records/23613504) (H. Wang et al.; DJI Flip and background; one of the 16 channels is used), CC BY 4.0.
- [Dataset of acoustic signals of unmanned aerial vehicles and speech obtained in external environmental conditions](https://zenodo.org/records/15190811) (M. Mięsikowska, Kielce University of Technology; recordings without speech), CC BY 4.0.
- [ITU ARIS Lab. Acoustic Drone Dataset](https://zenodo.org/records/22682339) (İ. M. Muhacıroğlu, T. Akgül), CC BY 4.0.
- Vehicles, sirens, speech, music and machines: 1,582 clips of [FSD50K](https://zenodo.org/records/4060432) (E. Fonseca et al., *FSD50K: an Open Dataset of Human-Labeled Sound Events*), only those marked CC0 or CC BY. [everyday_sounds.csv](everyday_sounds.csv) lists each clip with its author and licence; the clip is at `https://freesound.org/s/<id>/`.

Used only by the commands above:

- Other sounds: [ESC-50](https://github.com/karolpiczak/ESC-50) (K. J. Piczak, *ESC: Dataset for Environmental Sound Classification*, ACM Multimedia 2015). The collection as a whole is CC BY-NC 3.0. Training only uses the individual clips marked CC0 or CC-BY in its `LICENSE` file, which also credits each author.

Used only by the model in this repository:

- More everyday sounds: 2,636 clips of [FSD50K](https://zenodo.org/records/4060432), only those marked CC0 or CC BY. [more_sounds.csv](more_sounds.csv) lists each clip with its author and licence.
- FPV drones and outdoor background: [Acoustic UAV Field Recordings: UAV, FPV and Electric UAV](https://zenodo.org/records/21935566) (no author given), CC BY 4.0.
- DJI Phantom and Mavic, and Align: [Real-World Drone Audio Dataset Collected by Fraunhofer IDMT](https://zenodo.org/records/17525811) (X. Yang, J. Bitzer), CC BY 4.0.
- Indoor DJI drones: [CiO-Drone-Acoustic](https://zenodo.org/records/23170386) (CONCEPTIO Laboratory, G. Fagundes de Siqueira, A. Rossi Kuroswiski). Zenodo lists it as CC0; its own README says the licence is still to be confirmed.
- Streets and traffic, all CC BY 4.0:
  - [MAVD-traffic](https://zenodo.org/records/4741232) (P. Zinemanas, P. Cancela, M. Rocamora)
  - [FuSA, urban sounds in Valdivia](https://zenodo.org/records/7319611) (V. Carrasco, P. Huijse, R. Viveros-Muñoz, V. Vargas et al.)
  - [Urban soundscape of Venice](https://zenodo.org/records/23319605) (J. A. Grijalba Obando, C. A. Duran Paredes)
  - [Urban Soundscapes of the World](https://zenodo.org/records/10106181) (B. De Coensel, D. Botteldooren, J. Kang, T. Van Renterghem)
  - [GESMA, Ghanaian soundscapes](https://zenodo.org/records/18315044) (R.-M. O. Mensah Gyening, J. Arthur, P. D. Tetteh, K. Ackah et al.)
  - [The International Soundscape Database](https://zenodo.org/records/10672568) (A. Mitchell, T. Oberman, F. Aletta, M. Erfanian et al.)
  - [SONYC-Backgrounds](https://zenodo.org/records/5129078) (A. Cramer, M. Cartwright, F. Pishdadian, J. P. Bello)
  - [ESMA-3D Immersive Soundscape Recordings](https://zenodo.org/records/3549050) (H. Lee)
- Engines: [Sounds of Vehicle Internal Combustion Engines](https://zenodo.org/records/18777405) (D. Ciric, M. Milivojčević), CC BY 4.0.
- Woodland: [Ingleborough Soundscapes Project](https://zenodo.org/records/6669445) (R. Pheasant), CC BY 4.0.
- Not public: 639 clips of false alarms from a balcony detector, and detector inputs, not audio, that a Heltec V3 logged in a room for 11 hours (`--room`).

The recordings are resampled to 16 kHz mono, and altered copies (pitch, added noise or background) are used as well.

No audio is included in this repository or the firmware.
