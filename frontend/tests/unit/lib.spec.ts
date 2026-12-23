import { expect, test } from "@playwright/test";
import type { DeadlineCard, LetterResult } from "../../src/lib/api";
import { sharpness } from "../../src/lib/camera";
import { add, addSpeech, describeLetter, toHistory, type Message } from "../../src/lib/conversation";
import { findPieces } from "../../src/lib/highlight";
import { LiveSession } from "../../src/lib/live";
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
  expect(found[0]).toMatchObject({ from: 0, to: 1 });
  expect(found[3]!.to).toBeLessThan(0.5); // stops before "Then rest."
  expect(findPieces(pieces, "not here at all")).toEqual([]);
});

test("sharp frames score higher than flat ones", () => {
  const flat = new Uint8ClampedArray(64).fill(120);
  const edges = flat.map((_, i) => (Math.floor(i / 4) % 2 ? 255 : 0));
  expect(sharpness(edges, 4)).toBeGreaterThan(sharpness(flat, 4));
});

const context = (changes: Partial<ToolContext>): ToolContext => ({
  api: { letter: async () => letter, deadlines: async () => card } as unknown as ToolContext["api"],
  history: () => [],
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
