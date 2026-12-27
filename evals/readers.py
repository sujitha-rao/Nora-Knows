"""Compare Nora's reading of hard PDFs with Docling's. Run: python evals/readers.py [--scans]

    python evals/readers.py                            Nora's reader alone. Free
    python evals/readers.py --scans                    also rough scans (about 15 cents at OpenAI)
    python evals/readers.py --docling PATH/bin/python  also Docling, from an environment of its own

Docling is only compared here. Nora does not use it, and it is not one of her packages.
"""

import argparse
import asyncio
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from hard_pdfs import HardPdf, all_hard
from nora.config import get_settings
from nora.documents.limits import Limits
from nora.documents.reader import Reader
from nora.documents.scans import ScanReader
from nora.handbook.models import normalize
from nora.openai_client import make_client
from nora.spending import Budget

# Runs inside Docling's own environment, one PDF at a time so that it fits in 8 GB of memory.
# Loading its models is timed apart from reading.
DOCLING = """
import json, pathlib, sys, time
from docling.datamodel.base_models import InputFormat
from docling.datamodel.settings import settings
from docling.document_converter import DocumentConverter
settings.perf.page_batch_size = 1
converter = DocumentConverter()
converter.initialize_pipeline(InputFormat.PDF)
started = time.perf_counter()
text = converter.convert(sys.argv[1]).document.export_to_markdown()
pathlib.Path(sys.argv[2]).write_text(json.dumps([text, time.perf_counter() - started]))
"""


# Few threads, and no graphics chip, which on some Macs is too old for what Docling asks of it.
MODEST = {"OMP_NUM_THREADS": "2", "DOCLING_NUM_THREADS": "2", "DOCLING_DEVICE": "cpu"}


def plain(text: str) -> str:
    """Only letters, digits and signs that matter, so that layout marks count for nothing."""
    text = re.sub(r"&amp;", "&", text)
    text = re.sub(r"<!--.*?-->|[|#*_\\]|-{3,}", " ", text)
    return " ".join(re.sub(r"\s*-\s*", "-", normalize(text)).split())


def score(pdf: HardPdf, text: str) -> dict[str, tuple[int, int]]:
    """How many sentences are whole, and how many rows have all their cells in order."""
    words = plain(text)
    whole = sum(plain(sentence) in words for sentence in pdf.sentences)
    rows = sum(" ".join(plain(cell) for cell in row) in words for row in pdf.rows)
    return {"sentences": (whole, len(pdf.sentences)), "rows": (rows, len(pdf.rows))}


async def nora(pdfs: dict[str, HardPdf]) -> dict[str, tuple[str, float]]:
    """Read each PDF as the server does."""
    settings = get_settings()
    limits = Limits(100, 430_000, 20, settings.max_scanned_pages)
    budget = Budget(settings)
    client = make_client(settings)
    reader, scans = Reader(limits), ScanReader(client, settings, budget) if client else None
    found = {}
    for name, pdf in pdfs.items():
        started = time.perf_counter()
        pages = (await reader.read(pdf.data, scans)).pages
        text = "\n".join(page.text for page in pages.pages)
        found[name] = text, time.perf_counter() - started
    print(f"Spent at OpenAI: ${budget.spent:.3f}")
    return found


def docling(python: str, pdfs: dict[str, HardPdf]) -> dict[str, tuple[str, float]]:
    """Read each PDF with Docling's usual settings. One that it could not finish is left out."""
    found = {}
    with tempfile.TemporaryDirectory() as folder:
        source, result = Path(folder, "source.pdf"), Path(folder, "result.json")
        for name, pdf in pdfs.items():
            source.write_bytes(pdf.data)
            result.unlink(missing_ok=True)
            subprocess.run([python, "-I", "-c", DOCLING, source, result], env=os.environ | MODEST)
            if result.exists():
                found[name] = tuple(json.loads(result.read_text()))
    return found


def show(reader: str, pdfs: dict[str, HardPdf], found: dict, folder: str | None) -> None:
    """Print one reader's scores as table rows, and keep what it read if a folder was named."""
    for name, pdf in pdfs.items():
        if name not in found:
            print(f"| {name} | {reader} | did not finish | did not finish | |", flush=True)
            continue
        text, seconds = found[name]
        shown = [f"{a} of {b}" if b else "none" for a, b in score(pdf, text).values()]
        print(f"| {name} | {reader} | {' | '.join(shown)} | {seconds:.1f} |", flush=True)
        if folder:
            Path(folder, f"{name}-{reader}.txt").write_text(text)


def main() -> None:
    """Read everything with each reader, and print one table."""
    options = argparse.ArgumentParser()
    options.add_argument("--scans", action="store_true")
    options.add_argument("--docling")
    options.add_argument("--save", help="a folder for what each reader made of each PDF")
    options.add_argument("--only", nargs="+", help="the names of the PDFs to read")
    options.add_argument("--docling-only", action="store_true", help="leave out Nora's reader")
    chosen = options.parse_args()
    pdfs = all_hard()
    names = chosen.only or [n for n in pdfs if chosen.scans or not n.endswith("_scan")]
    pdfs = {name: pdfs[name] for name in names}
    print("| PDF | Reader | Whole sentences | Whole table rows | Seconds |")
    print("| --- | --- | --- | --- | --- |", flush=True)
    if not chosen.docling_only:
        show("Nora", pdfs, asyncio.run(nora(pdfs)), chosen.save)
    if chosen.docling:
        for name, pdf in pdfs.items():
            show("Docling", {name: pdf}, docling(chosen.docling, {name: pdf}), chosen.save)


if __name__ == "__main__":
    main()
