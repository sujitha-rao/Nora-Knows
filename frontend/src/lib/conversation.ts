/** The one conversation shared by typing, talking and showing a letter. */

import type { Answer, AppointmentCard, Citation, DeadlineCard, HeadsUp, JobResult, LetterResult, MemberLetter, Passage, Turn, WebResult } from "./api";
import { standing } from "./saved";
import { longDate, mentionsHelp, say, stepLine, withoutMarkers } from "./text";

/** How a message got here. */
export type Channel = "typed" | "voice" | "photo";

/** One entry in the conversation, with whatever is shown beneath its text. */
export interface Message {
  id: number;
  role: "user" | "nora";
  text: string;
  channel: Channel;
  answer?: Answer;
  letter?: LetterResult;
  /** A job that is waiting for the member, or what it made. */
  job?: JobResult;
  /** The member has replied to the waiting job, so its buttons are gone. */
  settled?: boolean;
  /** What official websites said. It is shown apart, and never sent to a model again. */
  web?: WebResult;
  /** The code of the language Nora used, for her own fixed words. */
  language?: string;
  /** The words the member had highlighted when asking. */
  passage?: Passage;
  /** An error message. It is shown, but never sent to the model. */
  problem?: boolean;
  /** Only for the person, such as what was read in their PDF. It is never sent to the model. */
  note?: boolean;
  /** Questions to try, shown as buttons until something else is said. */
  tries?: string[];
  /** Nora could not answer, so show 911 and 988 in case it was urgent. */
  help?: boolean;
  /** What Nora said aloud while giving this answer. Set, even if empty, when she is on a call. */
  spoken?: string;
  /** What she said while looking it up, such as "Let me check". */
  before?: string;
  /** Speech in the current call can still be added. */
  open?: boolean;
  /** When the last words were heard, in milliseconds from the start of the call. */
  heardUntil?: number;
  /** Set when the member corrected the due dates. A higher number is more recent. */
  correctedAt?: number;
}

/** A message before it has been given its id. */
export type NewMessage = Omit<Message, "id">;

let nextId = 1;

/** Add a message. Returns a new list, as React needs. */
export function add(messages: Message[], message: NewMessage): Message[] {
  return [...messages, { ...message, id: nextId++ }];
}

/** Never give a new message an id that a saved one already has. */
export function reserveIds(messages: Message[]): void {
  for (const m of messages) nextId = Math.max(nextId, m.id + 1, (m.correctedAt ?? 0) + 1);
}

/** The due dates shown with a message, if any. */
export const cardOf = (m: Message) => m.answer?.deadlines ?? m.letter?.deadlines ?? null;

/** Which message the marks on the handbook belong to, if any. */
export function markedBy(messages: Message[], page: { from?: number; cited?: Citation[]; quote?: string }): number | undefined {
  if (!page.cited && !page.quote) return undefined;
  if (page.from) return page.from;
  return messages.findLast((m) =>
    page.cited ? m.answer?.citations === page.cited : (cardOf(m) ?? m.job?.answer?.deadlines)?.deadlines.some((d) => d.quote === page.quote),
  )?.id;
}

/** A bubble that holds only what someone said. */
const isSpeech = (m: Message) => m.channel === "voice" && !m.answer && !m.letter && !m.job && !m.problem;

/** A shorter silence than this is a breath, not the end of someone's turn. */
const BREATH_MS = 1200;
/** After a gap this long inside a turn, the next piece is a new word even without a space. */
const NEW_WORD_MS = 400;

/** Join two pieces of a transcript. OpenAI leaves out the space when it starts a new sentence. */
export function glue(text: string, delta: string, pause: number): string {
  if (!text) return delta.trimStart();
  const wordNext = /^[\p{L}\p{N}]/u.test(delta);
  // Chinese and Japanese are written without spaces.
  const spaceless = /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}]/u.test(text.at(-1)! + delta[0]);
  const newSentence = /[.!?]$/.test(text) && /^\p{Lu}/u.test(delta);
  const missing = !/\s$/.test(text) && wordNext && !spaceless && (newSentence || pause >= NEW_WORD_MS);
  return text + (missing ? " " : "") + delta;
}

