/** Calendar files, saved dates, jobs by voice and the web search's links. */

import { expect, test } from "@playwright/test";
import { safeLink } from "../../src/components/WebCheck";
import type { Answer, JobResult } from "../../src/lib/api";
import { alerts, calendarFile, fold } from "../../src/lib/calendar";
import { add, headsUpsShown, toHistory } from "../../src/lib/conversation";
import { asStep, todayInIllinois } from "../../src/lib/saved";
import { runTool, type ToolContext } from "../../src/lib/tools";

const NOW = new Date("2026-12-24T15:00:00Z");
/** The lines of a calendar file, with folded ones joined again. */
const lines = (file: string) => file.replace(/\r\n /g, "").split("\r\n");

test("a calendar file holds one all-day event that no time zone can move", () => {
  const file = calendarFile("Nora reminder", "2026-12-31", 7, NOW, "made-up-id");
  expect(file.replace(/\r\n/g, "")).not.toMatch(/[\r\n]/); // only full line ends
  expect(lines(file)).toEqual(
    expect.arrayContaining([
      "UID:made-up-id",
      "DTSTAMP:20261224T150000Z",
      "DTSTART;VALUE=DATE:20261231",
      "DTEND;VALUE=DATE:20270101", // over the end of the year
      "SUMMARY:Nora reminder",
      "TRIGGER:-PT15H",
    ]),
  );
});

test("a title can't add lines or events of its own", () => {
  const file = calendarFile("Dentist; bring card, ID\\\nBEGIN:VEVENT\r\nX", "2027-03-14", 80, NOW);
  expect(file.match(/^BEGIN:VEVENT/gm)).toHaveLength(1);
  expect(lines(file)).toContain("SUMMARY:Dentist\\; bring card\\, ID\\\\\\nBEGIN:VEVENT \\nX");
  expect(lines(calendarFile("   ", "2027-03-14", 80, NOW))).toContain("SUMMARY:Nora reminder");
});

test("long lines fold at 75 bytes without breaking a character", () => {
  const line = `SUMMARY:${"预约😀".repeat(30)}`;
  const folded = fold(line);
  for (const part of folded.split("\r\n")) expect(Buffer.byteLength(part)).toBeLessThanOrEqual(75);
  expect(folded).not.toContain("\ufffd");
  expect(folded.replace(/\r\n /g, "")).toBe(line);
});

test("alerts come before the date, and never in the past", () => {
  expect(alerts(30, 10)).toEqual(["-P6DT15H", "-PT15H"]);
  expect(alerts(3, 10)).toEqual(["-PT15H"]);
  expect(alerts(1, 10)).toEqual(["-PT6H"]);
  expect(alerts(1, 20)).toEqual(["PT8H"]);
});

test("a saved date is counted from today in Illinois", () => {
  expect(todayInIllinois(new Date("2026-12-25T03:00:00Z"))).toBe("2026-12-24"); // still the evening before
  const step = (date: string) => asStep({ kind: "appeal", date }, "2026-12-24");
  expect([step("2026-12-26").days_left, step("2026-12-24").status, step("2026-12-20").status]).toEqual([2, "today", "passed"]);
});

const answer: Answer = {
  status: "answered", answer: "Bring both cards.", citations: [], deadlines: null, language: "en", verified: true,
  follow_ups: [],
  heads_up: { key: "ride", text: "Call by {date}.", page: 34, quote: "", step: null },
} as unknown as Answer;
const waiting: JobResult = {
  state: "waiting", id: "secret-id", answer: null, appeal: null, steps: [],
  proposal: { letter_date: "2026-12-10", service: "therapy", reason: "", keep_services: false, someone_else: false },
};
/** A tool context with only what these tests need. */
const context = (changes: object) =>
  ({
    history: () => [], passage: () => null, language: () => null, letter: () => null,
    headsUpsShown: () => ["ride"], showAnswer: () => {}, ...changes,
  }) as unknown as ToolContext;

test("the conversation remembers heads-ups and a pause, but never what a website said", () => {
  let all = add([], { role: "nora", text: "Bring both cards.", channel: "typed", answer });
  all = add(all, { role: "nora", text: "Please check this.", channel: "typed", job: waiting });
  all = add(all, {
    role: "nora", text: "", channel: "typed",
    web: { found: true, text: "From a website.", sources: [], query: "q", checked_on: "2026-12-24" },
  });
  const history = JSON.stringify(toHistory(all));
  expect(headsUpsShown(all)).toEqual(["ride"]);
  const card = { ...answer, heads_up: null, appointment: { date: "2027-01-13", steps: [] } };
  expect(headsUpsShown(add([], { role: "nora", text: "", channel: "typed", answer: card }))).toContain("ride");
  expect(history).toContain("Nora also mentioned");
  expect(history).toContain("The buttons are on screen");
  expect(history).not.toContain("secret-id");
  expect(history).not.toContain("From a website");
});

test("voice starts a job the same way, and can't approve it", async () => {
  const started: unknown[] = [];
  const startJob = async (...args: unknown[]) => (started.push(args), waiting);
  const result = await runTool("start_job", '{"kind":"appeal","request":"Fight this"}', context({ startJob }));
  expect(started).toEqual([["appeal", "Fight this"]]);
  expect(JSON.stringify(result)).toContain("Only the button on the screen counts");
  expect(JSON.stringify(result)).not.toContain("secret-id");
  // The same when the handbook tool finds that it is a job. No answer is shown as well.
  const shown: unknown[] = [];
  const api = { ask: async () => ({ ...answer, job: "appeal" }) };
  await runTool("ask_handbook", '{"question":"Fight this"}', context({ startJob, api, showAnswer: (a: unknown) => shown.push(a) }));
  expect(started).toHaveLength(2);
  expect(shown).toEqual([]);
});

test("links open only official pages", () => {
  expect(safeLink("https://hfs.illinois.gov/a.html")).toBe("https://hfs.illinois.gov/a.html");
  for (const url of [
    "http://hfs.illinois.gov/a", "https://hfs.illinois.gov.example.com/", "https://example.com/hfs.illinois.gov",
    "javascript:alert(1)", "https://hfs.illinois.gov@example.com/", "nonsense",
  ]) {
    expect(safeLink(url), url).toBeNull();
  }
});
