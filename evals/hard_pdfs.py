"""Made-up PDFs that are hard to read: columns, long tables, footnotes and rough scans.

Each comes with what a careful person would read in it, so readers can be scored without a model.
"""

import random
from dataclasses import dataclass, field
from io import BytesIO

import pypdfium2
from PIL import Image, ImageFilter
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    LongTable,
    PageTemplate,
    Paragraph,
    Spacer,
    TableStyle,
)

STYLES = getSampleStyleSheet()
BODY, TITLE = STYLES["BodyText"], STYLES["Heading2"]
NARROW = ParagraphStyle("narrow", BODY, fontSize=9, leading=11, alignment=4)  # 4 is justified
CELL = ParagraphStyle("cell", BODY, fontSize=9, leading=11)
NOTE_SIZE = 7


@dataclass
class HardPdf:
    """A PDF, its sentences, and the rows of its tables with every cell in order."""

    data: bytes
    sentences: list[str]
    rows: list[list[str]] = field(default_factory=list)


# --- A newsletter in three columns, with a line at the top and foot of every page ---

NEWS = {
    "Pool closes for repairs": [
        "The Harbor Street pool closes on March 3 and opens again on May 19.",
        "Workers will replace the heating pipes, which are 41 years old. The repair costs "
        "$218,000, and the city pays two thirds of it.",
        "Swim lessons move to the Elm Road school until the pool is open. Lessons there start at "
        "4:15 in the afternoon, not at 3:30.",
    ],
    "New hours at the library": [
        "From February the library stays open until 9 at night on Tuesdays and Thursdays.",
        "It closes on Mondays instead. Books that are due on a Monday can come back on Tuesday "
        "without a fine.",
        "The reading room upstairs seats 36 people. Groups of more than six should book it at "
        "least three days ahead.",
    ],
    "Parking on Mill Lane": [
        "Mill Lane becomes a one-way street on April 7. Cars may enter only from the north end.",
        "People who live there can ask for a permit, which costs $15 a year for the first car and "
        "$60 for a second one.",
        "Visitors may park for two hours. The fine for staying longer rises from $25 to $40.",
    ],
    "Volunteers wanted": [
        "The spring clean-up is on Saturday, April 25, from 8 in the morning until noon.",
        "Bring gloves and a hat. Bags, rakes and lunch are free, and children under 12 must come "
        "with an adult.",
        "Last year 312 volunteers filled 940 bags. The river path took the longest, so this year "
        "two teams will start there.",
        "To sign up, visit the office on Oak Street by April 18.",
    ],
    "Bus 14 changes its route": [
        "Bus 14 no longer stops at the station. The closest stop is now Pine Square, a four minute "
        "walk away.",
        "The bus runs every 20 minutes on weekdays and every 35 minutes on weekends.",
        "Older riders and students still pay half, which is $1.10 for one trip.",
    ],
}  # fmt: skip


def newsletter() -> HardPdf:
    """Short lines in three columns. Read straight across, every sentence would be broken."""
    out = BytesIO()

    def edges(page, document):
        """The line that every page repeats, and its number."""
        page.setFont("Helvetica", 8)
        page.drawString(54, 752, "Harbor Street News")
        page.drawRightString(558, 752, "Winter issue")
        page.drawCentredString(306, 30, f"Page {document.page}")

    document = BaseDocTemplate(out, pagesize=letter)
    first = [Frame(48 + n * 174, 390, 168, 340) for n in range(3)]
    document.addPageTemplates(PageTemplate(frames=first, onPage=edges))
    story: list = []
    for title, lines in NEWS.items():
        story.append(Paragraph(title, TITLE))
        story += [Paragraph(line, NARROW) for line in lines]
        story.append(Spacer(1, 8))
    document.build(story)
    return HardPdf(out.getvalue(), [line for lines in NEWS.values() for line in lines])


# --- A price list that runs over several pages, without lines between its columns ---


