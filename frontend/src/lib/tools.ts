/** Runs the tools the live model asks for, using the same checked API as typed questions. */

import type { Answer, Api, DeadlineCard, JobKind, JobResult, LetterResult, LetterType, MemberLetter, Passage, Turn } from "./api";
import { appointmentSummary, deadlineSummary, describeLetter, headsUpText, placeOf } from "./conversation";
import { longDate, NOT_CHECKED, withoutMarkers } from "./text";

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
  /** The heads-ups already given. */
  headsUpsShown: () => string[];
  /** Start a job, show it on screen as it goes, and give back how far it got. */
  startJob: (kind: JobKind, question: string) => Promise<JobResult>;
  /** The language for what is read from a letter, or null for English. */
  letterLanguage: () => string | null;
  /** Resolves to null when the camera is off. */
  photo: () => Promise<Blob | null>;
  showAnswer: (answer: Answer) => void;
  showLetter: (result: LetterResult) => void;
  showDeadlines: (card: DeadlineCard, someoneElse: boolean) => void;
}

/** An answer in words the voice model can say. */
const answerForVoice = (answer: Answer) => ({
  status: answer.status,
  answer: withoutMarkers(answer.answer),
  must_say: answer.support === "unchecked" ? NOT_CHECKED : null,
  due_dates: answer.deadlines ? deadlineSummary(answer.deadlines) : null,
  appointment: answer.appointment ? appointmentSummary(answer.appointment) : null,
  also_mention: answer.heads_up ? headsUpText(answer.heads_up, "en") : null,
  on_screen: answer.citations.map((c) => `handbook ${placeOf(c)}`),
});

/** How far a job got, for the voice model. Only a press on the screen can approve a draft. */
export function jobForVoice(job: JobResult): object {
  if (job.state === "waiting") {
    const { letter_date, service } = job.proposal!;
    return {
      status: "waiting_for_the_member",
      ask: `Is the letter dated ${longDate(letter_date, "en")}, and is it about this: ${service}? If so, press Yes on the screen.`,
      rule: "Nothing is drafted yet. Only the button on the screen counts as a yes, not a spoken one.",
    };
  }
  return { ...answerForVoice(job.answer!), appeal_letter: job.appeal ? "A draft is on the screen, to check and send" : null };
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
          {
            passage: context.passage(),
            language: context.language(),
            letter: context.letter(),
            headsUpsShown: context.headsUpsShown(),
          },
        );
        if (answer.job) return jobForVoice(await context.startJob(answer.job, String(args.question).slice(0, 1000)));
        context.showAnswer(answer);
        const button = answer.web ? "The screen has a button called Check official websites, if they want it" : null;
        return { ...answerForVoice(answer), button };
      }
      case "start_job":
        return jobForVoice(await context.startJob(args.kind as JobKind, String(args.request).slice(0, 1000)));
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
