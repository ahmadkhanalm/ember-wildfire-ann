"""Prepare a local Ember installation using only Python's standard library."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import venv

from run import ROOT, build


def main():
    if sys.version_info[:2] != (3, 11) or sys.maxsize <= 2**32:
        raise SystemExit("Use 64-bit Python 3.11. On Windows try py -3.11 setup_local.py")
    if not shutil.which("node") or not shutil.which("npm.cmd" if os.name == "nt" else "npm"):
        raise SystemExit("Install Node.js 24 with npm, reopen your terminal and retry.")
    version = subprocess.check_output(["node", "-p", "process.versions.node"], text=True)
    major, minor, _ = map(int, version.strip().split("."))
    if not (major >= 23 or (major == 22 and minor >= 12)):
        raise SystemExit("Use Node.js 24 or Node.js 22.12+ to build Ember.")

    env = ROOT / ".venv"
    executable = Path("Scripts/python.exe" if os.name == "nt" else "bin/python")
    python = env / executable
    if not python.exists():
        print("Creating the local Python environment…", flush=True)
        venv.create(env, with_pip=True)
    # Never fall back to the user's global pip if the environment is broken.
    subprocess.run([python, "-c", "import sys; assert sys.prefix != sys.base_prefix and "
                    "sys.version_info[:2] == (3, 11), 'Expected a Python 3.11 virtual environment'"],
                   check=True)
    subprocess.run([python, "-m", "pip", "install", "-r", "backend/requirements.txt"],
                   cwd=ROOT, check=True)
    subprocess.run([python, "-m", "pip", "check"], cwd=ROOT, check=True)
    build(clean_install=True)
    print(f"Setup complete. Run {python.relative_to(ROOT)} run.py --open from the repository root.")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        raise SystemExit(f"Setup stopped with exit code {exc.returncode}. See docs/SETUP.md for help.") from exc
