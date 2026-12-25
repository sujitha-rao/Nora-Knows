/**
 * Due dates a member chose to keep in this browser. Only the kind of date and the day are stored,
 * under a random id for the signed-in person. Nothing is sent anywhere.
 */

import type { DatedStep, Deadline } from "./api";

/** One saved date. */
export interface SavedDate {
  kind: string;
  date: string;
}

/** The kinds that can be saved, with the words the cards use for them. */
export const KINDS: Record<string, string> = {
  appeal_keep_services: "Appeal and ask to keep your services",
  appeal: "File an appeal",
  hearing_keep_services: "Ask for a State Fair Hearing and keep your services",
  external_review: "Ask for an External Independent Review",
  hearing: "Ask for a State Fair Hearing",
  reschedule_hearing: "Ask to reschedule your hearing",
  ride: "Call to book a free ride",
  cancel: "Last day to tell your doctor if you can't go",
  appointment: "Your appointment",
  add_baby: "Add your baby to your medical card",
};

/** A missed date is shown for this long, then dropped. */
const KEEP_DAYS = 7;
const MOST = 20;
/** Where one person's dates are kept in this browser. */
const place = (memberId: string) => `nora-dates-${memberId}`;

/** Today in Illinois, where the plan counts its days. */
export const todayInIllinois = (now = new Date()) =>
  new Intl.DateTimeFormat("en-CA", { timeZone: "America/Chicago", year: "numeric", month: "2-digit", day: "2-digit" }).format(now);

/** Whole days from one date to another. */
const daysBetween = (from: string, to: string) => Math.round((Date.parse(to) - Date.parse(from)) / 86_400_000);

/** Is this really a date, and one of ours? The browser's storage can hold anything. */
const isSaved = (item: any): item is SavedDate =>
  typeof item?.kind === "string" &&
  Object.hasOwn(KINDS, item.kind) &&
  typeof item.date === "string" &&
  /^\d{4}-\d{2}-\d{2}$/.test(item.date) &&
  !Number.isNaN(Date.parse(item.date));

/** This person's saved dates, soonest first. Old and damaged ones are left out and removed. */
export function savedDates(memberId: string, today = todayInIllinois()): SavedDate[] {
  let text: string | null = null;
  try {
    text = localStorage.getItem(place(memberId));
  } catch {
    return []; // the browser blocks storage
  }
  if (text === null) return [];
  let kept: SavedDate[] = [];
  try {
    const found: unknown = JSON.parse(text);
    if (Array.isArray(found)) kept = found.filter(isSaved).filter(({ date }) => daysBetween(date, today) <= KEEP_DAYS);
  } catch {
    // Not ours, or cut short. It is replaced below.
  }
  kept = kept.map(({ kind, date }) => ({ kind, date })).sort((a, b) => a.date.localeCompare(b.date)).slice(0, MOST);
  if (JSON.stringify(kept) !== text) write(memberId, kept);
  return kept;
}

/** Store the list, or remove it when it is empty. False if the browser refuses. */
function write(memberId: string, dates: SavedDate[]): boolean {
  try {
    if (dates.length) localStorage.setItem(place(memberId), JSON.stringify(dates));
    else localStorage.removeItem(place(memberId));
    return true;
  } catch {
    return false;
  }
}

/** Keep the open dates of a card. A newer date of the same kind takes the place of the old one. */
export function saveDates(memberId: string, steps: Pick<Deadline | DatedStep, "key" | "due" | "status">[]): boolean {
  const fresh = steps.filter((s) => s.status !== "passed" && s.key in KINDS).map((s) => ({ kind: s.key, date: s.due }));
  const others = savedDates(memberId).filter((old) => !fresh.some((s) => s.kind === old.kind));
  return write(memberId, [...others, ...fresh]);
}

/** Delete everything saved for this person in this browser. */
export const deleteDates = (memberId: string) => write(memberId, []);

/** How a due date stands on a day: what is left, and whether it has passed. */
export function standing(due: string, today: string): Pick<DatedStep, "status" | "days_left"> {
  const days_left = daysBetween(today, due);
  return { days_left, status: days_left > 0 ? "open" : days_left ? "passed" : "today" };
}

/** A saved date in the shape the cards use, as it stands today. */
export const asStep = ({ kind, date }: SavedDate, today = todayInIllinois()): Pick<DatedStep, "key" | "title" | "due" | "status" | "days_left"> => ({
  key: kind,
  title: KINDS[kind]!,
  due: date,
  ...standing(date, today),
});