/**
 * Add a piece of speech to its speaker's turn. Pieces have no end marker, and two people can talk
 * at once, so a turn ends only when something newer was said and this speaker had paused.
 */
export function addSpeech(messages: Message[], role: Message["role"], delta: string, start = 0, end = start): Message[] {
  const at = messages.findLastIndex((m) => m.role === role && m.open);
  const last = messages[at];
  if (last) {
    const pause = start - (last.heardUntil ?? start);
    if (at === messages.length - 1 || pause < BREATH_MS) {
      const heard = { heardUntil: Math.max(end, last.heardUntil ?? 0) };
      // Words that deliver an answer belong to it. A second bubble would repeat it.
      return messages.with(
        at,
        isSpeech(last)
          ? { ...last, ...heard, text: glue(last.text, delta, pause) }
          : { ...last, ...heard, spoken: glue(last.spoken ?? "", delta, pause) },
      );
    }
  }
  if (!delta.trim()) return messages;
  return add(messages, { role, text: delta.trimStart(), channel: "voice", open: true, heardUntil: end });
}

/** Add an answer that Nora is about to say. It takes the place of "Let me check". */
export function addSpokenAnswer(messages: Message[], message: NewMessage): Message[] {
  const asked = messages.findLastIndex((m) => m.role === "user");
  // The voice model sometimes looks the same thing up twice for one question. Update what is shown.
  const twin = messages.findLastIndex(
    (m, i) => i > asked && !!m.open && ((!!m.letter && !!message.letter) || (!!m.answer && m.text === message.text)),
  );
  if (twin >= 0) return messages[twin]!.correctedAt ? messages : messages.with(twin, { ...messages[twin]!, ...message });
  const at = messages.findLastIndex((m, i) => i > asked && m.role === "nora" && !!m.open && isSpeech(m));
  // Never fold away words that sent someone to 911 or 988.
  const waiting = at >= 0 && !mentionsHelp(messages[at]!.text) ? messages[at] : undefined;
  const rest = waiting ? messages.toSpliced(at, 1) : messages;
  return add(rest, { ...message, spoken: "", before: waiting?.text, open: true, heardUntil: waiting?.heardUntil });
}

/** The call is over, so nothing more can be added to what was said in it. */
export const endSpeech = (messages: Message[]) => messages.map((m) => (m.open ? { ...m, open: false } : m));

/** What Nora said with an answer that the answer doesn't show: her questions, and any call for help. */
export function onlySpoken({ spoken = "", text }: Message): string[] {
  const sentences = spoken.match(/[^.!?؟。？！।]+[.!?؟。？！।]*/g) ?? [];
  return sentences
    .map((s) => s.trim())
    .filter((s) => /[?؟？]$/.test(s) || (mentionsHelp(s) && !mentionsHelp(text)))
    .filter((s) => !text.includes(s));
}

/** Put a corrected card of due dates in its message, and make it the one that counts. */
export function correct(messages: Message[], id: number, card: DeadlineCard): Message[] {
  return messages.map((m) => {
    if (m.id !== id) return m;
    const correctedAt = nextId++;
    if (m.answer) return { ...m, correctedAt, answer: { ...m.answer, deadlines: card } };
    if (!m.letter) return m;
    const letter = { ...m.letter, deadlines: card, problem: null };
    return { ...m, correctedAt, letter, text: describeLetter(letter, m.language) };
  });
}

/**
 * A saved message as it stands today. "5 days left" is only true on the day it was written, so every
 * date is counted again. The due dates themselves never change.
 */
