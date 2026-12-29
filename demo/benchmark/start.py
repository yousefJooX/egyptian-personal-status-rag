"""Bootstrap just the local dashboard. Run with Python 3.11 or 3.12."""

import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import venv

HERE = Path(__file__).resolve().parent
ENV = HERE / ".venv"
PY = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
REQ = HERE / "requirements.txt"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8501)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Install, validate, and smoke-test without starting a server",
    )
    parser.add_argument("--repair", action="store_true", help="Re-run pip install")
    args = parser.parse_args()
    if sys.version_info[:2] not in [(3, 11), (3, 12)]:
        parser.error("Use Python 3.11 or 3.12")
    if not 1024 <= args.port <= 65535:
        parser.error("Choose a port between 1024 and 65535")
    if not PY.exists():
        print("Creating a dedicated dashboard environment...", flush=True)
        venv.create(ENV, with_pip=True)
    marker = ENV / "requirements.sha256"
    digest = hashlib.sha256(REQ.read_bytes()).hexdigest()

    def call(*cmd):
        subprocess.run([str(PY), *map(str, cmd)], cwd=HERE.parents[1], check=True)

    if args.repair or not marker.exists() or marker.read_text() != digest:
        call("-m", "pip", "install", "-r", REQ)
        call("-m", "pip", "check")
        marker.write_text(digest)
    call(HERE.parent / "dataset_quality/validate_quality.py")
    if args.check:
        call("-m", "unittest", "discover", "-s", HERE, "-v")
        return
    print(
        f"Open http://localhost:{args.port} when Streamlit is ready. Ctrl+C stops it.",
        flush=True,
    )
    call(
        "-m",
        "streamlit",
        "run",
        HERE / "dashboard.py",
        "--server.address=127.0.0.1",
        "--browser.serverAddress=localhost",
        f"--server.port={args.port}",
        "--browser.gatherUsageStats=false",
    )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)
