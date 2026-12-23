"""Start Nora and open it in the browser. Run: python -m nora"""

import json
import socket
import threading
import time
import urllib.request
import webbrowser

import uvicorn

HOST, PORT = "127.0.0.1", 8000
SITE = f"http://localhost:{PORT}"


def nora_is_up() -> bool:
    try:
        with urllib.request.urlopen(f"http://{HOST}:{PORT}/api/health", timeout=2) as reply:  # noqa: S310
            return "handbook" in json.load(reply)
    except (OSError, ValueError):
        return False


def port_is_taken() -> bool:
    with socket.socket() as probe:
        return probe.connect_ex((HOST, PORT)) == 0


def open_when_ready() -> None:
    for _ in range(60):
        if nora_is_up():
            webbrowser.open(SITE)
            return
        time.sleep(0.5)


def main() -> None:
    if nora_is_up():
        print(f"Nora is already running, so I opened {SITE}.")
        print("To restart it, stop the other copy first with Control+C in its window.")
        webbrowser.open(SITE)
        return
    if port_is_taken():
        raise SystemExit(f"Another program is using port {PORT}. Close it, then try again.")
    threading.Thread(target=open_when_ready, daemon=True).start()
    uvicorn.run("nora.main:app", host=HOST, port=PORT)


if __name__ == "__main__":
    main()
