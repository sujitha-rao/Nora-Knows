/** What is kept on the device, and how a chat from another day is shown. */

import { expect, test } from "@playwright/test";
import type { Answer, DeadlineCard } from "../../src/lib/api";
import { keepChats, keptChats, KEEP_DAYS, MOST, newChat, saveChat, titleOf, type Chat } from "../../src/lib/chats";
import { add, recount, type Message } from "../../src/lib/conversation";

const NOW = Date.parse("2026-12-24T18:00:00Z");
const DAY = 86_400_000;

/** A small stand-in for the browser's storage. `room` is how many characters fit. */
function storage(room = Infinity) {
  const kept = new Map<string, string>();
  (globalThis as any).localStorage = {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => {
      if (value.length > room) throw new DOMException("full", "QuotaExceededError");
      kept.set(key, value);
    },
    removeItem: (key: string) => void kept.delete(key),
  };
  return kept;
}
/** A chat with one question, last used some days ago. */
const chat = (text: string, daysAgo = 0, more: Partial<Message> = {}): Chat => ({
  ...newChat(),
  updated: NOW - daysAgo * DAY,
  messages: [{ id: 1, role: "user", text, channel: "typed", ...more }],
});

const card: DeadlineCard = {
  letter_type: "adverse_benefit_determination", letter_date: "2026-12-16", letter_date_text: "", counted_from: "printed",
  waiver_services: false, today: "2026-12-17", caution: "",
  deadlines: ["2026-12-26", "2026-12-24", "2026-12-20"].map((due, i) => ({
    key: `rule${i}`, title: "File an appeal", due, due_text: due, days_left: 9, status: "open" as const,
    falls_on_weekend: false, rule_days: 10, page: 44, quote: "", note: "",
  })),
};
const answer: Answer = {
  status: "answered", answer: "", language: "en", citations: [], verified: true, deadlines: card, follow_ups: [],
};

test("days left are counted again from today, and the dates stay the same", () => {
  const old: Message = { id: 1, role: "nora", text: "Here.", channel: "typed", answer };
  const now = recount(old, "2026-12-24").answer!.deadlines!;
  expect(now.today).toBe("2026-12-24");
  expect(now.deadlines.map((d) => [d.due, d.days_left, d.status])).toEqual([
    ["2026-12-26", 2, "open"], ["2026-12-24", 0, "today"], ["2026-12-20", -4, "passed"],
  ]);
  expect(old.answer!.deadlines!.deadlines[2]!.status).toBe("open"); // the original is untouched
});

test("old chats are deleted, and the rest come back newest first with their day", () => {
  const kept = storage();
  keepChats("me", [chat("ancient", KEEP_DAYS + 1), chat("last week", 7), chat("today")]);
  const back = keptChats("me", NOW);
  expect(back.map((c) => [titleOf(c), c.from])).toEqual([["today", undefined], ["last week", "2026-12-17"]]);
  expect([...kept.values()][0]).not.toContain("ancient"); // deleted, not only hidden
  expect(keptChats("someone else", NOW)).toEqual([]);
});

test("a new message never takes the id of a kept one", () => {
  storage();
  keepChats("me", [chat("high", 0, { id: 90_000, correctedAt: 90_005 })]);
  keptChats("me", NOW);
  expect(add([], { role: "user", text: "x", channel: "typed" })[0]!.id).toBeGreaterThan(90_005);
});

test("a job that waited too long can no longer be answered, and an open call is over", () => {
  storage();
  const job = { state: "waiting" as const, id: "j", proposal: null, answer: null, appeal: null, steps: [] };
  keepChats("me", [chat("late", 1, { job, open: true })]);
  expect(keptChats("me", NOW)[0]!.messages[0]).toMatchObject({ settled: true, open: false });
});

test("saving respects the limit, a full browser and a choice made in another tab", () => {
  storage();
  expect(saveChat("me", chat("never agreed"))).toBe("stopped");
  keepChats("me", Array.from({ length: MOST + 5 }, (_, i) => chat(`chat ${i}`, i / 100)));
  expect(keptChats("me", NOW)).toHaveLength(MOST);
  storage(200);
  expect(keepChats("me", [chat("x".repeat(500))])).toBe(false);
});

test("a chat is named after its first question", () => {
  expect(titleOf(chat("How do I get a ride?"))).toBe("How do I get a ride?");
  expect(titleOf(chat("I showed you a letter.", 0, { channel: "photo" }))).toBe("Your letter");
  expect(titleOf({ messages: [], draft: "Half a thought" })).toBe("Not sent: Half a thought");
});