def price_rows() -> list[list[str]]:
    """Eighty parts with prices that are easy to mix up."""
    rng = random.Random(11)
    kinds = ["Hinge", "Bracket", "Valve", "Gasket", "Bolt set", "Filter", "Cable", "Clamp"]
    metals = ["brass", "steel", "copper", "zinc", "nylon"]
    rows = []
    for number in range(80):
        cost = rng.randint(300, 9900) / 100
        rows.append(
            [
                f"P-{1040 + 7 * number}",
                f"{kinds[number % 8]}, {metals[number % 5]}",
                f"{rng.randint(1, 60)} days",
                f"${cost:.2f}",
                f"${cost * 0.85:.2f}",
            ]
        )
    return rows


def price_list() -> HardPdf:
    """One table over three pages. Its headings are repeated, and only lines run across."""
    head = ["Part", "Description", "Ready in", "Price", "Price for 10 or more"]
    rows, out = price_rows(), BytesIO()
    document = BaseDocTemplate(out, pagesize=letter)
    document.addPageTemplates(PageTemplate(frames=Frame(54, 54, 504, 684)))
    table = LongTable([head, *rows], colWidths=[60, 150, 70, 80, 120], repeatRows=1)
    table.setStyle(
        TableStyle(
            [("LINEBELOW", (0, 0), (-1, 0), 1, colors.black), ("FONTSIZE", (0, 0), (-1, -1), 9)]
        )
    )
    document.build([Paragraph("Larkfield Hardware price list", TITLE), table])
    return HardPdf(out.getvalue(), [], rows)


# --- A travel policy with wrapped cells, a table over a page break, and footnotes ---

POLICY = [
    "Every trip needs approval before anything is booked.<super>1</super>",
    "Trains come before flights when the ride takes under four hours.<super>2</super>",
    "Send receipts within 21 days of coming home. Later ones are paid only with a reason in "
    "writing.",
]  # fmt: skip
NOTES = [
    "1 Trips under $150 in total need no approval.",
    "2 Staff who can't sit for long may fly. A doctor's note is not needed.",
    "3 Tokyo, Oslo and Zurich have a limit of $310 a night.",
]
LIMITS = [
    ["What", "Limit", "What to know"],
    ["Hotel", "$185 a night (3)", "Book through the travel desk. Rooms with a kitchen are allowed "
     "for stays of seven nights or longer."],
    ["Meals", "$62 a day", "On the first and last day of a trip the limit is $46. Alcohol is never "
     "paid."],
    ["Taxi", "$40 a ride", "Only when no bus or train runs, or after 10 at night."],
    ["Rental car", "$75 a day", "Needs approval from the head of the department. Fuel is paid "
     "apart from this limit."],
    ["Parking", "$25 a day", "Airport parking is paid for up to five days."],
    ["Laundry", "$30 a week", "Only on trips of more than six nights."],
    ["Internet", "$12 a day", "Paid only when the hotel doesn't include it."],
    ["Baggage", "One bag each way", "A second bag is paid when it holds work equipment."],
    ["Tips", "15 percent", "Tips count towards the limit for meals."],
    ["Phone calls", "$20 a trip", "Calls home are included. Bring your work phone when you have "
     "one."],
]  # fmt: skip


