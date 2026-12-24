"""Starts the web page: `uv run python -m api --open`."""

from __future__ import annotations

import argparse
import threading
import webbrowser
from pathlib import Path

import uvicorn
from dotenv import load_dotenv

from api.main import create_app
from api.telemetry import set_up


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8800)
    parser.add_argument("--open", action="store_true", help="open the page in your browser")
    args = parser.parse_args()
    load_dotenv(Path(".env"))
    set_up()
    app = create_app()
    if args.open:
        address = f"http://localhost:{args.port}"
        threading.Timer(1.5, webbrowser.open, [address]).start()
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
