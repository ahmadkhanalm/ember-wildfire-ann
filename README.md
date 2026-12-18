# Ember

Explore historical and experimental near-real-time US wildfire discovery risk with an interactive terrain map, React and a local FastAPI server. Each map request runs all five trained Weekly ANN v3 checkpoints on CPU. The app needs no external map service or API key.

![Ember explorer with a historical California window](docs/explorer.png)

## Run locally

Use Python 3.11 and Node.js 24 LTS. From the repository root on Windows, run the following once.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe run.py --open
```

The first launch installs the locked JavaScript dependencies and builds the frontend. Subsequent launches can run the historical explorer offline. Double-click **Start Ember.cmd** to reopen it. To stop a foreground server, press Ctrl+C in its terminal. To use another port, pass `--port 8787`. Use `--build` after changing the UI, with the previous process stopped.

- [Risk explorer](http://127.0.0.1:8765/) and [local API](http://127.0.0.1:8765/docs)
- Select a marker or search a state or grid ID. The region menu switches between the contiguous US, Alaska and Hawaii.
- Choose the start date of a seven-day prediction window or play daily steps. Toggle **Observed** to compare outcomes. Download CSV exports all eligible cells for that window. The CSV probability is a fraction from 0 to 1.
- **Performance** reports the frozen full test evaluation, independent of the displayed date or bundle.

## Experimental live forecast

Open [Live forecast](http://127.0.0.1:8765/#live), select one of 805 markers and click **Run live forecast**. Gray markers are unscored. First requests can take a minute or longer. Local inference requires internet access for recent inputs. Requests share the selected grid coordinates or regional query bounds with the relevant data providers. Scores are cached in memory for up to three hours or midnight UTC, whichever comes first. Weekly drought summaries are cached by valid date under the ignored data/cache directory.

The forecast covers seven days starting seven days after the last complete UTC weather day. For example, December 16 inputs produce a December 23–29 window. The endpoint rejects weather more than six days old, gaps in the 30-day core weather series, and unavailable incident or drought data. A failed live request never returns an archived score. The dated observations and incident reports can be revised as agencies update their feeds.

| Input | Treatment |
| --- | --- |
| [NASA POWER](https://power.larc.nasa.gov/docs/services/api/temporal/daily/) | Daily UTC weather, temperature, wind, humidity, precipitation, pressure and soil wetness at the model grid point. The app recalculates 7-day and 30-day windows. |
| [Open-Meteo](https://open-meteo.com/en/docs) | Replaces missing daily shortwave radiation with corresponding past model estimates in MJ/m². The UI reports the number of substituted days. |
| [US Drought Monitor](https://droughtmonitor.unl.edu/DmData/GISData.aspx) | Classifies the original 20 km sample points against weekly polygons. Uses the training publication lag and four-week severity change. |
| [NIFC WFIGS](https://services3.arcgis.com/T4QMspbfLg3qTGWY/arcgis/rest/services/WFIGS_Incident_Locations/FeatureServer/0) | Uses reported wildfire discovery dates in UTC, initial coordinates, state and the original regional grid projections. Reporting coverage and definitions differ from the training archive. Zero means no matching report. |
| Static context | Original terrain, land cover and pre-2016 seasonal priors. Calendar features use the future window start. |
| Daymet | The live pipeline marks the source unavailable. The 27 missing measurements use the original training medians and missing-value handling. The UI lists any additional missing fields. |

**The live score is experimental.** It has no verified 2026 accuracy or calibration and must not be used for emergency decisions. Withholding Daymet alone on the 868,585 historical test rows changed accuracy from 84.70% to 83.36% and recall from 75.83% to 82.41%. That diagnostic keeps the original historical fire and weather inputs for all other features. It cannot estimate the combined impact of the new data sources.

The local API exposes grid metadata at `/api/live/grid` and selected-cell inference at `/api/live/cell/CA_-14_9`. Run `python tests/live_browser.py` for the opt-in network test with Chrome and Playwright. Run `python -m tools.daymet_sensitivity data/full` to reproduce the missing-source diagnostic with the full test bundle. The included fixed reference tables in data/live can be regenerated with `python tools/prepare_live.py "path/to/wildfire_us_2026-10-30"`. Existing installations should update Python dependencies and run `python run.py --build` after stopping the previous process.


## Historical data and inference

The private checkout includes a portable June–August 2024 bundle with 29 additional days of history. It contains the five original checkpoints, their preprocessing and calibration settings, and a losslessly subsetted panel of engineered features. The reference export provides weekly labels and parity fixtures. Serving selects only the keys and target from this export after computing probabilities.

On the original research machine, `data/full` takes precedence and supports Jan 8, 2022 through Dec 25, 2024. To regenerate it, run `python tools/prepare.py --source "path/to/wildfire_us_2026-10-30"` with the original project including `pbl_v2/audit_v3/year.csv` available. Restart the server after changing bundles. Set `EMBER_DATA` to an explicit bundle directory to override discovery. Only load trusted model files.

For each 160 km grid cell, the target is at least one reported discovery on days t through t+6. The last input day is t−7. The service preserves all 159 feature columns, training medians, clipping, normalization, missing indicators and geographic embeddings. It takes the weekly output of each network, averages their probabilities and applies the frozen Platt calibration. No training occurs.

| Test measure | Value |
| --- | ---: |
| 2022–2024 overlapping windows | 868,585 |
| Accuracy at the locked binary threshold | 84.70% |
| Always negative baseline | 66.17% |
| Accuracy on High and Low only | 90.99% |
| Coverage of High and Low | 80.0% |

Adjacent weeks overlap. A single event can affect multiple windows. Reporting coverage varies, and a negative label indicates no eligible recorded discovery. The scores measure historical performance. The live tab uses different inputs, and the benchmark applies only to historical replay.

## Verification

```powershell
python -m unittest discover -s tests -v
python -m tests.parity --data data/demo
# With the optional full bundle
python -m tests.parity --data data/full
```

Parity checks compare each model result to its archived probability and fail if the maximum absolute difference exceeds 0.000001 or a decision changes at any of the five cutoffs. The optional UI test needs Google Chrome, the Python playwright package and a running server. Run `python tests/browser_smoke.py`.

For development, run the server on port 8765 and use `npm run dev` in `frontend`. Vite proxies the API to the local server.

Terrain comes from [Natural Earth I with Shaded Relief and Water](https://www.naturalearthdata.com/downloads/10m-raster-data/10m-natural-earth-1/), cropped at 45 pixels per degree and reprojected locally. State boundaries come from the original course project. Type is Manrope and icons are Lucide.

