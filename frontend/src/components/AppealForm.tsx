/** Drafts an appeal letter from a denial letter's date. The member edits it and sends it. */

import { useState, type FormEvent } from "react";
import { api, type AppealLetter } from "../lib/api";
import { say } from "../lib/text";
import { CopyButton } from "./CopyButton";
import { Help } from "./Help";
import type { PageTarget } from "./PdfPage";

interface Props {
  letterDate: string;
  /** The code of the language for the form. The letter itself is always in English. */
  language: string;
  /** What was read from the letter, if it was photographed. */
  decision: string;
  /** False once the 10 days for keeping services have passed. */
  canKeepServices: boolean;
  onShowPage: (target: PageTarget) => void;
}

export function AppealForm({ letterDate, language, decision, canKeepServices, onShowPage }: Props) {
  const t = (english: string) => say(language, english);
  const [open, setOpen] = useState(false);
  const [service, setService] = useState(decision);
  const [reason, setReason] = useState("");
  const [keep, setKeep] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [letter, setLetter] = useState<AppealLetter | null>(null);

  /** Ask for a draft. Writing it again replaces the last one, edits included. */
  async function write(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setProblem("");
    try {
      setLetter(await api.appeal(letterDate, service, reason, keep && canKeepServices));
    } catch (error) {
      setProblem((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  /** Save the edited letter as a file. It is made here and never uploaded. */
  function download() {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([letter!.text], { type: "text/plain" }));
    link.download = "appeal-letter.txt";
    link.click();
    URL.revokeObjectURL(link.href);
  }

  if (!open) {
    return (
      <button className="primary write-appeal" onClick={() => setOpen(true)}>
        {t("Write my appeal letter")}
      </button>
    );
  }
  return (
    <form className="appeal" onSubmit={write}>
      <h3>{t("Your appeal letter")}</h3>
      <label>
        {t("What was denied, reduced or stopped?")}
        <input value={service} maxLength={400} onChange={(e) => setService(e.target.value)} />
      </label>
      <label>
        {t("Why do you disagree? Use your own words, in any language.")}
        <textarea rows={3} value={reason} maxLength={1500} onChange={(e) => setReason(e.target.value)} />
      </label>
      {canKeepServices && (
        <label className="check">
          <input type="checkbox" checked={keep} onChange={(e) => setKeep(e.target.checked)} />
          {t("Ask to keep my services during the appeal. I may have to pay for them if I lose.")}
        </label>
      )}
      <button className="primary" disabled={busy}>
        {t(busy ? "Writing" : letter ? "Write it again" : "Write it")}
      </button>
      {problem && (
        <div className="notice" role="alert">
          <p>{t(problem)}</p>
          {/* Nobody read the reason, so it may have held a cry for help. */}
          <Help language={language} />
        </div>
      )}
      {letter?.crisis && (
        <div className="crisis" role="alert">
          <p>{t("You don't have to face this alone. If you might hurt yourself or someone else, get help now.")}</p>
          <Help language={language} />
          <p>{t("I left those words out of your letter.")}</p>
        </div>
      )}
      {letter && (
        <>
          <label>
            {t("Check every line and fill in the [blanks]")}
            <textarea
              rows={letter.text.split("\n").length + 3}
              value={letter.text}
              onChange={(e) => setLetter({ ...letter, text: e.target.value })}
            />
          </label>
          <div className="answer-tools">
            <CopyButton label="Copy letter" text={() => letter.text} />
            <button type="button" onClick={download}>
              Download
            </button>
          </div>
          <p>
            Nora doesn't send this. Mail it to the address in the letter, fax it to {letter.fax}, or email it to{" "}
            {letter.email}. Keep a copy.
          </p>
          <button
            type="button"
            className="cite"
            onClick={() => onShowPage({ pdfPage: letter.page + 2, quote: letter.email })}
          >
            How to send it, page {letter.page}
          </button>
        </>
      )}
    </form>
  );
}
