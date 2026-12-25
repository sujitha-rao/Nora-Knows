/** The card of due dates that follows a letter. */

import { useEffect, useRef, useState } from "react";
import { api, type DeadlineCard, type LetterType } from "../lib/api";
import { remaining, say } from "../lib/text";
import { AppealForm, type Draft } from "./AppealForm";
import { DateTile } from "./DateTile";
import type { PageTarget } from "./PdfPage";
import { Reminder } from "./Reminder";
import { SaveDates } from "./SaveDates";

/** The letters that start a deadline, in plain words. */
const KINDS: Record<LetterType, string> = {
  adverse_benefit_determination: "Service denied or reduced",
  appeal_decision_notice: "Decision on my appeal",
  hearing_dismissal_notice: "Hearing dismissed because I missed it",
};
/** This one counts from the day it arrived. The others count from the date printed on them. */
const fromArrival = (kind: LetterType) => kind === "hearing_dismissal_notice";

interface Props {
  card: DeadlineCard;
  /** What the letter decided, if it was photographed. */
  decision: string;
  /** An appeal letter that Nora has already drafted for this card. */
  draft?: Draft;
  /** The code of the language to show it in. */
  language: string;
  /** Called with the new card after a correction, so the rest of the conversation uses it too. */
  onCorrect: (card: DeadlineCard) => void;
  onShowPage: (target: PageTarget) => void;
}

/** Due dates worked out by the server. Changing the date or letter recalculates them. */
export function Deadlines({ card, decision, draft, language, onCorrect, onShowPage }: Props) {
  const [kind, setKind] = useState(card.letter_type);
  // Two dates, because a printed date must never be used as the day a letter arrived.
  const [printed, setPrinted] = useState(card.counted_from === "printed" ? (card.letter_date ?? "") : "");
  const [received, setReceived] = useState(card.counted_from === "received" ? (card.letter_date ?? "") : "");
  const [problem, setProblem] = useState("");
  const arrival = fromArrival(kind);
  const date = arrival ? received : printed;
  const report = useRef(onCorrect);
  report.current = onCorrect;
  /** A fixed sentence in the card's language. */
  const t = (english: string, values = {}) => say(language, english, values);

  // Ask the server again whenever the member corrects the date or the kind of letter.
  useEffect(() => {
    if (kind === card.letter_type && date === (card.letter_date ?? "")) return setProblem("");
    if (!date && kind === card.letter_type) return; // the member is still typing the new date
    let stale = false; // a newer correction has replaced this one
    api
      .deadlines(kind, date || null, card.waiver_services)
      .then((next) => !stale && (report.current(next), setProblem("")))
      .catch((e: Error) => !stale && setProblem(e.message));
    return () => {
      stale = true;
    };
  }, [kind, date, card.waiver_services, card.letter_type, card.letter_date]);

  /** Is there still time for this step? */
  const stillOpen = (key: string) => card.deadlines.some((d) => d.key === key && d.status !== "passed");
  const canAppeal = stillOpen("appeal"); // only a denial letter has this step

  return (
    <div className="deadlines" lang={language}>
      <div className="letter-facts">
        <label>
          {t(arrival ? "Day I received it" : "Date on the letter")}
          <input
            type="date"
            value={date}
            max={card.today}
            onChange={(e) => (arrival ? setReceived : setPrinted)(e.target.value)}
          />
        </label>
        <label>
          {t("What the letter says")}
          <select value={kind} onChange={(e) => setKind(e.target.value as LetterType)}>
            {Object.entries(KINDS).map(([value, label]) => (
              <option key={value} value={value}>
                {t(label)}
              </option>
            ))}
          </select>
        </label>
      </div>
      {problem ? (
        <p className="notice" role="alert">
          {t(problem)}
        </p>
      ) : (
        <ol>
          {card.deadlines.map((d) => (
            <li key={d.key} className={d.status}>
              <DateTile due={d.due} thisYear={card.today.slice(0, 4)} language={language} />
              <div>
                <h3>{t(d.title)}</h3>
                <p className="remaining">{remaining(d.days_left, language)}</p>
                {d.note && <p>{t(d.note)}</p>}
                {d.falls_on_weekend && d.status !== "passed" && (
                  <p>{t("This is a weekend, so aim for the Friday before.")}</p>
                )}
                <div className="date-tools">
                  <button className="cite" onClick={() => onShowPage({ pdfPage: d.page + 2, quote: d.quote })}>
                    {t("{n}-day rule, page {page}", { n: d.rule_days, page: d.page })}
                  </button>
                  <Reminder due={d.due} daysLeft={d.days_left} about={t(d.title)} language={language} />
                </div>
              </div>
            </li>
          ))}
        </ol>
      )}
      {canAppeal && !problem && (
        <AppealForm
          letterDate={card.letter_date!}
          language={language}
          decision={decision}
          draft={draft}
          canKeepServices={stillOpen("appeal_keep_services")}
          onShowPage={onShowPage}
        />
      )}
      {!problem && <SaveDates steps={card.deadlines} language={language} />}
      <p className="caution">{t(card.caution)}</p>
    </div>
  );
}
