/** The small buttons under an answer: listen, copy, and any others passed in. */

import { useEffect, useRef, useState, type ReactNode } from "react";
import type { Citation, DeadlineCard } from "../lib/api";
import { placeOf } from "../lib/conversation";
import { hush, readAloud } from "../lib/speech";
import { deadlineLines, withoutMarkers } from "../lib/text";
import { Icon } from "./Icon";
import { CopyButton } from "./CopyButton";

interface Props {
  text: string;
  citations: Citation[];
  /** The due dates shown with the answer. They are read and copied too. */
  card: DeadlineCard | null;
  /** Other lines shown with the answer, such as a heads-up. They are read and copied too. */
  more?: string[];
  language: string;
  /** What the quotes are from. */
  source?: "Handbook" | "PDF";
  children?: ReactNode;
}

/** The answer with its due dates and its numbered quotes, ready to paste elsewhere. */
export const answerAsText = ({ text, citations, card, more = [], language, source = "Handbook" }: Omit<Props, "children">) =>
  [
    text,
    card && deadlineLines(card, language).join("\n"),
    more.join("\n"),
    ...citations.map((c, i) => `[${i + 1}] ${source} ${placeOf(c)}${c.from_chart ? ", read from a picture" : ""}: "${c.quote}"`),
  ]
    .filter(Boolean)
    .join("\n\n");

/** What Read aloud says: the due dates too, but no marker numbers. */
export const answerAsSpeech = ({ text, card, more = [], language }: Pick<Props, "text" | "card" | "more" | "language">) =>
  [withoutMarkers(text), ...(card ? deadlineLines(card, language) : []), ...more].join("\n");

/** The buttons under an answer: read aloud, copy, and any others passed in. */
export function AnswerTools({ text, citations, card, more, language, source, children }: Props) {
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
      await readAloud(answerAsSpeech({ text, card, more, language }), language);
    } catch (error) {
      if (shown.current) setProblem((error as Error).message);
    } finally {
      if (shown.current) setReading(false);
    }
  }

  return (
    <div className="answer-tools">
      <button onClick={listen}>
        <Icon name="sound" />
        {reading ? "Stop reading" : "Read aloud"}
      </button>
      <CopyButton label="Copy" text={() => answerAsText({ text, citations, card, more, language, source })} />
      {children}
      {problem && <span role="alert">{problem}</span>}
    </div>
  );
}
