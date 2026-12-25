/** What shows while Nora works: a page being read, line by line, with a highlighter. */

import type { JobStep } from "../lib/api";
import { Steps } from "./Steps";

interface Props {
  /** What she is doing, such as "Checking the handbook". */
  doing: string;
  /** What she has finished so far, if it is a job. */
  steps: JobStep[];
  language: string;
  onCancel: () => void;
}

/** The drawing is only decoration. The words say the same thing. */
export const Thinking = ({ doing, steps, language, onCancel }: Props) => (
  <div className="working">
    {steps.length > 0 && <Steps steps={steps} language={language} />}
    <p className="busy">
      <i className="reading" aria-hidden="true">
        <b />
        <b />
        <b />
      </i>
      {/* A new key lets each new step fade in. */}
      <span key={doing}>{doing}</span>
      <button onClick={onCancel}>Cancel</button>
    </p>
  </div>
);
