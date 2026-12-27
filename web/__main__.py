"""Starts the website: python -m web"""

import json
import logging
import os
import socket
import threading
import urllib.request
import webbrowser

from web.engine import Engine  # first, because it sets up the import paths

from database import DatabaseError, Settings
from werkzeug.serving import make_server

from web.server import create_app


def free_port(first):
    for port in range(first, first + 20):
        with socket.socket() as test:
            test.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                test.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise SystemExit("No free port was found. Close another local server and try again.")


def already_running(address):
    """True if AskQL is already open there, so that the model isn't loaded twice."""
    try:
        with urllib.request.urlopen(f"{address}/api/status", timeout=1) as answer:
            return {"model", "sources"} <= set(json.load(answer))
    except (OSError, ValueError, TypeError):
        return False


def main():
    first = int(os.environ.get("ASKQL_PORT", "8000"))
    open_page = os.environ.get("ASKQL_OPEN", "1") == "1"
    if already_running(f"http://127.0.0.1:{first}"):
        print(f"AskQL is already running at http://127.0.0.1:{first}")
        if open_page:
            webbrowser.open(f"http://127.0.0.1:{first}")
        return
    logging.getLogger("werkzeug").setLevel(logging.WARNING)
    try:
        settings = Settings.load()
        app = create_app(Engine(), settings=settings)
    except DatabaseError as problem:
        raise SystemExit(f"Database problem: {problem}")
    port = free_port(first)
    server = make_server("127.0.0.1", port, app, threaded=True)
    address = f"http://127.0.0.1:{port}"
    print(f"AskQL is running at {address}\nPress Control + C to stop it.", flush=True)
    if open_page:
        threading.Timer(0.4, webbrowser.open, [address]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nBye!")


if __name__ == "__main__":
    main()
