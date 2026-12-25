/** Nora's own fixed words in the member's language, and small helpers for text. */

import type { Answer, DeadlineCard, DatedStep } from "./api";
import { LANGUAGES } from "./languages";
import { TRANSLATIONS } from "./translations";

/** "es-US" also means "es". */
const base = (code: string) => code.toLowerCase().split(/[-_]/)[0]!;

/**
 * A fixed sentence in the member's language. The English sentence is its own key, so one that
 * has no translation yet is shown in English. Every sentence is listed in phrases.json.
 */
export function say(code: string, english: string, values: Record<string, string | number> = {}): string {
  const text = TRANSLATIONS[base(code)]?.[english] ?? english;
  return text.replace(/\{(\w+)\}/g, (_, name) => String(values[name] ?? ""));
}

/** Messages from the server that come with a number already in them. */
const WITH_NUMBERS = [
  "That file is too large. Please use a PDF of up to {n} MB.",
  "This PDF has {pages} pages. I can read up to {n}.",
];
/** An error message in the member's language, whether or not it holds numbers. */
export function sayError(code: string, message: string): string {
  for (const template of WITH_NUMBERS) {
    const names = [...template.matchAll(/\{(\w+)\}/g)].map((m) => m[1]!);
    const pattern = template.replace(/[.?]/g, "\\$&").replace(/\{\w+\}/g, "(\\d+)");
    const found = message.match(new RegExp(`^${pattern}$`));
    if (found) return say(code, template, Object.fromEntries(names.map((name, i) => [name, found[i + 1]!])));
  }
  return say(code, message);
}

/** The code for a language's name, such as "es" for "Spanish". */
export const codeOf = (name: string) => LANGUAGES.find((l) => l.name === name)?.code;
/** The name for a language's code, if it is one a member can choose. */
export const nameOf = (code: string) => LANGUAGES.find((l) => l.code === base(code))?.name;

/** A date such as 2026-12-09, written the way the language does it. */
export function formatDate(iso: string, code: string, style: Intl.DateTimeFormatOptions): string {
  const [year, month, day] = iso.split("-").map(Number);
  // Built from its parts, because parsing the text would shift the day in some time zones.
  // English follows American style, and all digits are 0-9 so they match the letter.
  const locale = `${base(code) === "en" ? "en-US" : base(code)}-u-nu-latn`;
  return new Date(year!, month! - 1, day!).toLocaleDateString(locale, style);
}
/** A date in full, with its weekday. */
export const longDate = (iso: string, code: string) =>
  formatDate(iso, code, { weekday: "long", month: "long", day: "numeric", year: "numeric" });

/** For a form that has just opened: bring all of it on screen, buttons included. */
export const reveal = (form: HTMLElement | null) => form?.scrollIntoView({ block: "nearest" });

/** One due date as a sentence, for copying and reading aloud. */
export function stepLine(d: Pick<DatedStep, "key" | "title" | "due" | "status">, code: string): string {
  const values = { step: say(code, d.title), date: longDate(d.due, code) };
  if (d.key === "appointment") return `${values.step}: ${values.date}.`; // a day, not a last day
  if (d.status === "passed") return say(code, "{step}: this date has passed. It was {date}.", values);
  if (d.status === "today") return say(code, "{step}: today is the last day, {date}.", values);
  return say(code, "{step}: by {date}.", values);
}
/** Every due date on a card, each as a sentence. */
export const deadlineLines = (card: DeadlineCard, code: string): string[] => card.deadlines.map((d) => stepLine(d, code));

/** How long is left, in words. */
export const remaining = (days: number, code: string) =>
  days > 1
    ? say(code, "{n} days left", { n: days })
    : say(code, days === 1 ? "1 day left" : days === 0 ? "Last day is today" : "Passed");

/**
 * What an answer says, in the member's language where the words are our own. When quotes stand in
 * for an answer that couldn't be checked, only the first line is ours. The rest is the handbook's.
 */
export function answerText({ answer, language, support }: Pick<Answer, "answer" | "language" | "support">): string {
  if (support !== "quotes_only") return say(language, answer);
  const [first, ...quotes] = answer.split("\n");
  return [say(language, first!), ...quotes].join("\n");
}
/** Shown with an answer whose sentences couldn't be compared with their quotes. */
export const NOT_CHECKED =
  "I couldn't double-check this answer just now. Please compare it with the quotes before you rely on it.";

const MARKER = /\s*\[(\d+)\]/g;
/** An answer without its [1] markers, for reading aloud and for the models. */
export const withoutMarkers = (text: string) => text.replace(MARKER, "");

/** A phone number as the handbook writes them. */
const PHONE = String.raw`(?<![\d-])(?:1[-. ])?\(?\d{3}\)?[-. ]\d{3}[-. ]\d{4}(?!\d)`;

/** A run of plain text, a citation marker, or a phone number. */
export interface Part {
  kind: "text" | "marker" | "phone";
  text: string;
}
/** Split a line, so markers can become buttons and phone numbers can be tapped. */
export function splitLine(line: string): Part[] {
  return line
    .split(new RegExp(String.raw`(\[\d+\]|${PHONE})`))
    .filter(Boolean)
    .map((text) => ({
      kind: /^\[\d+\]$/.test(text) ? "marker" : new RegExp(`^${PHONE}$`).test(text) ? "phone" : "text",
      text,
    }));
}

/** Member Services, the one number that is safe to tap in words that came from a letter. */
export const isMemberServices = (phone: string) => phone.replace(/\D/g, "").endsWith("8663294701");

/** Does this text send someone to 911 or 988, however a transcript spells it? */
export const mentionsHelp = (text: string) =>
  /(?<![\d-])(9[ .-]?1[ .-]?1|9[ .-]?8[ .-]?8)(?![\d-])|nine[ -]one[ -]one|nine[ -]eight[ -]eight/i.test(text);
