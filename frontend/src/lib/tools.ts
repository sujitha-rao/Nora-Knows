/** Runs the tools the live model asks for, using the same checked API as typed questions. */

import type { Answer, Api, DeadlineCard, LetterResult, LetterType, MemberLetter, Passage, Turn } from "./api";
import { deadlineSummary, describeLetter, placeOf } from "./conversation";
import { withoutMarkers } from "./text";

/** What the tools need from the app. Passed in, so tests can replace any part. */
export interface ToolContext {
  api: Api;
  history: () => Turn[];
  /** What the member has highlighted right now, so "what does this mean?" works by voice. */
  passage: () => Passage | null;
  /** The language chosen for answers, or null to follow the member. */
  language: () => string | null;
  /** The letter the conversation is about, with any corrected date. */
  letter: () => MemberLetter | null;
  /** The language for what is read from a letter, or null for English. */
  letterLanguage: () => string | null;
  /** Resolves to null when the camera is off. */
  photo: () => Promise<Blob | null>;
  showAnswer: (answer: Answer) => void;
  showLetter: (result: LetterResult) => void;
  showDeadlines: (card: DeadlineCard, someoneElse: boolean) => void;
}

/** Run one tool. The result goes to the model, so errors are returned as text and never thrown. */
export async function runTool(name: string, rawArguments: string, context: ToolContext): Promise<object> {
  try {
    const args = JSON.parse(rawArguments || "{}");
    switch (name) {
      case "ask_handbook": {
        const answer = await context.api.ask(
          String(args.question).slice(0, 1000),
          context.history(),
          { passage: context.passage(), language: context.language(), letter: context.letter() },
        );
        context.showAnswer(answer);
        return {
          status: answer.status,
          answer: withoutMarkers(answer.answer),
          due_dates: answer.deadlines ? deadlineSummary(answer.deadlines) : null,
          on_screen: answer.citations.map((c) => `handbook ${placeOf(c)}`),
        };
      }
      case "read_letter": {
        const photo = await context.photo();
        if (!photo) return { error: "The camera is off. Ask the member to press Show a letter." };
        const result = await context.api.letter(photo, context.letterLanguage());
        context.showLetter(result);
        return {
          summary: describeLetter(result),
          due_dates: result.deadlines ? deadlineSummary(result.deadlines) : null,
        };
      }
      case "calculate_deadlines": {
        if (args.date_is_stated === false) {
          return { error: "That date is not exact. Ask for the month and day, as printed on the letter." };
        }
        const card = await context.api.deadlines(
          args.letter_type as LetterType,
          args.letter_date,
          args.waiver_services,
        );
        context.showDeadlines(card, args.someone_else === true);
        return { due_dates: deadlineSummary(card), caution: card.caution };
      }
      default:
        return { error: `There is no tool called ${name}.` };
    }
  } catch (error) {
    return { error: error instanceof Error ? error.message : "That didn't work." };
  }
}
