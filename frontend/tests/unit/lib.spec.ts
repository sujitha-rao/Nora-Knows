/** Logic that needs no browser: conversation, quotes, selection and tools. */

import { expect, test } from "@playwright/test";
import type { Answer, DeadlineCard, LetterResult, UploadStep } from "../../src/lib/api";
import { sharpness } from "../../src/lib/camera";
import { readFileSync, readdirSync } from "node:fs";
import { answerAsSpeech, answerAsText } from "../../src/components/AnswerTools";
import {
  add, addSpeech, addSpokenAnswer, correct, deadlineSummary, describeLetter, endSpeech, glue, memberLetter, onlySpoken, toHistory,
  type Message,
} from "../../src/lib/conversation";
import { canKeep, newChat, titleOf } from "../../src/lib/chats";
import { findPieces, findWords } from "../../src/lib/highlight";
import { LANGUAGES } from "../../src/lib/languages";
import { LiveSession } from "../../src/lib/live";
import { MAX_LETTER_MB, MAX_MB, progress, readNote, whyNot, type OpenPdf } from "../../src/lib/pdf";
import { pickVoice } from "../../src/lib/speech";
import { answerText, deadlineLines, mentionsHelp, NOT_CHECKED, say, sayError, splitLine } from "../../src/lib/text";
import { yesOrNo } from "../../src/lib/yesno";
import { TRANSLATIONS } from "../../src/lib/translations";
import { sentenceAt, type Piece } from "../../src/lib/selection";
import { runTool, type ToolContext } from "../../src/lib/tools";

