/** The card of due dates that follows a letter. */

import { useEffect, useRef, useState } from "react";
import { api, type DeadlineCard, type LetterType } from "../lib/api";
import { formatDate, say } from "../lib/text";
import { AppealForm } from "./AppealForm";
import type { PageTarget } from "./PdfPage";

/** The letters that start a deadline, in plain words. */
const KINDS: Record<LetterType, string> = {
  adverse_benefit_determination: "Service denied or reduced",
  appeal_decision_notice: "Decision on my appeal",
  hearing_dismissal_notice: "Hearing dismissed because I missed it",
};
/** This one counts from the day it arrived. The others count from the date printed on them. */
const fromArrival = (kind: LetterType) => kind === "hearing_dismissal_notice";

/** How long is left, in words. */
const remaining = (days: number, code: string) =>
  days > 1
    ? say(code, "{n} days left", { n: days })
    : say(code, days === 1 ? "1 day left" : days === 0 ? "Last day is today" : "Passed");

interface Props {
  card: DeadlineCard;
  /** What the letter decided, if it was photographed. */
  decision: string;
  /** The code of the language to show it in. */
  language: string;
  /** Called with the new card after a correction, so the rest of the conversation uses it too. */
  onCorrect: (card: DeadlineCard) => void;
  onShowPage: (target: PageTarget) => void;
}

/** Due dates worked out by the server. Changing the date or letter recalculates them. */
export function Deadlines({ card, decision, language, onCorrect, onShowPage }: Props) {
  const [kind, setKind] = useState(card.letter_type);
  // Two dates, because a printed date must never be used as the day a letter arrived.
  const [printed, setPrinted] = useState(card.counted_from === "printed" ? (card.letter_date ?? "") : "");
  const [received, setReceived] = useState(card.counted_from === "received" ? (card.letter_date ?? "") : "");
  const [problem, setProblem] = useState("");
  const arrival = fromArrival(kind);
  const date = arrival ? received : printed;
  const report = useRef(onCorrect);
  report.current = onCorrect;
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
          {card.deadlines.map((d) => {
            /** One part of the due date, for the calendar tile. */
            const part = (style: Intl.DateTimeFormatOptions) => formatDate(d.due, language, style);
            return (
              <li key={d.key} className={d.status}>
                <time dateTime={d.due}>
                  <span>{part({ month: "short" })}</span>
                  <strong>{Number(d.due.slice(8))}</strong>
                  <span>
                    {part({ weekday: "short" })}
                    {d.due.slice(0, 4) !== card.today.slice(0, 4) && `, ${d.due.slice(0, 4)}`}
                  </span>
                </time>
                <div>
                  <h3>{t(d.title)}</h3>
                  <p className="remaining">{remaining(d.days_left, language)}</p>
                  {d.note && <p>{t(d.note)}</p>}
                  {d.falls_on_weekend && d.status !== "passed" && (
                    <p>{t("This is a weekend, so aim for the Friday before.")}</p>
                  )}
                  <button className="cite" onClick={() => onShowPage({ pdfPage: d.page + 2, quote: d.quote })}>
                    {t("{n}-day rule, page {page}", { n: d.rule_days, page: d.page })}
                  </button>
                </div>
              </li>
            );
          })}
        </ol>
      )}
      {canAppeal && !problem && (
        <AppealForm
          letterDate={card.letter_date!}
          language={language}
          decision={decision}
          canKeepServices={stillOpen("appeal_keep_services")}
          onShowPage={onShowPage}
        />
      )}
      <p className="caution">{t(card.caution)}</p>
    </div>
  );
}
