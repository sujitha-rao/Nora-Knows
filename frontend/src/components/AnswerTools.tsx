/** The small buttons under an answer: listen, copy, and any others passed in. */

import { useEffect, useRef, useState, type ReactNode } from "react";
import type { Citation, DeadlineCard } from "../lib/api";
import { placeOf } from "../lib/conversation";
import { hush, readAloud } from "../lib/speech";
import { deadlineLines, withoutMarkers } from "../lib/text";
import { CopyButton } from "./CopyButton";

interface Props {
  text: string;
  citations: Citation[];
  /** The due dates shown with the answer. They are read and copied too. */
  card: DeadlineCard | null;
  language: string;
  children?: ReactNode;
}

/** The answer with its due dates and its numbered quotes, ready to paste elsewhere. */
export const answerAsText = ({ text, citations, card, language }: Omit<Props, "children">) =>
  [
    text,
    card && deadlineLines(card, language).join("\n"),
    ...citations.map((c, i) => `[${i + 1}] Handbook ${placeOf(c)}${c.from_chart ? ", read from the chart" : ""}: "${c.quote}"`),
  ]
    .filter(Boolean)
    .join("\n\n");

/** What Read aloud says: the due dates too, but no marker numbers. */
export const answerAsSpeech = ({ text, card, language }: Pick<Props, "text" | "card" | "language">) =>
  [withoutMarkers(text), ...(card ? deadlineLines(card, language) : [])].join("\n");

export function AnswerTools({ text, citations, card, language, children }: Props) {
  const [reading, setReading] = useState(false);
  const [problem, setProblem] = useState("");
  const shown = useRef(true);

  // Stop talking if this answer leaves the page. Set again on mount, as React may mount twice.
  useEffect(() => {
    shown.current = true;
    return () => {
      shown.current = false;
      hush();
    };
  }, []);

  /** Start reading, or stop if already reading. */
  async function listen() {
    if (reading) return hush();
    setProblem("");
    setReading(true);
    try {
      await readAloud(answerAsSpeech({ text, card, language }), language);
    } catch (error) {
      if (shown.current) setProblem((error as Error).message);
    } finally {
      if (shown.current) setReading(false);
    }
  }

  return (
    <div className="answer-tools">
      <button onClick={listen}>{reading ? "Stop reading" : "Read aloud"}</button>
      <CopyButton label="Copy" text={() => answerAsText({ text, citations, card, language })} />
      {children}
      {problem && <span role="alert">{problem}</span>}
    </div>
  );
}
