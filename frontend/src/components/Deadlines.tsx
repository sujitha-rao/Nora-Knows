/** The card of due dates that follows a letter. */

import { useEffect, useState } from "react";
import { api, type DeadlineCard, type LetterType } from "../lib/api";
import { AppealForm } from "./AppealForm";
import type { PageTarget } from "./PdfPage";

/** The two letters that start a deadline, in plain words. */
const KINDS: Record<LetterType, string> = {
  adverse_benefit_determination: "Service denied or reduced",
  appeal_decision_notice: "Decision on my appeal",
};

/** Split a date into the parts shown on its calendar tile. */
const short = (iso: string) => {
  const [y, m, d] = iso.split("-").map(Number);
  // Built from its parts, because parsing the text would shift the day in some time zones.
  const day = new Date(y!, m! - 1, d!);
  return {
    month: day.toLocaleDateString("en-US", { month: "short" }),
    day: day.getDate(),
    weekday: day.toLocaleDateString("en-US", { weekday: "short" }),
    year: y,
  };
};

/** How long is left, in words. */
const remaining = (days: number) =>
  days > 1 ? `${days} days left` : days === 1 ? "1 day left" : days === 0 ? "Last day is today" : "Passed";

interface Props {
  card: DeadlineCard;
  /** Waiver services have fewer ways to appeal. */
  waiver?: boolean;
  /** What the letter decided, if it was photographed. */
  decision?: string;
  onShowPage: (target: PageTarget) => void;
}

/** Due dates worked out by the server. Changing the date or letter recalculates them. */
export function Deadlines({ card: first, waiver = false, decision = "", onShowPage }: Props) {
  const [card, setCard] = useState(first);
  const [kind, setKind] = useState(first.letter_type);
  const [date, setDate] = useState(first.letter_date);
  const [problem, setProblem] = useState("");

  // Ask the server again whenever the member corrects the date or the kind of letter.
  useEffect(() => {
    if (kind === card.letter_type && date === card.letter_date) return setProblem("");
    if (!date) return;
    let stale = false; // a newer correction has replaced this one
    api
      .deadlines(kind, date, waiver)
      .then((next) => !stale && (setCard(next), setProblem("")))
      .catch((e: Error) => !stale && setProblem(e.message));
    return () => {
      stale = true;
    };
  }, [kind, date, waiver, card.letter_type, card.letter_date]);

  /** Is there still time for this step? */
  const stillOpen = (key: string) => card.deadlines.some((d) => d.key === key && d.status !== "passed");
  const canAppeal = stillOpen("appeal"); // only a denial letter has this step

  return (
    <div className="deadlines">
      <div className="letter-facts">
        <label>
          Date on the letter
          <input type="date" value={date} max={card.today} onChange={(e) => setDate(e.target.value)} />
        </label>
        <label>
          What the letter says
          <select value={kind} onChange={(e) => setKind(e.target.value as LetterType)}>
            {Object.entries(KINDS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </div>
      {problem ? (
        <p className="notice" role="alert">
          {problem}
        </p>
      ) : (
        <ol>
          {card.deadlines.map((d) => {
            const due = short(d.due);
            return (
              <li key={d.key} className={d.status}>
                <time dateTime={d.due}>
                  <span>{due.month}</span>
                  <strong>{due.day}</strong>
                  <span>
                    {due.weekday}
                    {d.due.slice(0, 4) !== card.today.slice(0, 4) && `, ${due.year}`}
                  </span>
                </time>
                <div>
                  <h3>{d.title}</h3>
                  <p className="remaining">{remaining(d.days_left)}</p>
                  {d.note && <p>{d.note}</p>}
                  {d.falls_on_weekend && d.status !== "passed" && (
                    <p>This is a weekend, so aim for the Friday before.</p>
                  )}
                  <button className="cite" onClick={() => onShowPage({ pdfPage: d.page + 2, quote: d.quote })}>
                    {d.rule_days}-day rule, page {d.page}
                  </button>
                </div>
              </li>
            );
          })}
        </ol>
      )}
      {canAppeal && !problem && (
        <AppealForm
          letterDate={card.letter_date}
          decision={decision}
          canKeepServices={stillOpen("appeal_keep_services")}
          onShowPage={onShowPage}
        />
      )}
      <p className="caution">{card.caution}</p>
    </div>
  );
}
