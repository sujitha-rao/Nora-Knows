"""Make a fake microphone recording and webcam video for the live check (macOS only)."""

import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

from letters import draw, jpeg

SPEECH = (
    "Hi Nora. [[slnc 5000]] I got this letter from my health plan. Can you read it, and tell me "
    "how long I have to appeal? [[slnc 18000]] Thanks. How do I get a ride to my doctor? "
    "[[slnc 20000]]"
)


def main(folder: Path) -> None:
    """Write the video of a letter and the recorded questions into `folder`."""
    folder.mkdir(parents=True, exist_ok=True)
    letter = draw(
        "adverse_benefit_determination", date.today() - timedelta(days=8), date(2026, 9, 23)
    )
    frame = letter.crop((60, 60, 1240, 60 + 1180 * 9 // 16)).resize((1280, 720))
    (folder / "camera.mjpeg").write_bytes(jpeg(frame, 85) * 30)
    subprocess.run(
        ["/usr/bin/say", "-o", folder / "voice.wav", "--data-format=LEI16@48000", SPEECH],
        check=True,
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
