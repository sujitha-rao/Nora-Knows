/** The pause before an appeal is drafted: what it would be about, and yes, no or a change. */

import { useState, type FormEvent } from "react";
import type { JobReply, JobResult } from "../lib/api";
import { deadlineLines, longDate, reveal, say } from "../lib/text";

interface Props {
  job: JobResult;
  /** The member has already replied, or a newer question has taken its place. */
  settled: boolean;
  busy: boolean;
  language: string;
  onReply: (reply: JobReply, words?: string) => void;
}

/** Nothing here can be edited in place. A change goes back to Nora in words, and she asks again. */
export function Confirm({ job, settled, busy, language, onReply }: Props) {
  const [changing, setChanging] = useState(false);
  const [words, setWords] = useState("");
  /** Nora's own words in the member's language. */
  const t = (english: string, values = {}) => say(language, english, values);
  const { letter_date, service, reason, keep_services, someone_else } = job.proposal!;
  const card = job.answer?.deadlines;

  /** Send what is wrong. */
  function send(event: FormEvent) {
    event.preventDefault();
    if (words.trim()) onReply("change", words.trim());
  }

  return (
    <div className="confirm" lang={language} dir="auto">
      <dl>
        <dt>{t("Date on the letter")}</dt>
        <dd>{longDate(letter_date, language)}</dd>
        <dt>{t("What was denied, reduced or stopped?")}</dt>
        <dd>{service}</dd>
        {reason && (
          <>
            <dt>{t("Your reason")}</dt>
            <dd>{reason}</dd>
          </>
        )}
      </dl>
      {someone_else && <p>{t("This letter was sent to someone else, so they need to sign the appeal.")}</p>}
      {keep_services && <p>{t("The letter will ask to keep the services. You may have to pay for them if you lose.")}</p>}
      {card && (
        <ul>
          {deadlineLines(card, language).map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      )}
      {!settled && (
        <>
          <p>
            <strong>{t("Is this right? Should I draft the appeal letter?")}</strong>{" "}
            {t("You check it and send it yourself.")}
          </p>
          <div className="choices">
            <button className="primary" disabled={busy} onClick={() => onReply("yes")}>
              {t("Yes, draft it")}
            </button>
            <button disabled={busy} onClick={() => onReply("no")}>
              {t("No, don't draft it")}
            </button>
            <button disabled={busy} aria-expanded={changing} onClick={() => setChanging(!changing)}>
              {t("Something is wrong")}
            </button>
          </div>
          {changing && (
            <form ref={reveal} onSubmit={send}>
              <label>
                {t("What should change?")}
                <input autoFocus value={words} maxLength={500} onChange={(e) => setWords(e.target.value)} />
              </label>
              <button className="primary" disabled={busy || !words.trim()}>
                {t("Send the change")}
              </button>
            </form>
          )}
        </>
      )}
    </div>
  );
}
