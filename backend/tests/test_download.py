"""Getting the handbook. Nothing here goes online."""

import hashlib
import io
import json
import urllib.error

import pytest
from nora.handbook import download
from nora.handbook.download import DownloadError, ensure

PDF = b"%PDF-1.7 a made-up handbook"


@pytest.fixture
def place(tmp_path):
    """Where the handbook goes, and the file that says which edition is expected."""
    transcripts = tmp_path / "charts.json"
    transcripts.write_text(json.dumps({"handbook_sha256": hashlib.sha256(PDF).hexdigest()}))
    return tmp_path / "data" / "handbook.pdf", transcripts


class Reply(io.BytesIO):
    """What the site sends back."""

    headers = {}


def site(monkeypatch, answer):
    """Stand in for Aetna's site, and keep what it was asked."""
    asked = []

    def urlopen(request, timeout):
        """Stand in for the network."""
        asked.append(request)
        if isinstance(answer, Exception):
            raise answer
        return Reply(answer)

    monkeypatch.setattr(download.urllib.request, "urlopen", urlopen)
    return asked


def test_a_missing_handbook_is_downloaded_once(place, monkeypatch):
    """The second start must not ask the site again."""
    asked = site(monkeypatch, PDF)
    ensure(*place)
    ensure(*place)
    assert place[0].read_bytes() == PDF
    assert len(asked) == 1
    assert asked[0].get_header("User-agent") == "nora-knows-setup/1.0"  # nothing personal


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (urllib.error.HTTPError(download.URL, 403, "", {}, None), "refused.*403"),
        (TimeoutError(), "could not be reached"),
        (b"<html>Access Denied</html>", "not a PDF"),
        (b"%PDF-1.7 another year", "not the 2026 edition"),
    ],
)
def test_a_failed_download_saves_nothing_and_says_what_to_do(place, monkeypatch, answer, message):
    """A wrong file would quietly give wrong answers."""
    site(monkeypatch, answer)
    with pytest.raises(DownloadError, match=message) as error:
        ensure(*place)
    assert not place[0].exists()
    assert download.URL in str(error.value) or "docs/operations.md" in str(error.value)


def test_a_cut_off_download_is_noticed(place, monkeypatch):
    """The site says how long the file is, so a short one is not complete."""
    monkeypatch.setattr(Reply, "headers", {"Content-Length": "999"})
    site(monkeypatch, PDF)
    with pytest.raises(DownloadError, match="complete"):
        ensure(*place)


def test_a_file_saved_by_hand_can_be_used(place, tmp_path):
    """The way in when the site refuses."""
    saved = tmp_path / "ABHIL_Member_Handbook.pdf"
    saved.write_bytes(PDF)
    ensure(*place, saved)
    assert place[0].read_bytes() == PDF
    assert [p.name for p in place[0].parent.iterdir()] == ["handbook.pdf"]  # no leftovers
    with pytest.raises(DownloadError, match="no file"):
        ensure(*place, tmp_path / "nowhere.pdf")
