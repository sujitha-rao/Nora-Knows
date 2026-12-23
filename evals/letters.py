"""Draw made-up letters and photograph-like versions of them for testing."""

import io
import random
import textwrap
from datetime import date

from PIL import Image, ImageDraw, ImageFilter, ImageFont

BODIES = {
    "adverse_benefit_determination": (
        "NOTICE OF ADVERSE BENEFIT DETERMINATION",
        "We reviewed a request from your provider dated {request} for 12 physical therapy visits. "
        "We have decided to deny this request because the records we received do not show that the "
        "visits are medically necessary. You have the right to appeal this decision.",
    ),
    "appeal_decision_notice": (
        "APPEAL DECISION NOTICE",
        "You filed an appeal on {request} about a denied knee brace. We completed our review of "
        "your appeal and we are upholding our original decision. The knee brace is still denied. "
        "You may ask for a State Fair Hearing.",
    ),
    "other": (
        "TIME FOR YOUR YEARLY CHECKUP",
        "Our records from {request} show you are due for a wellness visit. Please call your doctor "
        "to make an appointment. There is no cost to you.",
    ),
}


def font(size: int) -> ImageFont.FreeTypeFont:
    """The font that comes with Pillow, so letters look the same on every computer."""
    return ImageFont.load_default(size)


def draw(kind: str, letter_date: date, request_date: date) -> Image.Image:
    """Draw one fictional letter as a clean page."""
    title, body = BODIES[kind]
    page = Image.new("RGB", (1275, 1650), "white")
    pen = ImageDraw.Draw(page)
    pen.text((110, 90), "Sample Health Plan (fictional)", "black", font(34))
    pen.text(
        (110, 210), f"{letter_date:%B} {letter_date.day}, {letter_date.year}", "black", font(28)
    )
    pen.text(
        (110, 290), "Jordan Example\n100 Sample Street\nSpringfield, IL 00000", "black", font(28)
    )
    pen.text((110, 460), "Member ID: 000000000    Date of birth: 01/01/1980", "black", font(26))
    pen.text((110, 560), title, "black", font(34))
    text = body.format(request=f"{request_date:%m/%d/%Y}")
    pen.multiline_text((110, 650), textwrap.fill(text, 68), "black", font(28), spacing=14)
    pen.text((110, 1500), "SAMPLE. Not a real letter.", "gray", font(26))
    return page


def photograph(page: Image.Image, difficulty: str, seed: int) -> Image.Image:
    """Tilt, soften and dim the page, on a table, as a phone or webcam would see it."""
    if difficulty == "clean":
        return page
    rng = random.Random(seed)
    angle, blur, width = {"photo": (5, 0.8, 1500), "webcam": (8, 1.1, 1280)}[difficulty]
    table = Image.new("RGB", (1700, 2000), (92, 74, 60))
    table.paste(page, (210, 170))
    table = table.rotate(rng.uniform(-angle, angle), Image.BICUBIC, fillcolor=(92, 74, 60))
    if difficulty == "webcam":  # landscape frame showing the top of the letter
        table = table.crop((150, 200, 1550, 987))
    table.thumbnail((width, width))
    table = table.filter(ImageFilter.GaussianBlur(blur))
    return table.point(lambda v: int(v * 0.8 + 12))


def jpeg(image: Image.Image, quality: int = 70) -> bytes:
    """Save as JPEG, as a phone or browser would send it."""
    out = io.BytesIO()
    image.save(out, "JPEG", quality=quality)
    return out.getvalue()