def travel_policy() -> HardPdf:
    """Cells of several lines, and small footnotes that change what the table says."""
    out = BytesIO()

    def notes(page, document):
        """The footnotes, under a short line."""
        page.line(72, 96, 200, 96)
        page.setFont("Helvetica", NOTE_SIZE)
        for row, note in enumerate(NOTES if document.page == 1 else []):
            page.drawString(72, 84 - 10 * row, note)
        page.setFont("Helvetica", 9)
        page.drawRightString(540, 40, f"Travel policy, page {document.page}")

    document = BaseDocTemplate(out, pagesize=letter)
    document.addPageTemplates(PageTemplate(frames=Frame(66, 110, 480, 240), onPage=notes))
    cells = [[Paragraph(cell, CELL) for cell in row] for row in LIMITS]
    table = LongTable(cells, colWidths=[80, 100, 270], repeatRows=1)
    grid = [("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]
    table.setStyle(TableStyle(grid))
    text = [Paragraph(line, BODY) for line in POLICY]
    document.build([Paragraph("Travel policy", TITLE), *text, Spacer(1, 8), table])
    sentences = [line.split("<")[0] for line in POLICY] + NOTES
    return HardPdf(out.getvalue(), sentences, LIMITS[1:])


# --- A menu of classes: cells of several lines, and no lines drawn between them ---

CLASSES = [
    ["Class", "When", "Cost", "What to bring"],
    ["Watercolor for beginners", "Mondays, 6 to 8 in the evening", "$84 for six weeks",
     "Paper and two brushes. Paint is supplied."],
    ["Bread baking", "First Saturday of the month, 9 to 1", "$45 each time",
     "An apron and a box to carry two loaves home."],
    ["Bicycle repair", "Wednesdays, 7 to 9 in the evening", "$30 for three weeks",
     "Your own bicycle. Tools stay in the workshop."],
    ["Spanish, second year", "Tuesdays and Thursdays, noon to 1", "$120 for ten weeks",
     "The blue workbook, which costs $18 at the desk."],
    ["Chair yoga", "Fridays, 10 to 11 in the morning", "Free for people over 60, or $6",
     "Loose clothes. Chairs are there."],
]  # fmt: skip


def classes() -> HardPdf:
    """Read straight across, the lines of one cell are mixed with those of the next."""
    out = BytesIO()
    document = BaseDocTemplate(out, pagesize=letter)
    document.addPageTemplates(PageTemplate(frames=Frame(54, 54, 504, 684)))
    cells = [[Paragraph(cell, CELL) for cell in row] for row in CLASSES]
    table = LongTable(cells, colWidths=[90, 110, 100, 150])
    table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    document.build([Paragraph("Evening classes", TITLE), table])
    return HardPdf(out.getvalue(), [], CLASSES[1:])


# --- Two columns that the file stores in the wrong order ---


def shuffled() -> HardPdf:
    """The file holds the first line of each column, then the second of each, and so on."""
    out, page_lines = BytesIO(), []
    articles = list(NEWS.values())
    for column, chosen in enumerate((articles[0] + articles[1], articles[2] + articles[4])):
        row = 0
        for sentence in chosen:
            for part in simpleSplit(sentence, "Helvetica", 10, 210):
                page_lines.append((row, column, part))
                row += 1
            row += 0.5
    page = canvas.Canvas(out, pagesize=letter)
    page.setFont("Helvetica", 10)
    for row, column, part in sorted(page_lines):
        page.drawString(60 + 250 * column, 720 - 13 * row, part)
    page.save()
    lines = [line for number in (0, 1, 2, 4) for line in articles[number]]
    return HardPdf(out.getvalue(), lines)


# --- Scans ---


def scanned(original: bytes, rough: bool = True, seed: int = 5) -> bytes:
    """The same PDF as pictures: a little crooked, grey, noisy and squeezed, unless not `rough`."""
    rng, out = random.Random(seed), BytesIO()
    pages = canvas.Canvas(out)
    for page in pypdfium2.PdfDocument(original):
        width, height = page.get_size()
        picture = page.render(scale=150 / 72).to_pil().convert("L")
        if rough:
            tilt = rng.uniform(-1.2, 1.2)
            picture = picture.rotate(tilt, fillcolor=255, resample=Image.Resampling.BICUBIC)
            picture = picture.filter(ImageFilter.GaussianBlur(0.7)).point(lambda v: 30 + v * 0.8)
            picture = Image.blend(picture, Image.effect_noise(picture.size, 30), 0.12)
        squeezed = BytesIO()
        picture.save(squeezed, "JPEG", quality=55 if rough else 90)
        squeezed.seek(0)
        pages.setPageSize((width, height))
        pages.drawInlineImage(Image.open(squeezed), 0, 0, width, height)
        pages.showPage()
    pages.save()
    return out.getvalue()


def all_hard() -> dict[str, HardPdf]:
    """Every hard PDF by name, and then each again as a rough scan."""
    clean = {
        "newsletter": newsletter(),
        "prices": price_list(),
        "policy": travel_policy(),
        "classes": classes(),
        "shuffled": shuffled(),
    }
    scans = {
        f"{name}_scan": HardPdf(scanned(one.data), one.sentences, one.rows)
        for name, one in clean.items()
    }
    return clean | scans
