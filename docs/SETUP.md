# Local setup

## Install and start

Use Git, 64-bit Python 3.11, and Node.js 24 with npm. A CPU is sufficient. Allow several minutes for the first download and keep at least 2 GB free.

### Windows (PowerShell)

```powershell
git clone https://github.com/ahmadkhanalm/ember-wildfire-ann.git
cd ember-wildfire-ann
py -3.11 setup_local.py
.\.venv\Scripts\python.exe run.py --open
```

You can double-click **Start Ember.cmd** to set up or reopen the app. If you installed Python without the Windows launcher, use `python setup_local.py` with Python 3.11 on PATH.

### Linux and macOS

```bash
git clone https://github.com/ahmadkhanalm/ember-wildfire-ann.git
cd ember-wildfire-ann
python3.11 setup_local.py
.venv/bin/python run.py --open
```

The tested setup uses Windows x64. Linux and macOS require compatible PyTorch wheels and a Python installation with venv and pip. The app listens on [127.0.0.1:8765](http://127.0.0.1:8765/). Press Ctrl+C in the server terminal to stop it.

## Verify the installation

Use the virtual-environment Python for these commands. Activate it or replace `python` with the interpreter path shown above.

```bash
python -m pip check
python -m unittest discover -s tests -v
python -m tests.parity --data data/demo
```

The parity test checks that each archived score agrees within 0.000001 and that none of the five published decision cutoffs changes classification.

With Google Chrome installed and the server running, test the UI and regenerate the screenshots.

```bash
python -m pip install playwright==1.58.0
python tests/browser_smoke.py
python tests/manual_browser.py
python tests/live_recovery_browser.py
python -m tools.screenshots
```

Add `--live` to the screenshot command to refresh the live screenshots with the providers' latest data. Run `python tests/live_browser.py` for an opt-in test using real provider requests.

## Update or troubleshoot

- **New code or dependencies**. Stop Ember, pull the repository, and rerun `setup_local.py` before starting the app.
- **Port in use**. Start with `python run.py --port 8787 --open`. Most browser tools accept a URL argument. Manual and screenshot commands accept `--url http://127.0.0.1:8787`.
- **Blank or old UI after an edit**. Stop the server, then run `python run.py --build --open`.
- **Network provider timeout**. Use the error message to identify the stopped source. Retry or use the archived Explorer and Manual features.
- **Unexpected dates**. By default Ember uses `data/full` if it has a manifest and otherwise uses `data/demo`. Set `EMBER_DATA` to the absolute path of a specific bundle and restart.
- **Frontend development**. Start the API at port 8765 and run `npm run dev` inside `frontend`. The Vite configuration proxies API calls to the local backend.

Back to the [project overview](../README.md).
