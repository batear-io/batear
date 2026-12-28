# Training the drone detection network

The network in `main/spectrum_model.h` is trained on the maintainer's server with more recordings than the commands below use. [Data and licences](#data-and-licences) lists all of them. The commands give a similar, weaker network.

```bash
pip install -r training/requirements.txt
hf download batear-io/drone-audio --repo-type dataset --local-dir drone-audio --exclude "*.zip"
python training/fetch_public.py public                                        # ~3 GB, slow: Zenodo limits request rates
python training/train_spectrum_net.py drone-audio public --hold flip          # test on a source it never heard
python training/train_spectrum_net.py drone-audio public --write              # train on everything, update main/spectrum_model.h
```

Judge a network by recordings it was not trained on (`--hold`), not by the training recordings. Then replay recordings through the C code with `test/host/replay_dataset.py`.

## Data and licences

Used by the commands above and by the network in this repository:

- Drone and field recordings: [batear-io/drone-audio](https://huggingface.co/datasets/batear-io/drone-audio), MIT.
- [A 16-Channel Acoustic Dataset for Passive Ground-Based Monitoring of Small Drones](https://zenodo.org/records/23613504) (H. Wang et al.; DJI Flip and background; one of the 16 channels is used), CC BY 4.0.
- [Dataset of acoustic signals of unmanned aerial vehicles and speech obtained in external environmental conditions](https://zenodo.org/records/15190811) (M. Mięsikowska, Kielce University of Technology; recordings without speech), CC BY 4.0.
- [ITU ARIS Lab. Acoustic Drone Dataset](https://zenodo.org/records/22682339) (İ. M. Muhacıroğlu, T. Akgül), CC BY 4.0.
- Vehicles, sirens, speech, music and machines: 1,582 clips of [FSD50K](https://zenodo.org/records/4060432) (E. Fonseca et al., *FSD50K: an Open Dataset of Human-Labeled Sound Events*), only those marked CC0 or CC BY. [everyday_sounds.csv](everyday_sounds.csv) lists each clip with its author and licence; the clip is at `https://freesound.org/s/<id>/`.

Used only by the network in this repository:

- More everyday sounds: 17,174 clips of [FSD50K](https://zenodo.org/records/4060432), only those marked CC0 or CC BY. [more_sounds.csv](more_sounds.csv) lists each clip with its author and licence.
- Drone noise recorded on board: [Drone noises from AVQ dataset](https://zenodo.org/records/4553667) (L. Wang, R. Sanchez-Matilla, A. Cavallaro), CC BY 4.0.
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
- Not public: 639 clips of false alarms from a balcony detector.

The recordings are resampled to 16 kHz mono, and altered copies (pitch, added background, tones removed) are used as well.

No audio is included in this repository or the firmware.
