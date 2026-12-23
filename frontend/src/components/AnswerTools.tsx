/** The small buttons under an answer: listen, copy, and ask for it simpler or longer. */

import { useEffect, useRef, useState } from "react";
import type { Answer } from "../lib/api";
import { hush, readAloud } from "../lib/speech";
import { CopyButton } from "./CopyButton";

/** The answer with its quotes and page numbers, ready to paste elsewhere. */
export const answerAsText = (answer: Answer) =>
  [answer.answer, ...answer.citations.map((c) => `Handbook page ${c.page}: "${c.quote}"`)].join("\n\n");

interface Props {
  answer: Answer;
  /** Only the newest answer can be reworded, since "that" means the last thing said. */
  latest: boolean;
  onAsk: (question: string) => void;
}

export function AnswerTools({ answer, latest, onAsk }: Props) {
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
      await readAloud(answer.answer, answer.language);
    } catch (error) {
      if (shown.current) setProblem((error as Error).message);
    } finally {
      if (shown.current) setReading(false);
    }
  }

  return (
    <div className="answer-tools">
      <button onClick={listen}>{reading ? "Stop reading" : "Read aloud"}</button>
      <CopyButton label="Copy" text={() => answerAsText(answer)} />
      {latest && answer.status === "answered" && (
        <>
          <button onClick={() => onAsk("Say that more simply.")}>Simpler</button>
          <button onClick={() => onAsk("Give me more detail about that.")}>More detail</button>
        </>
      )}
      {problem && <span role="alert">{problem}</span>}
    </div>
  );
}
