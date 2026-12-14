# Upload scope

This distribution contains inference code, the local web service, three trained best.pt checkpoints, development tests, documentation and seven-step training statistics.

## Not included

- Original training scripts, datasets, dataset YAML files and individual annotation files are not available in the source project. Training cannot be reproduced from this distribution alone.
- Virtual environments, installed dependencies, runtime settings, caches and last.pt are excluded.
- Training and validation photo mosaics are excluded because permission to redistribute the images has not been confirmed. Several existing Python tests require val_batch0_labels.jpg and cannot run unchanged without an authorized fixture. Frontend tests use simulated data.

## Models and licensing

- soapy/best.pt: hand and soapy detection.
- Waterflow/best.pt: water_off and water_on classification.
- WASHHAND-main/WASHHAND-main/yolov8n_model2/weights/best.pt: seven-step detection required by the current service.
- Checkpoints contain Ultralytics AGPL-3.0 license metadata. Rights to redistribute project code, trained models and training data must be confirmed; no new license has been assigned here.
- Historical training metadata may retain local machine paths. Prefer a private repository for initial team review.

## Usage

See README.md. Install Python dependencies and run run_service.py. All three checkpoint paths must be preserved. The legacy Gradio example additionally needs Gradio, which is not included in requirements.txt.
