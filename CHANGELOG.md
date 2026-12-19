# Changelog

## Ember 1.0

### Local application

- Added a terrain map with archived forecasts, timeline playback, observed outcomes and CSV export.
- Added live forecasts with source progress, cancellation, retry, validation and downloadable inputs.
- Added manual weather scenarios and the historical model performance tab.
- Introduced the Ember wordmark, favicon and three-bar risk indicators.

### Reproducibility

- Added a Windows launcher and a cross-platform setup script that installs the Python dependencies in a virtual environment and builds the frontend with npm's lockfile.
- Documented the application, API, live data sources and original feature engineering and training workflow.
- Included a portable archive, screenshot capture script and checks against the archived prediction export.
- Split the frontend into components for the map, timeline, guide, readouts and each workflow.
