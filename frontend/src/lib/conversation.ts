/** The one conversation shared by typing, talking and showing a letter. */

import type { Answer, DeadlineCard, LetterResult, Passage, Turn } from "./api";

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
  /** The words the member had highlighted when asking. */
  passage?: Passage;
  /** An error message. It is shown, but never sent to the model. */
  problem?: boolean;
}

/** A message before it has been given its id. */
export type NewMessage = Omit<Message, "id">;

let nextId = 1;

/** Add a message. Returns a new list, as React needs. */
export function add(messages: Message[], message: NewMessage): Message[] {
  return [...messages, { ...message, id: nextId++ }];
}

/** Voice transcripts arrive as fragments with no end marker, so join them until the speaker changes. */
export function addSpeech(messages: Message[], role: Message["role"], delta: string): Message[] {
  // A result card can land while the member is still talking. Their sentence stays in one piece.
  const isCard = (m: Message) => !!(m.answer || m.letter);
  const at = role === "user" ? messages.findLastIndex((m) => !isCard(m)) : messages.length - 1;
  const last = messages[at];
  if (last && last.role === role && last.channel === "voice" && !isCard(last)) {
    return messages.with(at, { ...last, text: last.text + delta });
  }
  return delta.trim() ? add(messages, { role, text: delta.trimStart(), channel: "voice" }) : messages;
}

/** The due dates as one sentence, for the model to read or say. */
export function deadlineSummary(card: DeadlineCard): string {
  const kind =
    card.letter_type === "adverse_benefit_determination" ? "denial letter" : "appeal decision notice";
  const dates = card.deadlines
    .map((d) => `${d.title}: ${d.status === "passed" ? "passed on" : "by"} ${d.due_text}`)
    .join("; ");
  return `Due dates for the ${kind} dated ${card.letter_date_text}. ${dates}.`;
}

/** Where a highlight is, in words. */
export const placeOf = (passage: Passage) => (passage.page ? `page ${passage.page}` : "a cover page");

/** What the model needs to remember, including what was only shown on screen. */
export function toHistory(messages: Message[]): Turn[] {
  return messages
    .filter((m) => !m.problem && m.text.trim())
    .slice(-10)
    .map((m) => {
      const card = m.answer?.deadlines ?? m.letter?.deadlines;
      const about = m.passage ? `[About the words highlighted on ${placeOf(m.passage)}: "${m.passage.text}"]\n` : "";
      const text = about + (card ? `${m.text}\n[On screen: ${deadlineSummary(card)}]` : m.text);
      return { role: m.role === "user" ? "user" : "assistant", text: text.slice(0, 4000) } as Turn;
    });
}

/** What Nora says after reading a letter, including what to do when she could not. */
export function describeLetter({ letter, deadlines, problem }: LetterResult): string {
  if (deadlines) {
    const decision = letter.decision ? `${letter.decision} ` : "";
    return `${decision}Please check that ${deadlines.letter_date_text} is the date printed on your letter. Your due dates are below.`;
  }
  if (problem) return problem;
  if (!letter.readable) {
    return "I can't read that clearly. Try again with the whole letter in view, flat and in good light.";
  }
  if (!letter.letter_type) {
    return "That doesn't look like a denial letter or an appeal decision, so I can't work out due dates from it. You can still ask me about it.";
  }
  return "I can see what the letter is, but not its date. What date is printed on it?";
}
