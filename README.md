# Ember Wildfire Explorer

Ember estimates the chance of at least one **reported wildfire discovery** in a nominal 160 km US grid cell over a seven-day window. It runs five trained PyTorch neural networks on your computer and displays their calibrated score on a React terrain map.

![Risk Explorer showing the historical California forecast](docs/screenshots/explorer.png)

## Run locally

Install Git, 64-bit Python 3.11, and Node.js 24 with npm. The first setup downloads dependencies. The repository includes the trained checkpoints and a June–August 2024 archive, so you can run the Explorer and archived Manual scenarios offline after setup.

```powershell
git clone https://github.com/ahmadkhanalm/ember-wildfire-ann.git
cd ember-wildfire-ann
py -3.11 setup_local.py
.\.venv\Scripts\python.exe run.py --open
```

On Windows you can also double-click **Start Ember.cmd** after cloning. Open the app at [localhost:8765](http://127.0.0.1:8765/) and the FastAPI reference at [localhost:8765/docs](http://127.0.0.1:8765/docs). See the [setup guide](docs/SETUP.md) for macOS and Linux commands, tests, and troubleshooting.

## What each tab does

| Tab | What you can do |
| --- | --- |
| Risk explorer | Search by state or cell ID, play archived windows, compare predicted and recorded outcomes, and export the selected window as CSV. [Observed map](docs/screenshots/observed.png) |
| Live forecast | Fetch recent weather, drought and fire reports for a cell, follow source progress, and inspect or download the 159 model inputs. Requires internet access. [Input source details](docs/screenshots/sources.png) |
| Manual | Change temperature, humidity, wind, rain or solar energy on the final input day. Compare the scenario with an archived baseline or a recent live snapshot. |
| Performance | Inspect the locked 2022–2024 benchmark, confusion matrix and annual results. |

### Live forecast

![Live Forecast with input coverage, dates and weather](docs/screenshots/live.png)

The screenshot is a December 2026 example. Live results depend on data available when you run a forecast. Recent fire reports can have a strong influence, and the score estimates discovery within a cell and week. Use official sources for fire danger and emergency decisions.

### Manual scenario

![Manual scenario comparing original and edited weather inputs](docs/screenshots/manual.png)

### Performance

![Performance tab with benchmark metrics and annual results](docs/screenshots/performance.png)

## How it works

```mermaid
flowchart LR
    UI[React map and controls] --> API[Local FastAPI server]
    API --> Inputs[Archived, live, or edited feature rows]
    Inputs --> Prep[159 features and saved preprocessing]
    Prep --> ANN[Five frozen PyTorch models]
    ANN --> Score[Mean probability, calibration, risk tier]
    Score --> UI
```

The last input day is **t−7** and the reporting window covers **t through t+6**. The backend preserves the feature order, imputation, clipping, normalization and geographic embeddings saved during training. It averages the five weekly outputs, applies the 2021 Platt calibration and uses the saved tier boundaries. The observed outcome is joined after inference for historical comparisons.

The held-out 2022–2024 benchmark covered 868,585 overlapping cell windows, with **84.70% accuracy** at the saved binary threshold and **0.923 ROC AUC**. Those figures apply to the archived evaluation. Current live accuracy and calibration require separate validation.

## Code and reproducibility

| Path | Contents |
| --- | --- |
| [frontend/src](frontend/src) | React shell, terrain map, historical panel, live and manual workflows, shared score and weather displays |
| [backend](backend) | FastAPI routes, frozen PyTorch inference, live source checks, feature construction and manual overrides |
| [data](data) | Portable archive, five model checkpoints, test references and static geospatial tables |
| [tests](tests) | Unit, API, browser and archived prediction checks |
| [tools](tools) | Bundle preparation, diagnostic scripts and screenshot capture |
| [research](research) | Feature building, ANN training, calibration and benchmark export code |

- [Setup and verification](docs/SETUP.md)
- [Model behavior, data sources and constraints](docs/METHODS.md)
- [Research reproduction instructions](research/README.md)
- [Changelog](CHANGELOG.md)
