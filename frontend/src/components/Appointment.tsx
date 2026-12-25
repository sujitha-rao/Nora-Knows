/** The card of dates around a doctor's appointment. */

import type { AppointmentCard } from "../lib/api";
import { remaining, say } from "../lib/text";
import { todayInIllinois } from "../lib/saved";
import { DateTile } from "./DateTile";
import type { PageTarget } from "./PdfPage";
import { Reminder } from "./Reminder";
import { SaveDates } from "./SaveDates";

interface Props {
  card: AppointmentCard;
  language: string;
  onShowPage: (target: PageTarget) => void;
}

/** What to do and by when, soonest first. The server worked out every date. */
export function Appointment({ card, language, onShowPage }: Props) {
  /** Nora's own words in the member's language. */
  const t = (english: string, values = {}) => say(language, english, values);
  return (
    <div className="deadlines" lang={language}>
      <ol>
        {card.steps.map((step) => (
          <li key={step.key} className={step.status}>
            <DateTile due={step.due} thisYear={todayInIllinois().slice(0, 4)} language={language} />
            <div>
              <h3>{t(step.title)}</h3>
              {step.key !== "appointment" && <p className="remaining">{remaining(step.days_left, language)}</p>}
              {step.note && <p>{t(step.note)}</p>}
              <div className="date-tools">
                <button className="cite" onClick={() => onShowPage({ pdfPage: step.page + 2, quote: step.quote })}>
                  {t("Page {page}", { page: step.page })}
                </button>
                <Reminder due={step.due} daysLeft={step.days_left} about={t(step.title)} language={language} />
              </div>
            </div>
          </li>
        ))}
      </ol>
      <SaveDates steps={card.steps} language={language} />
    </div>
  );
}
