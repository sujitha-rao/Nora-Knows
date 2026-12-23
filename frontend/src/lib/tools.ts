/** Runs the tools the live model asks for, using the same checked API as typed questions. */

import type { Answer, Api, DeadlineCard, LetterResult, LetterType, Passage, Turn } from "./api";
import { deadlineSummary, describeLetter } from "./conversation";

/** What the tools need from the app. Passed in, so tests can replace any part. */
export interface ToolContext {
  api: Api;
  history: () => Turn[];
  /** What the member has highlighted right now, so "what does this mean?" works by voice. */
  passage: () => Passage | null;
  /** The language chosen for answers, or null to follow the member. */
  language: () => string | null;
  /** Resolves to null when the camera is off. */
  photo: () => Promise<Blob | null>;
  showAnswer: (answer: Answer) => void;
  showLetter: (result: LetterResult) => void;
  showDeadlines: (card: DeadlineCard) => void;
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
          context.passage(),
          context.language(),
        );
        context.showAnswer(answer);
        return {
          status: answer.status,
          answer: answer.answer,
          due_dates: answer.deadlines ? deadlineSummary(answer.deadlines) : null,
          on_screen: answer.citations.map((c) => `handbook page ${c.page}`),
        };
      }
      case "read_letter": {
        const photo = await context.photo();
        if (!photo) return { error: "The camera is off. Ask the member to press Show a letter." };
        const result = await context.api.letter(photo);
        context.showLetter(result);
        return {
          summary: describeLetter(result),
          due_dates: result.deadlines ? deadlineSummary(result.deadlines) : null,
        };
      }
      case "calculate_deadlines": {
        const card = await context.api.deadlines(
          args.letter_type as LetterType,
          args.letter_date,
          args.waiver_services,
        );
        context.showDeadlines(card);
        return { due_dates: deadlineSummary(card), caution: card.caution };
      }
      default:
        return { error: `There is no tool called ${name}.` };
    }
  } catch (error) {
    return { error: error instanceof Error ? error.message : "That didn't work." };
  }
}
