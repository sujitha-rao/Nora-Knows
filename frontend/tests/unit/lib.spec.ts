/** Logic that needs no browser: conversation, quotes, selection and tools. */

import { expect, test } from "@playwright/test";
import type { DeadlineCard, LetterResult } from "../../src/lib/api";
import { sharpness } from "../../src/lib/camera";
import { add, addSpeech, describeLetter, toHistory, type Message } from "../../src/lib/conversation";
import { findPieces } from "../../src/lib/highlight";
import { LiveSession } from "../../src/lib/live";
import { pickVoice } from "../../src/lib/speech";
import { sentenceAt, type Piece } from "../../src/lib/selection";
import { runTool, type ToolContext } from "../../src/lib/tools";

const card: DeadlineCard = {
  letter_type: "adverse_benefit_determination",
  letter_date: "2026-12-15",
  letter_date_text: "Tuesday, December 15, 2026",
  today: "2026-12-23",
  caution: "",
  deadlines: [
    {
      key: "appeal", title: "File an appeal", due: "2027-02-13", due_text: "Saturday, February 13, 2027",
      days_left: 52, status: "open", falls_on_weekend: true, rule_days: 60, page: 44, quote: "", note: "",
    },
  ],
};
const letter: LetterResult = {
  letter: {
    readable: true, letter_type: "adverse_benefit_determination", letter_date: "2026-12-15",
    date_as_printed: "12/15/2026", decision: "Therapy was denied.", waiver_services: false,
  },
  deadlines: card,
  problem: null,
};

test("speech fragments join until the speaker changes", () => {
  let all: Message[] = [];
  all = addSpeech(all, "user", " What");
  all = addSpeech(all, "user", " is covered?");
  all = addSpeech(all, "nora", "Let me check.");
  expect(all.map((m) => [m.role, m.text])).toEqual([
    ["user", "What is covered?"],
    ["nora", "Let me check."],
  ]);
});

test("a card that lands mid-sentence does not split what the member said", () => {
  let all = addSpeech([], "user", "I got this");
  all = add(all, { role: "nora", text: "Read it.", channel: "photo", letter });
  all = addSpeech(all, "user", " letter today");
  expect(all.map((m) => m.text)).toEqual(["I got this letter today", "Read it."]);
});

test("history carries on-screen dates and skips problems", () => {
  let all = add([], { role: "nora", text: "Read it.", channel: "photo", letter });
  all = add(all, { role: "nora", text: "Server down", channel: "typed", problem: true });
  const history = toHistory(all);
  expect(history).toHaveLength(1);
  expect(history[0]!.text).toContain("by Saturday, February 13, 2027");
});

test("an unreadable letter asks for a better photo", () => {
  const blurry = { ...letter, deadlines: null, letter: { ...letter.letter, readable: false } };
  expect(describeLetter(blurry)).toContain("good light");
});

test("a quote is found across line breaks and curly quotes", () => {
  const pieces = ["You’ll get ", "a ride", "", "within two", " days. Then rest."];
  const found = findPieces(pieces, "you'll get a ride within two days");
  expect(found.map((m) => m.index)).toEqual([0, 1, 3, 4]);
  expect(found[0]).toMatchObject({ start: 0, end: "You’ll get".length });
  expect(pieces[4]!.slice(found[3]!.start, found[3]!.end)).toBe("days"); // stops before "Then rest."
  expect(findPieces(pieces, "not here at all")).toEqual([]);
});

test("sharp frames score higher than flat ones", () => {
  const flat = new Uint8ClampedArray(64).fill(120);
  const edges = flat.map((_, i) => (Math.floor(i / 4) % 2 ? 255 : 0));
  expect(sharpness(edges, 4)).toBeGreaterThan(sharpness(flat, 4));
});

/** A tool context where everything works, with any part replaced. */
const context = (changes: Partial<ToolContext>): ToolContext => ({
  api: { letter: async () => letter, deadlines: async () => card } as unknown as ToolContext["api"],
  history: () => [],
  passage: () => null,
  language: () => null,
  photo: async () => new Blob(["x"]),
  showAnswer: () => {},
  showLetter: () => {},
  showDeadlines: () => {},
  ...changes,
});

test("read_letter shows the letter and returns exact dates", async () => {
  const shown: LetterResult[] = [];
  const result = await runTool("read_letter", "{}", context({ showLetter: (l) => shown.push(l) }));
  expect(shown).toEqual([letter]);
  expect(JSON.stringify(result)).toContain("February 13, 2027");
});

