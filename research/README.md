# Weekly ANN v3 research workflow

The repository includes the original weekly feature builder and training and evaluation code. The portable bundle reproduces inference from the five published checkpoints. Training requires access to the prepared historical inputs from the course project.

## Reproduce the published model inference

Follow the [local setup](../docs/SETUP.md) and run `python -m tests.parity --data data/demo`. The bundle has 96,921 feature rows including the context before the visible June–August 2024 windows. For the full test period, use `python tools/prepare.py --source PATH_TO_ORIGINAL_PROJECT`, then `python -m tests.parity --data data/full`. The bundler requires the original frozen predictions, calibration, weights, feature schema and annual audit table.

## Optional training workflow

Install the dependencies from the app setup plus `scikit-learn==1.7.2` and `matplotlib==3.10.7`. Place the following prepared course artifacts relative to this directory.

| Input | What it supplies |
| --- | --- |
| `data/grid.parquet` | Cell IDs, regions and coordinates |
| `data/fire_events_qa.parquet` | Filtered discovery records and duplicate flags used to create labels |
| `data/enrichment_v1/cell_days_enriched.parquet` | Prepared historical weather, geography, and fire-history data with split assignments |
| `data/enrichment_v1/default_feature_groups.json` | Feature names and order |
| `reports/wilf_upgrade/sources/historical_prior_vintage.parquet` and companion JSON | Seasonal prior table and metadata for the leakage check |

From the repository root, use the Python environment created by setup.

```bash
python research/pbl_v2/build_features.py
python research/pbl_v2/check_leakage.py
python research/pbl_v2/train.py FINAL_weekly --target multi --features v2 --emb 1 --lr 1e-3 --epochs 30 --dropout 0.3 --wd 1e-3 --seeds 42 123 2026 7 99
python research/pbl_v2/evaluate.py --weekly
python research/pbl_v2/risk_tiers_test.py
python research/pbl_v2/export_web.py
python tools/prepare.py --source research
```

The training code fits on 2016–2019, selects epochs using 2020, and calibrates probabilities and tier thresholds using 2021. Evaluation scores 2022–2024. The original run used an RTX 4060. Training can vary by hardware and library build. Use the bundled checkpoints to reproduce the released predictions.

Live static tables can be exported from the original course artifacts with `python tools/prepare_live.py PATH_TO_ORIGINAL_PROJECT`. This requires the grid, feature panel, geospatial sampling points and historical prior table.
