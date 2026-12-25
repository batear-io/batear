# Training the drone classifier

```bash
git clone https://github.com/batear-io/batear-datasets && (cd batear-datasets && git lfs pull)
git clone https://github.com/karolpiczak/ESC-50
pip install -r training/requirements.txt
python training/train_detector.py batear-datasets ESC-50           # cross-validate
python training/train_detector.py batear-datasets ESC-50 --write   # and update main/drone_model.h
```

Read the cross-validated numbers, not results on the training recordings: they come from recording sources and sound classes the model has not seen.

## Data and licences

- Drone and field recordings: [batear-datasets](https://github.com/batear-io/batear-datasets), MIT.
- Other sounds: [ESC-50](https://github.com/karolpiczak/ESC-50) (K. J. Piczak, *ESC: Dataset for Environmental Sound Classification*, ACM Multimedia 2015). The collection as a whole is CC BY-NC 3.0. Training only uses the individual clips marked CC0 or CC-BY in its `LICENSE` file, which also credits each author. No audio is included in this repository or the firmware.
