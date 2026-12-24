"""Get Aetna's handbook when it is missing. It is their document, so this repo has no copy."""

import hashlib
import json
import logging
import os
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

log = logging.getLogger(__name__)

URL = (
    "https://www.aetnabetterhealth.com/content/dam/aetna/medicaid/illinois/pdf/"
    "ABHIL_Member_Handbook.pdf"
)
# Says plainly what is asking. It names no person, and does not pretend to be a browser.
USER_AGENT = "nora-knows-setup/1.0"
TIMEOUT_S = 60
MAX_BYTES = 50 * 1024 * 1024  # the handbook is about 2 MB
MANUAL_STEPS = f"""\
Download it yourself instead. It takes a minute:
  1. Open this link in your browser and save the PDF:
     {URL}
  2. Run this with the place you saved it, for example:
     .venv/bin/python -m nora.handbook.ingest ~/Downloads/ABHIL_Member_Handbook.pdf"""


class DownloadError(RuntimeError):
    """The handbook could not be put in place. The message says what to do next."""


def ensure(target: Path, transcripts: Path, source: Path | None = None) -> None:
    """Put the handbook at `target`, from `source` if given, or else from Aetna's site.

    A handbook that is already there is kept, unless another file was named.
    """
    if source:
        if not source.is_file():
            raise DownloadError(f"There is no file at {source}.")
        _save(source.read_bytes(), target, transcripts)
    elif not target.exists():
        log.info("The handbook is missing. Downloading it from Aetna's site.")
        _save(_fetch(), target, transcripts)


def _fetch() -> bytes:
    """Download the PDF. Aetna's site often refuses programs, so explain what to do then."""
    request = urllib.request.Request(URL, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as reply:  # noqa: S310 (fixed URL)
            data = reply.read(MAX_BYTES + 1)
            length = reply.headers.get("Content-Length")
    except urllib.error.HTTPError as error:
        raise DownloadError(
            f"Aetna's site refused the download (error {error.code}). It usually lets only "
            f"browsers in.\n{MANUAL_STEPS}"
        ) from error
    except OSError as error:  # no network, or too slow
        raise DownloadError(f"Aetna's site could not be reached.\n{MANUAL_STEPS}") from error
    if len(data) > MAX_BYTES or (length and len(data) != int(length)):
        raise DownloadError(f"The download did not arrive complete.\n{MANUAL_STEPS}")
    return data


def _save(data: bytes, target: Path, transcripts: Path) -> None:
    """Check that this is the edition Nora knows, then save it in one step."""
    if not data.startswith(b"%PDF-"):
        raise DownloadError(f"That file is not a PDF.\n{MANUAL_STEPS}")
    expected = json.loads(transcripts.read_text(encoding="utf-8"))["handbook_sha256"]
    if hashlib.sha256(data).hexdigest() != expected:
        raise DownloadError(
            "That PDF is not the 2026 edition Nora was built for, so her deadline rules and "
            'charts may be wrong for it. See "When the handbook changes" in docs/operations.md.'
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    # Write beside the target and then rename, so a half-written file is never mistaken for it.
    handle, name = tempfile.mkstemp(dir=target.parent, suffix=".part")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(data)
        os.chmod(name, 0o644)  # temporary files start out private to one user
        os.replace(name, target)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise
    log.info("Saved the handbook to %s", target)
