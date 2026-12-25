/** One useful thing the member didn't ask about, with the page it comes from. */

import type { HeadsUp } from "../lib/api";
import { headsUpText } from "../lib/conversation";
import { say } from "../lib/text";
import type { PageTarget } from "./PdfPage";
import { Prose } from "./Prose";
import { Reminder } from "./Reminder";

interface Props {
  headsUp: HeadsUp;
  language: string;
  onShowPage: (target: PageTarget) => void;
}

/** The note, its page, and a reminder if it has a date. */
export function HeadsUpNote({ headsUp, language, onShowPage }: Props) {
  const { step, page, quote } = headsUp;
  return (
    <section className="heads-up" lang={language} dir="auto">
      <h3>{say(language, "Heads-up")}</h3>
      <Prose text={headsUpText(headsUp, language)} />
      <div className="date-tools">
        <button className="cite" onClick={() => onShowPage({ pdfPage: page + 2, quote })}>
          {say(language, "Page {page}", { page })}
        </button>
        {step && <Reminder due={step.due} daysLeft={step.days_left} about={say(language, step.title)} language={language} />}
      </div>
    </section>
  );
}
