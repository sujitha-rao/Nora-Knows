/** One message in the conversation, with its quotes, due dates and follow-up questions. */

import { placeOf, type Message } from "../lib/conversation";
import { AnswerTools } from "./AnswerTools";
import { Deadlines } from "./Deadlines";
import type { PageTarget } from "./PdfPage";

/** Plain paragraphs and "- " lists only, so nothing a model writes can become HTML. */
function Prose({ text }: { text: string }) {
  const blocks: { list: boolean; lines: string[] }[] = [];
  for (const line of text.split("\n").map((l) => l.trim()).filter(Boolean)) {
    const list = /^[-•] /.test(line);
    const last = blocks.at(-1);
    if (list && last?.list) last.lines.push(line.slice(2));
    else blocks.push({ list, lines: [list ? line.slice(2) : line] });
  }
  return blocks.map((b, i) =>
    b.list ? (
      <ul key={i}>
        {b.lines.map((l, j) => (
          <li key={j}>{l}</li>
        ))}
      </ul>
    ) : (
      <p key={i}>{b.lines[0]}</p>
    ),
  );
}

interface Props {
  message: Message;
  /** Only the newest answer offers follow-up questions. */
  latest: boolean;
  onShowPage: (target: PageTarget) => void;
  onAsk: (question: string) => void;
}

/** Shows a message in the style that fits who said it and how it turned out. */
export function Bubble({ message, latest, onShowPage, onAsk }: Props) {
  const { role, answer, letter } = message;
  const card = answer?.deadlines ?? letter?.deadlines;
  const classes = ["bubble", role, message.problem && "problem", answer?.status].filter(Boolean).join(" ");
  return (
    <article className={classes}>
      <span className="who">
        {role === "user" ? "You" : "Nora"}
        {message.channel === "voice" && !answer && !letter && ", spoken"}
      </span>
      {message.passage && (
        <blockquote>
          <p>{message.passage.text}</p>
          <cite>Highlighted on {placeOf(message.passage)}</cite>
        </blockquote>
      )}
      {/* The language helps screen readers, and "auto" lets Arabic and Urdu run right to left. */}
      <div className="prose" lang={answer?.language} dir="auto">
        <Prose text={message.text} />
      </div>
      {answer && answer.citations.length > 0 && (
        <ul className="citations" aria-label="Where this is in the handbook">
          {answer.citations.map((c, i) => (
            <li key={i}>
              <button className="cite" onClick={() => onShowPage({ pdfPage: c.pdf_page, quote: c.quote })}>
                Page {c.page}
              </button>
              <q>{c.quote}</q>
            </li>
          ))}
        </ul>
      )}
      {card && (
        <Deadlines
          key={`${card.letter_type}${card.letter_date}`}
          card={card}
          decision={letter?.letter.decision ?? ""}
          waiver={letter?.letter.waiver_services}
          onShowPage={onShowPage}
        />
      )}
      {answer?.answer && <AnswerTools answer={answer} latest={latest} onAsk={onAsk} />}
      {latest && answer && answer.follow_ups.length > 0 && (
        <div className="follow-ups">
          {answer.follow_ups.map((q) => (
            <button key={q} onClick={() => onAsk(q)}>
              {q}
            </button>
          ))}
        </div>
      )}
    </article>
  );
}
