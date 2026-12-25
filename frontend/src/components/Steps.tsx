/** What Nora has done so far in a job, in plain words. */

import type { JobStep } from "../lib/api";
import { say } from "../lib/text";

/** The words for each step. */
function words({ key, page }: JobStep, code: string): string {
  if (key === "letter") return say(code, "Read what your letter says");
  if (key === "handbook") return page ? say(code, "Checked page {page}", { page }) : say(code, "Checked the handbook");
  if (key === "dates") return say(code, "Worked out your due dates");
  if (key === "appointment") return say(code, "Worked out the dates before your appointment");
  if (key === "draft") return say(code, "Drafted your appeal letter");
  return say(code, "Checked the reply against the handbook");
}

/** A list, so a screen reader reads each step as it arrives. */
export const Steps = ({ steps, language }: { steps: JobStep[]; language: string }) => (
  <ol className="steps" lang={language}>
    {steps.map((step) => (
      <li key={`${step.key}${step.page}`}>{words(step, language)}</li>
    ))}
  </ol>
);