const card: DeadlineCard = {
  letter_type: "adverse_benefit_determination",
  letter_date: "2026-12-15",
  letter_date_text: "Tuesday, December 15, 2026",
  counted_from: "printed",
  waiver_services: false,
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
    date_as_printed: "12/15/2026", decision: "Therapy was denied.", to_do: null, favorable: null,
    waiver_services: false,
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
  all = addSpokenAnswer(all, { role: "nora", text: "Read it.", channel: "photo", letter });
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

test("a quote from a table is found in parts, but never at a guess", () => {
  // The PDF stores the first column, then the second.
  const pieces = ["Urgent visit", "Routine visit", "Sick visit", "Within one day", "Within five weeks", "Within one day"];
  const rows = findPieces(pieces, "Routine visit Within five weeks");
  expect(rows.map((m) => m.index)).toEqual([1, 4]);
  // Two rows say this, so only the label is marked.
  expect(findPieces(pieces, "Urgent visit Within one day").map((m) => m.index)).toEqual([0]);
  expect(findPieces(pieces, "Urgent visit within nine days")).toEqual([]);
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
  letter: () => null,
  headsUpsShown: () => [],
  startJob: async () => ({ state: "done", id: null, proposal: null, answer: null, appeal: null, steps: [] }),
  letterLanguage: () => null,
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
  expect(sent).toEqual(["What is this?", [], { passage, language: "Polish", letter: null, headsUpsShown: [] }]);
});

test("tools explain failures instead of throwing", async () => {
  expect(await runTool("read_letter", "{}", context({ photo: async () => null }))).toHaveProperty("error");
  expect(await runTool("ask_handbook", "{bad", context({}))).toHaveProperty("error");
  expect(await runTool("delete_everything", "{}", context({}))).toHaveProperty("error");
});

test("a repeated tool call runs once", async () => {
  let calls = 0;
  const live = new LiveSession(async () => ({ id: "call", sdp: "", max_seconds: 1 }), {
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
  expect(findWords(page, "call")).toHaveLength(2);
  expect(findPieces(page, "call")).toHaveLength(1);
});

test("reading aloud uses only voices that stay on the device", () => {
  const voice = (lang: string, localService: boolean) => ({ lang, localService, default: false });
  const all = [voice("es-ES", false), voice("en-GB", true), voice("en-US", true), voice("fil-PH", true)];
  expect(pickVoice(all, "en")).toBe(all[2]);
  expect(pickVoice(all, "tl")).toBe(all[3]);
  expect(pickVoice(all, "es")).toBeUndefined();
});

test("a finished call reports its numbers once, and never what was said", async () => {
  const reports: object[] = [];
  const live = new LiveSession(async () => ({ id: "call", sdp: "", max_seconds: 1 }), {
    onState: () => {},
    onSpeech: () => {},
    onAudio: () => {},
    onTool: async () => ({}),
    onReport: (report) => reports.push(report),
  });
  const usage = {
    input_tokens: 900, output_tokens: 40,
    input_tokens_details: { cached_tokens: 500, cache_write_tokens: 0 },
    output_tokens_details: { reasoning_tokens: 10 },
  };
  await live.receive({ type: "session.started" });
  await live.receive({ type: "session.input_transcript.delta", delta: "my private words" });
  await live.receive({ type: "response.event", event: { type: "response.completed", response: { usage } } });
  await live.receive({ type: "response.event", event: { type: "response.completed", response: { usage } } });
  await live.receive({ type: "session.closed", reason: "expired" });
  live.stop();
  expect(reports).toHaveLength(1);
  expect(reports[0]).toMatchObject({ ended_by: "time_limit", input_tokens: 1800, output_tokens: 80 });
  expect(JSON.stringify(reports)).not.toContain("private");
});

test("a call that never connected sends no report", () => {
  const reports: object[] = [];
  const quiet = { onState: () => {}, onSpeech: () => {}, onAudio: () => {}, onTool: async () => ({}) };
  new LiveSession(async () => ({ id: "call", sdp: "", max_seconds: 1 }), { ...quiet, onReport: (r) => reports.push(r) }).stop();
  expect(reports).toEqual([]);
});

/** A checked answer, with any fields changed. */
const answer = (changes: Partial<Answer> = {}): Answer => ({
  status: "answered", answer: "Call first [1].", language: "en", citations: [], verified: true, deadlines: null,
  follow_ups: [], ...changes,
});
/** Nora's message for an answer. */
const reply = (changes: Partial<Answer> = {}) => {
  const checked = answer(changes);
  return { role: "nora", text: checked.answer, channel: "voice", answer: checked, language: "en" } as const;
};

test("missing spaces between pieces of speech are put back, and only those", () => {
  expect(glue("can enroll.", "It's", 200)).toBe("can enroll. It's"); // a new sentence
  expect(glue("so", "call", 900)).toBe("so call"); // after a pause
  // Pieces that really do belong together, as OpenAI sent them in a real call.
  expect(glue(" 202", "6", 0)).toBe(" 2026");
  expect(glue("plan ", "—can", 0)).toBe("plan —can");
  expect(glue("letter", ".", 200)).toBe("letter.");
  expect(glue("aetna.", "com", 0)).toBe("aetna.com");
  expect(glue("您好", "请问", 900)).toBe("您好请问");
});

test("a spoken question gets one bubble from Nora, not two", () => {
  let all = addSpeech([], "user", "Can I enroll?", 0, 900);
  all = addSpeech(all, "nora", "Let me check.", 2000, 2800);
  all = addSpokenAnswer(all, reply());
  all = addSpeech(all, "nora", "You should call first.", 5000, 6000);
  all = addSpeech(all, "nora", " Do you have your card?", 6100, 7000);
  expect(all.map((m) => m.text)).toEqual(["Can I enroll?", "Call first [1]."]);
  expect(all[1]).toMatchObject({ before: "Let me check.", spoken: "You should call first. Do you have your card?" });
  // Her question is not in the answer, so someone who can't hear it still sees it.
  expect(onlySpoken(all[1]!)).toEqual(["Do you have your card?"]);
  // The next turn is a new bubble for each of them.
  all = addSpeech(all, "user", "Yes.", 9000, 9300);
  all = addSpeech(all, "nora", "Great.", 11000, 11400);
  expect(all.map((m) => m.text)).toEqual(["Can I enroll?", "Call first [1].", "Yes.", "Great."]);
});

test("two people talking at once each keep one bubble", () => {
  let all = addSpeech([], "nora", "The letter says", 0, 1000);
  all = addSpeech(all, "user", " My", 1100, 1200);
  all = addSpeech(all, "nora", " the plan", 1200, 1500);
  all = addSpeech(all, "user", ".", 1900, 2000);
  all = addSpeech(all, "nora", " denied it.", 1900, 2600);
  all = addSpeech(all, "user", " I", 5000, 5100);
  expect(all.map((m) => m.text)).toEqual(["The letter says the plan denied it.", "My. I"]);
});

test("a new call never adds to what was said in the last one", () => {
  const all = addSpeech(endSpeech(addSpeech([], "nora", "Goodbye.", 60_000)), "nora", "Hello.", 100);
  expect(all.map((m) => m.text)).toEqual(["Goodbye.", "Hello."]);
});

test("a spoken warning is noticed and never folded away", () => {
  for (const words of ["Call 911 now.", "call nine one one", "Text 9-8-8", "nine eight eight"]) {
    expect(mentionsHelp(words)).toBe(true);
  }
  expect(mentionsHelp("Call 1-866-988-4701 or 312-911-2222")).toBe(false);
  let all = addSpeech([], "user", "My chest hurts", 0);
  all = addSpeech(all, "nora", "Call 911 right away.", 1500);
  all = addSpokenAnswer(all, reply());
  expect(all[1]!.text).toBe("Call 911 right away.");
});

test("a corrected date is used from then on, however long ago the letter was", () => {
  let all = add([], { role: "nora", text: "Read it.", channel: "photo", letter, language: "en" });
  const later = { ...card, letter_date: "2026-12-18", letter_date_text: "Friday, December 18, 2026", waiver_services: true };
  all = correct(all, all[0]!.id, later);
  expect(all[0]!.text).toContain("Friday, December 18, 2026");
  for (let i = 0; i < 30; i++) all = add(all, { role: "user", text: `Question ${i}`, channel: "typed" });
  expect(memberLetter(all)).toMatchObject({ letter_date: "2026-12-18", waiver_services: true });
  expect(memberLetter(all)!.reading).toContain("Therapy was denied.");
  expect(memberLetter([])).toBeNull();
});

test("correcting an older card makes it the one that counts", () => {
  let all = add([], reply({ deadlines: card }));
  all = add(all, reply({ deadlines: { ...card, letter_date: "2026-11-01" } }));
  expect(memberLetter(all)!.letter_date).toBe("2026-11-01");
  all = correct(all, all[0]!.id, { ...card, letter_date: "2026-12-10" });
  expect(memberLetter(all)!.letter_date).toBe("2026-12-10");
});

test("each kind of letter gets the right next step", () => {
  const read = (changes: object, deadlines: DeadlineCard | null = null): LetterResult => ({
    letter: { ...letter.letter, ...changes }, deadlines, problem: null,
  });
  expect(describeLetter(read({ letter_type: "appeal_decision_notice", favorable: true }))).toContain("in your favor");
  const renewal = { letter_type: null, decision: "Your Medicaid is up for renewal.", to_do: "Reply by January 31." };
  expect(describeLetter(read(renewal))).toMatch(/renewal\. Reply by January 31\./);
  const dismissed: DeadlineCard = {
    ...card, letter_type: "hearing_dismissal_notice", letter_date: null, counted_from: "received", deadlines: [],
  };
  expect(describeLetter(read({ letter_type: "hearing_dismissal_notice" }, dismissed))).toContain("What day did it arrive?");
  const late = { ...card, deadlines: [{ ...card.deadlines[0]!, status: "passed" as const, due: "2026-12-09" }] };
  expect(describeLetter(read({}, late))).toContain("this date has passed. It was Wednesday, December 9, 2026");
});

test("Nora's own words follow the member's language, dates included", () => {
  const text = describeLetter({ ...letter, letter: { ...letter.letter, decision: "Negaron la terapia." } }, "es");
  expect(text).toMatch(/^Negaron la terapia\./);
  expect(text).toContain("15 de diciembre de 2026");
  expect(text).not.toMatch(/Please|December/);
  expect(say("ja", "Passed")).toBe("Passed"); // not one of ours, so English
});

test("every fixed sentence is listed and translated, with nothing lost", () => {
  const phrases: string[] = JSON.parse(readFileSync("src/lib/phrases.json", "utf8"));
  const files = ["src/App.tsx", ...["components", "lib"].flatMap((d) => readdirSync(`src/${d}`).map((f) => `src/${d}/${f}`))];
  for (const file of files.filter((f) => /\.tsx?$/.test(f) && !f.includes("translations"))) {
    for (const [, words] of readFileSync(file, "utf8").matchAll(/\b(?:say\([\w()]+,|t\()\s*"([^"]+)"/g)) {
      expect(phrases, file).toContain(words);
    }
  }
  const parts = (text: string) => text.match(/\{\w+\}|\d-\d{3}-\d{3}-\d{4}/g) ?? [];
  for (const { code } of LANGUAGES.filter((l) => l.code !== "en")) {
    for (const phrase of phrases) {
      const translated = TRANSLATIONS[code]?.[phrase];
      expect(translated, `${code}: ${phrase}`).toBeTruthy();
      expect(parts(translated!).sort(), `${code}: ${phrase}`).toEqual(parts(phrase).sort());
    }
  }
});

test("copying and reading aloud include the due dates, and only copying has the markers", () => {
  const citations = [{ page: 24, pdf_page: 26, section: "", quote: "At age 15", from_chart: true, rows: [] }];
  const shown = { text: "Yes [1].", citations, card, language: "en" };
  const copied = answerAsText(shown);
  expect(copied).toContain('[1] Handbook page 24, read from a picture: "At age 15"');
  expect(copied).toContain("File an appeal: by Saturday, February 13, 2027.");
  expect(answerAsSpeech(shown)).toBe("Yes .\nFile an appeal: by Saturday, February 13, 2027.".replace(" .", "."));
});

test("markers become buttons and phone numbers can be tapped", () => {
  expect(splitLine("Call 1-866-329-4701 (TTY: 711)[1], by May 10.").map((p) => [p.kind, p.text])).toEqual([
    ["text", "Call "], ["phone", "1-866-329-4701"], ["text", " (TTY: 711)"], ["marker", "[1]"], ["text", ", by May 10."],
  ]);
});

test("a word search respects the edges of words", () => {
  const page = ["The network, then other", " rides. Go to the ER.", "lead screening"];
  const words = (term: string) => findWords(page, term).map((m) => page[m.index]!.slice(m.start, m.end));
  expect(words("ER")).toEqual(["ER"]); // not "other"
  expect(words("then")).toEqual(["then"]); // not "The network"
  expect(words("ride")).toEqual(["ride"]); // the start of "rides"
  expect(words("lead screening")).toEqual(["lead screening"]);
  expect(words("etwork")).toEqual([]);
});

test("a vague date is not used by voice either", async () => {
  const args = { letter_type: "adverse_benefit_determination", letter_date: "2026-12-22", waiver_services: false };
  const run = (date_is_stated: boolean) => runTool("calculate_deadlines", JSON.stringify({ ...args, date_is_stated }), context({}));
  expect(await run(false)).toHaveProperty("error");
  expect(await run(true)).toHaveProperty("due_dates");
});

test("looking the same thing up twice for one question shows it once", () => {
  const read = { role: "nora", text: "Read it.", channel: "photo", letter } as const;
  let all = addSpokenAnswer(addSpeech([], "user", "Read this", 0, 500), read);
  all = addSpeech(all, "nora", "It says", 3000, 3400);
  all = addSpokenAnswer(all, read);
  expect(all).toHaveLength(2);
  expect(all[1]!.spoken).toBe("It says"); // what she already said is kept
  // Shown again because the member asked again, it is a new answer.
  all = addSpokenAnswer(addSpeech(all, "user", "And this one?", 9000, 9500), read);
  expect(all).toHaveLength(4);
});

test("a relative's letter does not replace the member's own", () => {
  const about = (someone: boolean, date: string) => ({
    role: "nora" as const, text: "x", channel: "typed" as const,
    answer: {
      status: "answered" as const, answer: "x", language: "en", citations: [], verified: true, follow_ups: [],
      deadlines: { ...card, letter_date: date }, about_someone_else: someone,
    },
  });
  const husband = add([], about(true, "2026-10-01"));
  // With only his letter known, follow-up questions are about his.
  expect(memberLetter(husband)).toMatchObject({ letter_date: "2026-10-01", someone_else: true });
  const both = add(add([], about(false, "2026-12-14")), about(true, "2026-10-01"));
  expect(memberLetter(both)).toMatchObject({ letter_date: "2026-12-14", someone_else: false });
});

test("the last day is called the last day everywhere", () => {
  const today = { ...card, deadlines: [{ ...card.deadlines[0]!, status: "today" as const }] };
  expect(deadlineLines(today, "en")[0]).toContain("today is the last day");
  expect(deadlineSummary(today)).toContain("TODAY is the last day");
  expect(describeLetter({ ...letter, deadlines: today })).toContain("today is the last day");
});

test("a letter that asks for money comes with a warning first", () => {
  const scam = { ...letter, deadlines: null, letter: { ...letter.letter, letter_type: null, asks_for_money: true } };
  expect(describeLetter(scam)).toMatch(/^Be careful: this letter asks for money/);
  expect(describeLetter(letter)).not.toContain("asks for money");
});

test("a search treats hyphens and spaces alike", () => {
  const page = ["Get $25 for over-the-counter items"];
  expect(findWords(page, "over the counter")).toEqual([{ index: 0, start: 12, end: 28 }]);
  expect(findWords(page, "over-the-counter")).toHaveLength(1);
  expect(findWords(["over the counter"], "over-the-counter")).toHaveLength(1);
});

test("only our own line above the quotes is translated", () => {
  const first = "I couldn't double-check my answer just now, so here are the handbook's own words instead:";
  const quotes = '- Page 34: "Call us first." [1]';
  const answer = { answer: `${first}\n${quotes}`, language: "es", support: "quotes_only" as const };
  const [ours, ...rest] = answerText(answer).split("\n");
  expect(ours).toBe(TRANSLATIONS.es![first]);
  expect(rest).toEqual([quotes]);
  expect(answerText({ ...answer, language: "en" })).toBe(answer.answer);
});

test("the notice about an unchecked answer is in every language", () => {
  for (const { code } of LANGUAGES.filter((l) => l.code !== "en")) expect(say(code, NOT_CHECKED)).not.toBe(NOT_CHECKED);
});

test("a file that can't be a PDF, or is too large, is never sent", () => {
  const small = { name: "lease.pdf", type: "application/pdf", size: 1000 };
  expect(whyNot(small)).toBeUndefined();
  // Some systems give no type, so the name counts too.
  expect(whyNot({ ...small, name: "LEASE.PDF", type: "" })).toBeUndefined();
  expect(whyNot({ name: "lease.docx", type: "application/msword", size: 1000 })).toContain("isn't a PDF");
  expect(whyNot({ ...small, size: MAX_MB * 1024 * 1024 + 1 })).toContain("too large");
  // A letter may be smaller than that at most, and the message says how large.
  expect(whyNot({ ...small, size: MAX_LETTER_MB * 1024 * 1024 + 1 }, MAX_LETTER_MB)).toContain(`up to ${MAX_LETTER_MB} MB`);
});

test("messages with numbers in them are translated too", () => {
  const spanish = sayError("es", "This PDF has 140 pages. I can read up to 100.");
  expect(spanish).toContain("140");
  expect(spanish).toContain("100");
  expect(spanish).not.toContain("This PDF");
  expect(sayError("en", "That file is too large. Please use a PDF of up to 20 MB.")).toContain("20 MB");
  // Words we don't know are shown as they are.
  expect(sayError("es", "Something else")).toBe("Something else");
});

test("Nora names the pages of a PDF that she could not read", () => {
  expect(readNote("en", { pages: 3, pictures: [], scans: [], jumbled: [] })).not.toMatch(/couldn't read|from pictures/);
  expect(readNote("en", { pages: 3, pictures: [2, 3], scans: [], jumbled: [] })).toContain("because they are pictures: 2, 3.");
  const scans = [{ page: 1, lines: ["Rent"] }];
  expect(readNote("en", { pages: 3, pictures: [], scans, jumbled: [] })).toContain("so check important numbers on the page: 1.");
});

test("Nora names the pages whose columns she could not follow", () => {
  const note = readNote("en", { pages: 9, pictures: [], scans: [], jumbled: [4, 7] });
  expect(note).toContain("check my answers on the page: 4, 7.");
});

test("the progress of an upload is told in words, and never goes back", () => {
  const steps: (UploadStep | undefined)[] = [
    undefined,
    { doing: "pages", done: 0, of: 80 },
    { doing: "pages", done: 79, of: 80 },
    { doing: "pictures", done: 0, of: 4 },
    { doing: "pictures", done: 4, of: 4 },
    { doing: "search", done: 1, of: 2 },
  ];
  const told = steps.map(progress);
  expect(told.map((t) => t.words)).toEqual([
    "Sending your PDF",
    "Reading page 1 of 80",
    "Reading page 80 of 80",
    "Looking closely at harder pages: 0 of 4 done",
    "Looking closely at harder pages: 4 of 4 done",
    "Getting a long PDF ready to search",
  ]);
  const parts = told.map((t) => t.part);
  expect(parts).toEqual([...parts].sort((a, b) => a - b));
  expect(parts.at(-1)).toBeLessThanOrEqual(1);
});

test("a chat about a PDF is named after it, and is never kept on the device", () => {
  const pdf = { name: "lease.pdf" } as OpenPdf;
  const messages = add([], { role: "user", text: "What is the rent?", channel: "typed" });
  expect(canKeep({ ...newChat(), messages })).toBe(true);
  expect(canKeep({ ...newChat(), messages, pdf })).toBe(false);
  expect(titleOf({ messages, draft: "", pdf })).toBe("lease.pdf");
});

test("what Nora says about reading a PDF is not sent back to the model", () => {
  let all = add([], { role: "nora", text: "I've read your PDF.", channel: "typed", note: true });
  all = add(all, { role: "user", text: "What is the rent?", channel: "typed" });
  expect(toHistory(all)).toEqual([{ role: "user", text: "What is the rent?" }]);
});

test("a typed yes or no counts in every language, and nothing longer does", () => {
  const yes = ["Yes", "yes, please.", "Sí", "¡Sí!", "si\u0301", "Tak", "是的。", "네", "Oo", "نعم", "Да", "હા", "جی ہاں", "Vâng", "Sì", "हाँ", "Oui", "Так"];
  const no = ["No", "no, thanks", "Nie", "不", "아니요", "Hindi po", "لا", "Нет", "ના", "نہیں", "Không", "नहीं।", "Non", "Ні"];
  for (const word of yes) expect(yesOrNo(word), word).toBe("yes");
  for (const word of no) expect(yesOrNo(word), word).toBe("no");
  for (const text of ["", "Yes, but the date is wrong", "Hindi", "No sé", "sí, pero", "yesterday"]) {
    expect(yesOrNo(text), text).toBeNull();
  }
});
