import type { Message } from "../lib/conversation";
import { Deadlines } from "./Deadlines";
import type { PageTarget } from "./HandbookPage";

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
  latest: boolean;
  onShowPage: (target: PageTarget) => void;
  onAsk: (question: string) => void;
}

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
      <Prose text={message.text} />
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
          waiver={letter?.letter.waiver_services}
          onShowPage={onShowPage}
        />
      )}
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
