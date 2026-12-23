"""Start Nora and open it in the browser. Run: python -m nora

Add --trace to also record what she does in the Arize Phoenix dashboard.
"""

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser

import uvicorn

from nora import dashboard
from nora.config import get_settings
from nora.handbook import download

HOST, PORT = "127.0.0.1", 8000
SITE = f"http://localhost:{PORT}"
STOP_SECONDS = 10  # how long an older copy gets to finish before we give up


def nora_is_up() -> bool:
    """Is the program on our port a copy of Nora? Any other program gives False."""
    try:
        with urllib.request.urlopen(f"http://{HOST}:{PORT}/api/health", timeout=2) as reply:  # noqa: S310
            return "handbook" in json.load(reply)
    except (OSError, ValueError):
        return False


def port_is_taken() -> bool:
    """Is any program at all listening on our port?"""
    with socket.socket() as probe:
        return probe.connect_ex((HOST, PORT)) == 0


def listener_pids() -> list[int]:
    """Process ids listening on our port. Empty where `lsof` is missing, such as Windows."""
    lsof = shutil.which("lsof")
    if not lsof:
        return []
    command = [lsof, "-t", f"-iTCP:{PORT}", "-sTCP:LISTEN"]
    found = subprocess.run(command, capture_output=True, text=True, check=False)  # noqa: S603
    return [int(line) for line in found.stdout.split()]


def stop_older_copy() -> bool:
    """Ask the running Nora to quit, and report whether the port is free again.

    A copy left running keeps its old code. The page would then talk to a server that
    doesn't know the newest features, so starting Nora always replaces it.
    """
    for pid in listener_pids():
        os.kill(pid, signal.SIGTERM)
    give_up_at = time.monotonic() + STOP_SECONDS
    while port_is_taken():
        if time.monotonic() > give_up_at:
            return False
        time.sleep(0.2)
    return True


def open_when_ready() -> None:
    """Wait for the server to answer, then open the browser. Runs beside the server."""
    for _ in range(60):
        if nora_is_up():
            webbrowser.open(SITE)
            return
        time.sleep(0.5)


def main() -> None:
    """Get the handbook if it is missing, replace an older copy, then start the server."""
    settings = get_settings()
    if not settings.handbook_pdf.exists():
        print("Getting the handbook from Aetna's site.")
    try:
        download.ensure(settings.handbook_pdf, settings.chart_transcripts)
    except download.DownloadError as error:
        raise SystemExit(str(error)) from error
    if nora_is_up():
        print("Nora is already running. Restarting it so you get the newest version.")
        if not stop_older_copy():
            raise SystemExit("Couldn't stop the other copy. Press Control+C in its window first.")
    elif port_is_taken():
        raise SystemExit(f"Another program is using port {PORT}. Close it, then try again.")
    threading.Thread(target=open_when_ready, daemon=True).start()
    if "--trace" not in sys.argv:
        uvicorn.run("nora.main:app", host=HOST, port=PORT)
        return
    phoenix = dashboard.launch()
    os.environ["NORA_TRACING"] = "true"  # read when nora.main is loaded, just below
    # Pressing F5 again stops this copy. Leave by the normal way out, so Phoenix is closed too.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        webbrowser.open(dashboard.SITE)
        uvicorn.run("nora.main:app", host=HOST, port=PORT)
    finally:
        if phoenix:
            phoenix.terminate()


if __name__ == "__main__":
    main()
