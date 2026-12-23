/** Runs the tools the live model asks for, using the same checked API as typed questions. */

import type { Answer, Api, DeadlineCard, LetterResult, LetterType, Turn } from "./api";
import { deadlineSummary, describeLetter } from "./conversation";

export interface ToolContext {
  api: Api;
  history: () => Turn[];
  /** Resolves to null when the camera is off. */
  photo: () => Promise<Blob | null>;
  showAnswer: (answer: Answer) => void;
  showLetter: (result: LetterResult) => void;
  showDeadlines: (card: DeadlineCard) => void;
}

export async function runTool(name: string, rawArguments: string, context: ToolContext): Promise<object> {
  try {
    const args = JSON.parse(rawArguments || "{}");
    switch (name) {
      case "ask_handbook": {
        const answer = await context.api.ask(String(args.question).slice(0, 1000), context.history());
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
