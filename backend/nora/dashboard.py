"""Run the Arize Phoenix dashboard on this computer only. Run: python -m nora.dashboard

Phoenix lives in its own folder, .phoenix, because it needs far more packages than Nora does.
"""

import os
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser

from nora.config import ROOT

VERSION = "23.2.0"
HOST, PORT = "127.0.0.1", 6006
SITE = f"http://localhost:{PORT}"
FOLDER = ROOT / ".phoenix"
PROGRAM = FOLDER / "venv" / "bin" / "phoenix"
KEEP_DAYS = 7

# Only this computer can open it, it contacts nobody, and old traces are deleted.
PRIVATE = {
    "PHOENIX_HOST": HOST,
    "PHOENIX_PORT": str(PORT),
    "PHOENIX_WORKING_DIR": str(FOLDER / "data"),
    "PHOENIX_TELEMETRY_ENABLED": "false",
    "PHOENIX_ALLOW_EXTERNAL_RESOURCES": "false",
    "PHOENIX_DISABLE_AGENT_ASSISTANT": "true",
    "PHOENIX_ENABLE_MCP_SERVER": "false",
    "PHOENIX_DEFAULT_RETENTION_POLICY_DAYS": str(KEEP_DAYS),
}


def is_up() -> bool:
    """Is Phoenix answering on its port?"""
    try:
        with urllib.request.urlopen(f"http://{HOST}:{PORT}/arize_phoenix_version", timeout=2) as r:  # noqa: S310
            return r.status == 200
    except OSError:
        return False


def install() -> None:
    """Install Phoenix into its own folder. Needed once, and takes about 800 MB."""
    print(f"Installing the Phoenix dashboard {VERSION} (once, about a minute).")
    folder = FOLDER / "venv"
    subprocess.run([sys.executable, "-m", "venv", folder], check=True)  # noqa: S603
    subprocess.run(  # noqa: S603
        [folder / "bin" / "pip", "install", "--quiet", f"arize-phoenix=={VERSION}"], check=True
    )


def launch() -> subprocess.Popen | None:
    """Start Phoenix and wait until it answers. Returns None if it was already running."""
    if is_up():
        return None
    with socket.socket() as probe:
        if probe.connect_ex((HOST, PORT)) == 0:
            raise SystemExit(f"Another program is using port {PORT}. Close it, then try again.")
    if not PROGRAM.exists():
        install()
    (FOLDER / "data").mkdir(parents=True, exist_ok=True)
    # Phoenix has no use for the OpenAI key, so it doesn't get it.
    env = {k: v for k, v in os.environ.items() if k != "OPENAI_API_KEY"} | PRIVATE
    with (FOLDER / "phoenix.log").open("w") as output:
        running = subprocess.Popen(  # noqa: S603
            [PROGRAM, "serve"], env=env, stdout=output, stderr=subprocess.STDOUT
        )
    for _ in range(120):
        if is_up():
            print(f"Phoenix dashboard: {SITE}")
            return running
        if running.poll() is not None:
            break
        time.sleep(0.5)
    running.terminate()
    raise SystemExit(f"Phoenix didn't start. See {FOLDER / 'phoenix.log'}")


def main() -> None:
    """Run the dashboard by itself, for looking at earlier traces."""
    running = launch()
    webbrowser.open(SITE)
    if running:
        try:
            running.wait()
        except KeyboardInterrupt:
            running.terminate()


if __name__ == "__main__":
    main()
