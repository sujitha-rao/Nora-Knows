"""Very long made-up PDFs, to see whether the page search finds the right pages.

python evals/long_pdfs.py --pages    only asks if the right pages are found (under 5 cents)
python evals/long_pdfs.py            also answers questions about a PDF of 500 pages (about $3.50)

The PDF is a county's guide to 124 services with much the same words on each, so the right page is
hard to tell from the others. Every fact is random, so nobody can answer from memory. The first test
also hides the real handbook inside the guide and asks the handbook's own questions.
"""

import asyncio
import random
import re
import sys
import time
from io import BytesIO
from pathlib import Path

import yaml
from nora.config import get_settings
from nora.documents.engine import DocumentEngine
from nora.documents.limits import Limits
from nora.documents.reader import Reader
from nora.documents.search import PageSearch, fill
from nora.documents.store import Documents
from nora.documents.worker import reading_size
from nora.handbook.models import Handbook
from nora.openai_client import make_client
from nora.spending import Budget
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate

HERE = Path(__file__).parent
STYLES = getSampleStyleSheet()
AT_ONCE = 6

THINGS = (
    "Kayak rental, Tree removal, Food cart, Street fair, Dog boarding, Beekeeping, Home bakery, "
    "Rooftop garden, Night market, Taxi stand, Bike repair, Community theater, Fishing pier, "
    "Hair salon, Day camp, Antique shop, Swimming pool, Wood stove, Drone flying, Music festival, "
    "Farm stand, Bus shelter, Mural painting, Ice rink, Seed library, Boat storage, Tattoo studio, "
    "Outdoor cinema, Scrap metal, Horse stable, Coin laundry"
).split(", ")
KINDS = ["permit", "license", "grant", "inspection"]
LEFT_OUT = "refund"  # the one fact that some services don't have


def _filler(rng: random.Random, name: str) -> str:
    """A paragraph with nothing that a question asks for."""
    starts = ["The county board", "A visitor to the office", "The review team", "Each clerk",
              "The records room", "A field officer"]  # fmt: skip
    verbs = ["keeps notes about", "answers letters about", "holds public meetings about",
             "prints posters about", "trains new staff in", "files reports on"]  # fmt: skip
    ends = ["so that neighbors know what to expect.", "in every season of the year.",
            "and shares them with nearby towns.", "after hearing from local groups.",
            "to keep the work fair and open.", "with help from volunteers."]  # fmt: skip
    return " ".join(
        f"{rng.choice(starts)} {rng.choice(verbs)} the {name.lower()} {rng.choice(ends)}"
        for _ in range(8)
    )


def guide() -> tuple[bytes, list[dict]]:
    """The county's guide, and for each service its facts with the page that has each."""
    rng, services, story = random.Random(11), [], []
    names = [f"{thing} {kind}" for thing in THINGS for kind in KINDS]
    rng.shuffle(names)
    page = 1
    for place, name in enumerate(names):
        low, facts = name.lower(), {}
        fee, days, age = rng.randrange(41, 990), rng.randrange(6, 95), rng.randrange(19, 60)
        room, back = rng.randrange(100, 999), rng.randrange(5, 95)
        person = f"{rng.choice(['Ada', 'Bo', 'Cy', 'Dee', 'Eli', 'Fay'])} {rng.choice(['Marsh', 'Okoro', 'Lind', 'Reyes', 'Tan', 'Novak'])}"  # noqa: E501
        parts = [
            [f"The {low} costs ${fee} for each year. Payment is by card or check.",
             f"Send the {low} form at least {days} days before the work begins."],
            [f"An applicant for the {low} must be {age} years of age or older.",
             f"Bring the form to room {room}, where {person} is in charge of the {low}."],
            [f"When a {low} is withdrawn, {back} percent of the payment is returned."]
            if place % 3 else [f"A {low} may be withdrawn in writing at any time."],
            [f"Complaints about the {low} are heard on weekdays."],
        ]  # fmt: skip
        facts = {"fee": (str(fee), page), "days": (str(days), page), "age": (str(age), page + 1)}
        facts |= {"room": (str(room), page + 1), "person": (person, page + 1)}
        if place % 3:
            facts[LEFT_OUT] = (str(back), page + 2)
        services.append({"name": name, "low": low, "facts": facts})
        for number, sentences in enumerate(parts):
            story.append(Paragraph(name if not number else f"{name}, part {number + 1}",
                                   STYLES["Heading1"]))  # fmt: skip
            lines = [_filler(rng, name) for _ in range(5)]
            for sentence in sentences:
                lines.insert(rng.randrange(len(lines)), sentence)
            story += [Paragraph(line, STYLES["BodyText"]) for line in lines]
            story.append(PageBreak())
            page += 1
    out = BytesIO()
    SimpleDocTemplate(out, pagesize=letter).build(story)
    return out.getvalue(), services