export function recount(m: Message, today: string): Message {
  /** One date, counted from today. */
  const fresh = <T extends { due: string }>(step: T): T => ({ ...step, ...standing(step.due, today) });
  /** A due date card, counted from today. */
  const card = (c: DeadlineCard | null) => c && { ...c, today, deadlines: c.deadlines.map(fresh) };
  /** An answer, with every date in it counted from today. */
  const reply = (a: Answer): Answer => ({
    ...a,
    deadlines: card(a.deadlines),
    appointment: a.appointment && { ...a.appointment, steps: a.appointment.steps.map(fresh) },
    heads_up: a.heads_up && { ...a.heads_up, step: a.heads_up.step && fresh(a.heads_up.step) },
  });
  const letter = m.letter && { ...m.letter, deadlines: card(m.letter.deadlines) };
  return {
    ...m,
    answer: m.answer && reply(m.answer),
    job: m.job && { ...m.job, answer: m.job.answer && reply(m.job.answer) },
    letter,
    text: letter ? describeLetter(letter, m.language) : m.text,
  };
}

/** The letter the conversation is about, however long ago it was shown, with any correction. */
export function memberLetter(messages: Message[]): MemberLetter | null {
  /** When a letter was shown, or last corrected. */
  const when = (m: Message) => m.correctedAt ?? m.id;
  const all = messages.filter((m) => cardOf(m) || (m.letter && m.letter.letter.readable));
  // A question about a relative's letter must not replace the member's own.
  const own = all.filter((m) => !m.answer?.about_someone_else);
  const known = own.length ? own : all;
  const newest = known.reduce<Message | null>((a, b) => (a && when(a) > when(b) ? a : b), null);
  if (!newest) return null;
  const card = cardOf(newest);
  const seen = known.findLast((m) => m.letter)?.letter?.letter;
  const read = newest.letter?.letter;
  const printed = seen?.date_as_printed && `Date printed on it: ${seen.date_as_printed}.`;
  return {
    letter_type: card ? card.letter_type : (read?.letter_type ?? null),
    letter_date: card ? card.letter_date : (read?.letter_date ?? null),
    waiver_services: card?.waiver_services ?? read?.waiver_services ?? false,
    favorable: card ? null : (read?.favorable ?? null),
    reading: [seen?.decision, seen?.to_do, printed].filter(Boolean).join(" ").slice(0, 1500),
    someone_else: !own.length,
  };
}

/** The due dates as one sentence, for the model to read or say. */
export function deadlineSummary(card: DeadlineCard): string {
  const kinds: Record<string, string> = {
    adverse_benefit_determination: "denial letter dated",
    appeal_decision_notice: "appeal decision notice dated",
    hearing_dismissal_notice: "hearing Dismissal Notice received",
  };
  if (!card.letter_date) {
    const missing = card.counted_from === "received" ? "day the member received the Dismissal Notice" : "date printed on the letter";
    return `No due dates yet. Ask for the ${missing}.`;
  }
  const dates = card.deadlines
    .map((d) => `${d.title}: ${{ passed: "PASSED on", today: "TODAY is the last day,", open: "by" }[d.status]} ${d.due_text}${d.key.endsWith("keep_services") && d.status !== "passed" ? `. ${d.note}` : ""}`)
    .join("; ");
  return `Due dates for the ${kinds[card.letter_type]} ${card.letter_date_text}. ${dates}.`;
}

/** The dates around an appointment as one sentence, for a model. */
export const appointmentSummary = (card: AppointmentCard) =>
  `Dates for the appointment. ${card.steps.map((step) => stepLine(step, "en")).join(" ")}`;

/** A heads-up in the member's language, with its date filled in. */
export const headsUpText = ({ text, step }: HeadsUp, code: string) =>
  say(code, text, { date: step ? longDate(step.due, code) : "" });

/** The heads-ups already given in this conversation. An appointment card says two of them itself. */
export const headsUpsShown = (messages: Message[]) => [
  ...new Set(
    messages.flatMap(({ answer }) => [
      ...(answer?.heads_up ? [answer.heads_up.key] : []),
      ...(answer?.appointment ? ["ride", "bring_cards"] : []),
    ]),
  ),
];

