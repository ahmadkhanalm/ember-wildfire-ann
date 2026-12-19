"""Serve the local application and optionally open it in the default browser."""
import argparse
import os
from pathlib import Path
import shutil
import socket
import subprocess
import threading
import time
import webbrowser
from urllib.request import urlopen
import json

ROOT = Path(__file__).resolve().parent
FRONT = ROOT / "frontend"
HOST = "127.0.0.1"


def build(*, clean_install=False):
    """Install the exact npm tree on setup. Reuse it for local UI edits."""
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise SystemExit("Install Node.js 22.12+ or 24 LTS to build the frontend.")
    if clean_install or not (FRONT / "node_modules/vite").exists():
        subprocess.run([npm, "ci", "--prefer-offline", "--no-audit"], cwd=FRONT, check=True)
    subprocess.run([npm, "run", "build"], cwd=FRONT, check=True)


def ready(url):
    try:
        with urlopen(url + "/api/model", timeout=1) as res:
            return json.load(res).get("name") == "Weekly ANN"
    except (OSError, ValueError, AttributeError):
        return False


def show(url):
    for _ in range(90):
        if ready(url):
            webbrowser.open(url)
            return
        time.sleep(0.5)


if __name__ == "__main__":
    # Keep build() importable by setup_local.py before dependencies exist.
    try:
        import uvicorn
    except ModuleNotFoundError as exc:
        raise SystemExit("Run python setup_local.py and start Ember with the .venv interpreter.") from exc
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--build", action="store_true", help="Rebuild the web interface")
    parser.add_argument("--open", action="store_true", help="Launch the browser on startup")
    args = parser.parse_args()
    url = f"http://{HOST}:{args.port}"
    with socket.socket() as sock:
        if not sock.connect_ex((HOST, args.port)):
            if not ready(url):
                raise SystemExit(f"Port {args.port} is in use. Try python run.py --port 8787")
            if args.build:
                raise SystemExit("Stop the running Ember process before rebuilding, or choose another port.")
            if args.open:
                webbrowser.open(url)
            print("Ember is already running at", url)
            raise SystemExit(0)
    if args.build or not (FRONT / "dist/index.html").is_file():
        build()
    if args.open:
        threading.Thread(target=show, args=(url,), daemon=True).start()
    uvicorn.run("backend.main:app", host=HOST, port=args.port)