test("a spoken question carries the highlighted words", async () => {
  const passage = { page: 34, text: "Curb-to-curb service" };
  const sent: unknown[] = [];
  const ask = async (...args: unknown[]) => {
    sent.push(...args);
    return { status: "answered", answer: "", citations: [] };
  };
  const changes = { api: { ask } as unknown as ToolContext["api"], passage: () => passage, language: () => "Polish" };
  await runTool("ask_handbook", '{"question":"What is this?"}', context(changes));
  expect(sent).toEqual(["What is this?", [], passage, "Polish"]);
});

test("tools explain failures instead of throwing", async () => {
  expect(await runTool("read_letter", "{}", context({ photo: async () => null }))).toHaveProperty("error");
  expect(await runTool("ask_handbook", "{bad", context({}))).toHaveProperty("error");
  expect(await runTool("delete_everything", "{}", context({}))).toHaveProperty("error");
});

test("a repeated tool call runs once", async () => {
  let calls = 0;
  const live = new LiveSession(async () => ({ sdp: "", max_seconds: 1 }), {
    onState: () => {},
    onSpeech: () => {},
    onAudio: () => {},
    onTool: async () => ({ n: ++calls }),
  });
  const event = {
    type: "response.event",
    event: {
      type: "response.output_item.done",
      item: { type: "function_call", call_id: "c1", name: "read_letter", arguments: "{}" },
    },
  };
  await live.receive(event);
  await live.receive(event);
  expect(calls).toBe(1);
});

test("a click finds the sentence, list item or heading around it", () => {
  const line = (str: string, y: number, x = 50, width = 450, height = 12) => ({ str, x, width, y, height });
  const page: Piece[] = [
    line("Dental services", 740, 50, 160, 22),
    line("Call us first. All dental services must be", 700),
    line("medically necessary. Ask", 684),
    line("P. L. 105 says so.", 668, 50, 120),
    line("•", 640, 60, 4),
    line("Oral surgery", 640, 80, 70),
    line("•", 624, 60, 4),
    line("Crowns", 624, 80, 40),
    // A table row and an address: no sentence ends, but each cell and line stands alone.
    line("Urgent visit", 590, 50, 65),
    line("Within one (1) business day", 590, 230, 150),
    line("Emergency visit", 574, 50, 90),
    line("Immediately", 574, 230, 70),
    line("69 W. Washington Street", 540, 50, 130),
    line("Chicago, IL 60602", 524, 50, 95),
  ];
  const at = (index: number, offset: number) => {
    const found = sentenceAt(page, { index, offset });
    if (!found) return null;
    const { start, end } = found;
    return page
      .slice(start.index, end.index + 1)
      .map((p, i, all) =>
        p.str.slice(i ? 0 : start.offset, i === all.length - 1 ? end.offset : undefined),
      )
      .join(" ");
  };
  expect(at(0, 3)).toBe("Dental services");
  expect(at(1, 2)).toBe("Call us first.");
  expect(at(1, 20)).toBe("All dental services must be medically necessary.");
  expect(at(3, 0)).toBe("Ask P. L. 105 says so.");
  expect(at(5, 4)).toBe("Oral surgery");
  expect(at(4, 0)).toBeNull();
  expect(at(8, 0)).toBe("Urgent visit");
  expect(at(9, 9)).toBe("Within one (1) business day");
  expect(at(12, 9)).toBe("69 W. Washington Street");
});

test("history remembers what was highlighted", () => {
  const passage = { page: 34, text: "Curb-to-curb service" };
  const all = add([], { role: "user", text: "What is this?", channel: "typed", passage });
  expect(toHistory(all)[0]!.text).toContain('page 34: "Curb-to-curb service"');
});

test("a word search finds every place, and a quote only the first", () => {
  const page = ["Call us. Then call", " again."];
  expect(findPieces(page, "call", true)).toHaveLength(2);
  expect(findPieces(page, "call")).toHaveLength(1);
});

test("reading aloud uses only voices that stay on the device", () => {
  const voice = (lang: string, localService: boolean) => ({ lang, localService, default: false });
  const all = [voice("es-ES", false), voice("en-GB", true), voice("en-US", true), voice("fil-PH", true)];
  expect(pickVoice(all, "en")).toBe(all[2]);
  expect(pickVoice(all, "tl")).toBe(all[3]);
  expect(pickVoice(all, "es")).toBeUndefined();
});
