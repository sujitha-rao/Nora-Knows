"""Draws a scanned page for the model, without the print that a person could not see.

This runs in the worker's process, because the PDF comes from a stranger.
"""

import base64
from io import BytesIO

import pypdfium2
from PIL import Image, ImageChops, ImageFilter

DOTS_PER_POINT = 150 / 72  # enough for 6 point print, even on a rough scan
MAX_SIDE = 2200  # dots, so a page the size of a poster doesn't fill the memory
MIN_CONTRAST = 36  # of 255. Paler print than this is easy to miss, but could hide orders
MIN_HEIGHT = 2.9  # points from the top of a line to its foot, so print of about 3 points goes
CELL = 24  # dots. How finely a line of print is looked at, from left to right
NEAR = 3  # cells. A dot or a dash this close to a tall letter belongs to it


def _without_paper(page: Image.Image) -> Image.Image:
    """Dark print on pure white: shadows, stains and very pale print are gone."""
    small = page.reduce(8).filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(4))
    paper = small.resize(page.size, Image.Resampling.BILINEAR)
    ink = ImageChops.subtract(paper, page)
    return ink.point(lambda dark: 255 if dark < MIN_CONTRAST else max(0, 255 - round(dark * 1.4)))


def _runs(column: bytes) -> list[tuple[int, int]]:
    """Where print starts and ends, going down one narrow strip of the page."""
    found, start = [], None
    for row, ink in enumerate(column):
        if ink and start is None:
            start = row
        elif not ink and start is not None:
            found.append((start, row))
            start = None
    return [*found, (start, len(column))] if start is not None else found


def _without_tiny_print(page: Image.Image, dots_per_point: float) -> Image.Image:
    """Wipe out lines of print that nobody could read on paper. The model could."""
    width, height = page.size
    columns = -(-width // CELL)
    ink = page.point(lambda shade: 255 if shade < 255 else 0)
    # One dot for each cell of a row, dark if anything in the cell is.
    padded = Image.new("L", (columns * CELL, height))
    padded.paste(ink)
    cells = padded.resize((columns, height), Image.Resampling.BOX).point(lambda v: 255 if v else 0)
    turned = cells.transpose(Image.Transpose.TRANSPOSE).tobytes()  # a strip after a strip
    strips = [_runs(turned[c * height : (c + 1) * height]) for c in range(columns)]
    least = MIN_HEIGHT * dots_per_point
    tall = [[run for run in strip if run[1] - run[0] >= least] for strip in strips]
    for column, strip in enumerate(strips):
        beside = [run for near in tall[max(0, column - NEAR) : column + NEAR + 1] for run in near]
        for top, bottom in strip:
            if not any(top < other[1] and other[0] < bottom for other in beside):
                page.paste(255, (column * CELL, top, min(width, (column + 1) * CELL), bottom))
    return page


def draw(pdf: pypdfium2.PdfDocument, number: int) -> str:
    """One page as a JPEG in base64. `number` counts from 1."""
    page = pdf[number - 1]
    try:
        scale = min(DOTS_PER_POINT, MAX_SIDE / max(page.get_size()))
        bitmap = page.render(scale=scale, grayscale=True)
        image = bitmap.to_pil().convert("L")
        bitmap.close()
    finally:
        page.close()
    image = _without_tiny_print(_without_paper(image), scale)
    out = BytesIO()
    image.save(out, "JPEG", quality=85)
    return base64.b64encode(out.getvalue()).decode()
