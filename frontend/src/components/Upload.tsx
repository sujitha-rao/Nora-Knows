/** Choosing between the handbook and a PDF of one's own, and uploading that PDF. */

import { useContext, useEffect, useRef, useState, type DragEvent } from "react";
import type { UploadStep } from "../lib/api";
import { MemberContext } from "../lib/member";
import { MAX_MB, MAX_PAGES, MAX_SCANS, progress, whyNot } from "../lib/pdf";
import { sayError } from "../lib/text";
import { Icon } from "./Icon";

interface ModeProps {
  uploading: boolean;
  onPick: (uploading: boolean) => void;
}

/** Two choices at the top of an empty chat. Once a chat has begun, it stays with its document. */
export function ModePicker({ uploading, onPick }: ModeProps) {
  const { shared, uploads, offered } = useContext(MemberContext);
  // Hidden where it is switched off. Where only the demo account can't use it, that account is told why.
  if (!uploads && !(shared && offered)) return null;
  return (
    <div className="modes" role="group" aria-label="What to ask about">
      <button aria-pressed={!uploading} onClick={() => onPick(false)}>
        <Icon name="book" />
        Ask the handbook
      </button>
      <button aria-pressed={uploading} onClick={() => onPick(true)}>
        <Icon name="upload" />
        Upload your own PDF
      </button>
    </div>
  );
}

interface PanelProps {
  language: string;
  /** Have the file read. Rejects with a message to show. */
  onFile: (file: File, signal: AbortSignal, onStep: (step: UploadStep) => void) => Promise<void>;
}

/** What to know before uploading, the button, and what went wrong if it did. */
export function UploadPanel({ language, onFile }: PanelProps) {
  const { uploads } = useContext(MemberContext);
  const picker = useRef<HTMLInputElement>(null);
  const reading = useRef<AbortController | null>(null);
  const [busy, setBusy] = useState(false);
  const [step, setStep] = useState<UploadStep>(); // nothing until the server has the file
  const [over, setOver] = useState(false); // a file is being dragged over the box
  const [problem, setProblem] = useState("");

  // Leaving the panel stops the upload.
  useEffect(() => () => reading.current?.abort(), []);

  /** Check a file, and hand it over if it looks right. */
  async function take(file?: File) {
    if (!file || busy) return;
    const wrong = whyNot(file);
    setProblem(wrong ?? "");
    if (wrong) return;
    const stopper = new AbortController();
    reading.current = stopper;
    setStep(undefined);
    setBusy(true);
    try {
      await onFile(file, stopper.signal, setStep);
    } catch (error) {
      if (!stopper.signal.aborted) setProblem((error as Error).message);
    } finally {
      if (reading.current === stopper) setBusy(false);
    }
  }
  /** A file was dropped on the box. */
  function drop(event: DragEvent) {
    event.preventDefault();
    setOver(false);
    void take(event.dataTransfer.files[0]);
  }

  const { words, part } = progress(step);
  return (
    <section className="upload" aria-labelledby="upload-title">
      <h2 id="upload-title" className="lead">
        Ask about your own PDF
      </h2>
      {!uploads ? (
        <p className="notice">Uploading isn't available on the demo account here. Sign in with your own to use it.</p>
      ) : (
        <>
          <p>A lease, a report, a manual: I'll answer from it, and show you the page behind my answer.</p>
          <div
            className={`drop ${over ? "over" : ""}`}
            onDragOver={(e) => (e.preventDefault(), setOver(true))}
            onDragLeave={() => setOver(false)}
            onDrop={drop}
          >
            {busy ? (
              <>
                <p className="busy" role="status">
                  <i className="reading" aria-hidden="true">
                    <b />
                    <b />
                    <b />
                  </i>
                  <span>Reading your PDF</span>
                  <button onClick={() => reading.current?.abort()}>Cancel</button>
                </p>
                {/* Outside the status above, so a screen reader isn't interrupted by every page. */}
                <progress aria-label="Reading your PDF" aria-valuetext={words} value={part} />
                <p>{words}</p>
              </>
            ) : (
              <>
                <button className="primary" onClick={() => picker.current?.click()}>
                  <Icon name="upload" />
                  Choose a PDF
                </button>
                <p>
                  or drop it here. Up to {MAX_PAGES} pages and {MAX_MB} MB. Up to {MAX_SCANS} pages can be scans, which take a little longer.
                </p>
              </>
            )}
          </div>
          {problem && (
            <p className="notice" role="alert" lang={language} dir="auto">
              {sayError(language, problem)}
            </p>
          )}
          <ul className="fine">
            <li>
              <strong>Don't upload private health, bank or ID records.</strong> This is a demo. The words of your PDF, and
              pictures of any scanned or jumbled pages, go to OpenAI.
            </li>
            <li>
              Nora's server keeps only the words, in memory. They are deleted when you delete the chat or sign out, or after an
              hour without a question.
            </li>
            <li>This chat never mixes with the handbook. Talking, letters and due dates work only there.</li>
          </ul>
          <input
            ref={picker}
            type="file"
            accept="application/pdf,.pdf"
            hidden
            data-testid="pdf-input"
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = ""; // so choosing the same file again still counts
              void take(file);
            }}
          />
        </>
      )}
    </section>
  );
}