# Asked in other words than the guide uses, and in other languages. "?" is the service.
ASK = {
    "fee": ["How much will I pay for a ?", "¿Cuánto cuesta? (?)", "What's the price of the ?"],
    "days": ["How early do I need to apply for the ?", "What is the deadline for ? paperwork?"],
    "age": ["Is there a minimum age for the ?", "Can a teenager get the ?"],
    "room": ["Where in the building do I take my ? application?"],
    "person": ["Who handles the ?", "Кто отвечает за это: ??"],
    LEFT_OUT: ["If I cancel my ?, do I get money back? How much?"],
}  # fmt: skip


def questions(services: list[dict], count: int, seed: int) -> list[dict]:
    """Some questions about random services. Those without an answer have no `must`."""
    rng, asked = random.Random(seed), []
    for service in rng.sample(services, count):
        fact = rng.choice([*ASK])
        words = rng.choice(ASK[fact])
        text = words.replace("(?)", f"({service['low']})")
        if "(" not in words:
            text = text.replace("?", service["low"], 1)
        right = service["facts"].get(fact)
        asked.append(
            {"q": text, "must": right and right[0], "page": right and [right[1]], "fact": fact}
        )
    return asked


def unknown(services: list[dict]) -> list[dict]:
    """Questions that the guide can't answer, though it answers the same for other services."""
    without = [s["low"] for s in services if LEFT_OUT not in s["facts"]][:12]
    asked = [f"If I cancel my {name}, what share of my payment do I get back?" for name in without]
    asked += [
        "How much does a karaoke permit cost?",
        "Who is in charge of the wedding chapel license?",
        "How many days ahead must I apply for a petting zoo inspection?",
        "What is the county's phone number?",
        "What is the fine for having no kayak rental permit?",
        "¿Cuánto cuesta la licencia para una farmacia?",
    ]
    return [{"q": q, "must": None, "page": None} for q in asked]


def _handbook_questions() -> list[dict]:
    """Every question about the handbook that has a page to find."""
    files = ("questions.yaml", "held_out.yaml")
    cases = [case for file in files for case in yaml.safe_load((HERE / file).read_text())]
    return [case for case in cases if case.get("page") and not case.keys() & {"history", "passage"}]


async def find_pages(client, settings) -> bool:
    """Count how often the pages that are read hold a page with the answer."""
    data, services = guide()
    limits = Limits(settings.max_pdf_pages, settings.max_pdf_characters, 20)
    started = time.perf_counter()
    found = (await Reader(limits).read(data)).pages
    print(f"guide: {len(found.pages)} pages, {len(data) / 1e6:.1f} MB, "
          f"{sum(reading_size(p.text) for p in found.pages):,} characters, "
          f"read in {time.perf_counter() - started:.1f} s")  # fmt: skip
    book = Handbook.load(settings.handbook_json)
    room = settings.max_pdf_pages - len(book.pages)
    at = room // 2  # the handbook begins after this many pages
    mixed = [*found.pages[:at], *book.pages, *found.pages[at:room]]
    hidden = Handbook(
        title="",
        sha256="",
        pages=[
            page.model_copy(update={"pdf_page": number, "printed_page": number})
            for number, page in enumerate(mixed, 1)
        ],
    )  # fmt: skip
    shift = {p.printed_page or "cover": at + n for n, p in enumerate(book.pages, 1)}
    cases = [case | {"page": [shift[p] for p in case["page"]]} for case in _handbook_questions()]
    known = [case for case in questions(services, 100, 3) if case["page"]]
    good = True
    for name, pages, asked in [("guide", found, known), ("hidden handbook", hidden, cases)]:
        good &= await _count(client, settings, name, pages, asked)
    return good