/** What a paused or finished job shows, in words a model can use. */
function jobSummary({ proposal, appeal }: JobResult): string {
  if (appeal) return "[On screen: a draft of the appeal letter, for the member to check and send]";
  if (!proposal) return "";
  return `[Nora asked whether to draft an appeal of "${proposal.service}", letter dated ${longDate(proposal.letter_date, "en")}. The buttons are on screen]`;
}

/** Where a highlight or a quote is, in words. */
export const placeOf = ({ page }: { page: number | null }) => (page ? `page ${page}` : "a cover page");

/** What the model needs to remember, including what was only shown on screen. */
export function toHistory(messages: Message[]): Turn[] {
  return messages
    .filter((m) => !m.problem && !m.note && !m.web && m.text.trim())
    .slice(-10)
    .map((m) => {
      const card = cardOf(m);
      const asked = onlySpoken(m);
      const about = m.passage ? `[About the words highlighted on ${placeOf(m.passage)}: "${m.passage.text}"]\n` : "";
      const text = [
        about + withoutMarkers(m.text),
        card && `[On screen: ${deadlineSummary(card)}]`,
        m.answer?.appointment && `[On screen: ${appointmentSummary(m.answer.appointment)}]`,
        m.answer?.heads_up && `[Nora also mentioned: ${headsUpText(m.answer.heads_up, "en")}]`,
        m.job && jobSummary(m.job),
        asked.length && `[Nora also said: ${asked.join(" ")}]`,
      ];
      return {
        role: m.role === "user" ? "user" : "assistant",
        text: text.filter(Boolean).join("\n").slice(0, 4000),
      } as Turn;
    });
}

/** What Nora says after reading a letter, including what to do when she could not. */
export function describeLetter({ letter, deadlines, problem }: LetterResult, code = "en"): string {
  /** A fixed sentence in the member's language. */
  const t = (english: string, values = {}) => say(code, english, values);
  // A scam must be named before anything it says is repeated.
  const scam = letter.asks_for_money
    ? t("Be careful: this letter asks for money. Illinois will never ask you for money to renew or apply for Medicaid. Don't pay or call the number on it. Call Member Services at 1-866-329-4701 (TTY: 711) first.")
    : "";
  const decision = [scam, letter.decision].filter(Boolean).join(" ");
  /** The parts that aren't empty, as one text. */
  const join = (...parts: string[]) => parts.filter(Boolean).join(" ");
  if (deadlines && !deadlines.letter_date && deadlines.counted_from === "received") {
    return join(
      decision,
      t("You have 10 days from the day you got this notice to ask for a new hearing. What day did it arrive? Enter it below."),
    );
  }
  if (deadlines?.letter_date) {
    const late = deadlines.deadlines
      .filter((d) => d.status !== "open")
      .map((d) =>
        t(d.status === "passed" ? "{step}: this date has passed. It was {date}." : "{step}: today is the last day, {date}.", {
          step: t(d.title),
          date: longDate(d.due, code),
        }),
      );
    const date = longDate(deadlines.letter_date, code);
    const check =
      deadlines.counted_from === "received"
        ? t("Please check that you received the notice on {date}. Your due date is below.", { date })
        : t("Please check that {date} is the date printed on your letter. Your due dates are below.", { date });
    return join(decision, ...late, check);
  }
  if (problem) return t(problem);
  if (letter.favorable && letter.letter_type) {
    return join(decision, t("This was decided in your favor, so you don't need to appeal. Keep the letter."));
  }
  if (!letter.readable) {
    return t("I can't read that clearly. Try again with the whole letter in view, flat and in good light.");
  }
  if (letter.letter_type) {
    return join(decision, t("I can see what the letter is, but not its date. What date is printed on it?"));
  }
  if (decision || letter.to_do) {
    return join(decision, letter.to_do ?? "", t("Please check any dates against your letter. You can ask me about it."));
  }
  return t("I don't know this kind of letter, so I can't work out due dates from it. You can still ask me about it.");
}