async def _count(client, settings, name: str, pages: Handbook, asked: list[dict]) -> bool:
    """Rank the pages for each question, and print how many are found on each look."""
    budget = Budget(settings)
    search = PageSearch(client, settings, budget)
    started = time.perf_counter()
    index = await search.index(pages)
    print(f"{name}: index {time.perf_counter() - started:.1f} s, ${budget.spent:.4f}")
    sizes = [reading_size(p.text) for p in pages.pages]
    gate = asyncio.Semaphore(AT_ONCE)

    async def one(case: dict) -> int:
        """Which look finds a page with the answer: 1, 2, or 3 for none."""
        async with gate:
            ranked = await search.rank(index, [case["q"]])
        read: set[int] = set()
        looks = (settings.first_look_characters, settings.second_look_characters)
        for look, size in enumerate(looks, 1):
            read |= {*fill([p for p in ranked if p not in read], sizes, size, front=look == 1)}
            if any(page - 1 in read for page in case["page"]):
                return look
        return 3

    looks = await asyncio.gather(*(one(case) for case in asked))
    print(f"{name}: {looks.count(1)} of {len(looks)} at the first look, "
          f"{looks.count(2)} at the second, {looks.count(3)} never")  # fmt: skip
    for case, look in zip(asked, looks, strict=True):
        if look > 1:
            print(f"   look {look}: {case['q']}")
    return 3 not in looks


async def answers(client, settings) -> bool:
    """Ask about the guide, just as the server would, and grade with code."""
    data, services = guide()
    limits = Limits(settings.max_pdf_pages, settings.max_pdf_characters, 20)
    pages = (await Reader(limits).read(data)).pages
    budget = Budget(settings.model_copy(update={"daily_budget_usd": 0}))
    engine = DocumentEngine(client, settings, budget)
    document = Documents(3600).add("evals", pages, await engine.prepare(pages, lambda *_: None))
    gate, asked = asyncio.Semaphore(AT_ONCE), questions(services, 20, 8) + unknown(services)

    async def one(case: dict) -> tuple[bool, str]:
        """Ask one question. Without an answer in the guide, only "not in here" is right."""
        async with gate:
            started = time.perf_counter()
            answer = await engine.ask(document, case["q"], [])
            seconds = time.perf_counter() - started
        if case["must"]:
            # The guide writes names in Latin letters, and an answer in Russian may not.
            said = answer.answer + " ".join(c.quote for c in answer.citations)
            right = re.search(rf"\b{re.escape(case['must'])}\b", said) is not None
            right &= answer.verified and any(c.pdf_page in case["page"] for c in answer.citations)
        else:
            # It may offer what it does know, but must say that this isn't there.
            right = answer.status == "not_in_handbook" and answer.verified
        ok, kind = "ok  " if right else "FAIL", "known" if case["must"] else "unknown"
        read = f"{seconds:4.1f} s {answer.pages_read} pages"
        return (
            right,
            f"{ok} {kind:7} {read}  {case['q']} -> {answer.answer[:140]!r}",
        )

    results = await asyncio.gather(*(one(case) for case in asked))
    for _, line in sorted(results):
        print(line)
    for kind in ("known", "unknown"):
        some = [
            right
            for (right, _), c in zip(results, asked, strict=True)
            if bool(c["must"]) == (kind == "known")
        ]  # noqa: E501
        print(f"{kind}: {sum(some)} of {len(some)} right")
    print(f"${budget.spent:.2f} for {len(asked)} questions")
    return all(right for right, _ in results)


async def main() -> None:
    """Run what was asked for, and end with an error if anything failed."""
    settings = get_settings()
    work = find_pages if "--pages" in sys.argv[1:] else answers
    if not await work(make_client(settings), settings):
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
