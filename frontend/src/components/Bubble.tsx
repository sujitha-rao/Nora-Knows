/** One message in the conversation, with its markers, due dates and follow-up questions. */

import type { Citation, DeadlineCard } from "../lib/api";
import { cardOf, onlySpoken, placeOf, type Message } from "../lib/conversation";
import { isMemberServices, mentionsHelp, say, splitLine } from "../lib/text";
import { AnswerTools } from "./AnswerTools";
import { Deadlines } from "./Deadlines";
import { Help } from "./Help";
import type { PageTarget } from "./PdfPage";

/** The start of a sentence or button about a citation, such as "Page 34". */
const pageLabel = ({ page }: Citation) => (page ? `Page ${page}` : "Cover");

interface LineProps {
  text: string;
  citations: Citation[];
  onOpen: (index: number) => void;
  /** The words came from a letter, which could be a scam, so its phone numbers can't be tapped. */
  fromLetter: boolean;
}

/** A line of text, with its markers as buttons and its phone numbers as links. */
function Line({ text, citations, onOpen, fromLetter }: LineProps) {
  return splitLine(text).map((part, i) => {
    if (part.kind === "phone") {
      if (fromLetter && !isMemberServices(part.text)) return part.text;
      return (
        <a key={i} href={`tel:+1${part.text.replace(/\D/g, "").slice(-10)}`}>
          {part.text}
        </a>
      );
    }
    const n = part.kind === "marker" ? Number(part.text.slice(1, -1)) : 0;
    const cited = citations[n - 1];
    if (!cited) return part.text;
    // A screen reader hears the quote here, because it is not repeated below on a wide screen.
    const about = `${pageLabel(cited)}${cited.from_chart ? ", read from the chart" : ""}: "${cited.quote}"`;
    return (
      <button key={i} className="marker" aria-label={`Source ${n}. ${about}`} title={about} onClick={() => onOpen(n - 1)}>
        {n}
      </button>
    );
  });
}

/** Plain paragraphs and "- " lists only, so nothing a model writes can become HTML. */
function Prose({ text, ...line }: LineProps) {
  const blocks: { list: boolean; lines: string[] }[] = [];
  for (const row of text.split("\n").map((l) => l.trim()).filter(Boolean)) {
    const list = /^[-•] /.test(row);
    const last = blocks.at(-1);
    if (list && last?.list) last.lines.push(row.slice(2));
    else blocks.push({ list, lines: [list ? row.slice(2) : row] });
  }
  return blocks.map((b, i) =>
    b.list ? (
      <ul key={i}>
        {b.lines.map((l, j) => (
          <li key={j}>
            <Line text={l} {...line} />
          </li>
        ))}
      </ul>
    ) : (
      <p key={i}>
        <Line text={b.lines[0]!} {...line} />
      </p>
    ),
  );
}

interface Props {
  message: Message;
  /** Only the newest answer offers follow-up questions. */
  latest: boolean;
  onShowPage: (target: PageTarget) => void;
  onAsk: (question: string) => void;
  /** The member corrected the date or the kind of letter. */
  onCorrect: (id: number, card: DeadlineCard) => void;
}

/** Shows a message in the style that fits who said it and how it turned out. */
export function Bubble({ message, latest, onShowPage, onAsk, onCorrect }: Props) {
  const { role, answer, letter, spoken } = message;
  const language = message.language ?? "en";
  const citations = answer?.citations ?? [];
  const card = cardOf(message);
  const said = onlySpoken(message);
  const aloud = [message.before, spoken].filter(Boolean).join(" ");
  // A spoken warning has no checked answer behind it, so go by the words.
  const urgent =
    answer?.status === "emergency" ||
    (role === "nora" && message.channel === "voice" && mentionsHelp([!answer && message.text, ...said].join(" ")));
  const classes = ["bubble", role, message.problem && "problem", urgent && "emergency"].filter(Boolean).join(" ");
  /** Open a cited page with every quote from this answer marked, and this one standing out. */
  const open = (active: number) => onShowPage({ pdfPage: citations[active]!.pdf_page, cited: citations, active });
  return (
    <article className={classes} data-id={message.id}>
      <span className="who">
        {role === "user" ? "You" : "Nora"}
        {message.channel === "voice" && !answer && !letter && ", spoken"}
      </span>
      {message.passage && (
        <blockquote>
          <p>{message.passage.text}</p>
          <cite>From {placeOf(message.passage)}</cite>
        </blockquote>
      )}
      {/* The language helps screen readers, and "auto" lets Arabic and Urdu run right to left. */}
      <div className="prose" lang={message.language} dir="auto">
        <Prose text={message.text} citations={citations} onOpen={open} fromLetter={!!letter || answer?.status === "from_letter"} />
      </div>
      {(urgent || message.help) && <Help language={language} />}
      {/* On a wide screen the page beside the answer shows the quotes, so CSS hides most of this. */}
      {citations.length > 0 && (
        <ol className="citations" aria-label="Where this is in the handbook">
          {citations.map((c, i) => (
            <li key={i} className={c.from_chart ? "chart" : undefined}>
              <button className="cite" onClick={() => open(i)}>
                <span className="cite-number">{i + 1}</span> {pageLabel(c)}
              </button>
              <div>
                {c.from_chart && <strong>Read from the chart</strong>}
                <q>{c.quote}</q>
              </div>
            </li>
          ))}
        </ol>
      )}
      {said.map((words, i) => (
        <p key={i} className="said" dir="auto">
          {words}
        </p>
      ))}
      {card && message.correctedAt && answer && (
        <p className="corrected">{say(language, "You changed the letter. The dates below are the right ones.")}</p>
      )}
      {card && (
        <Deadlines
          card={card}
          language={language}
          decision={letter?.letter.decision ?? ""}
          onCorrect={(next) => onCorrect(message.id, next)}
          onShowPage={onShowPage}
        />
      )}
      {(answer || (letter && !message.problem)) && (
        <AnswerTools text={message.text} citations={citations} card={card} language={language}>
          {latest && (answer?.status === "answered" || answer?.status === "from_letter") && !!answer.answer && (
            <>
              <button onClick={() => onAsk("Say that more simply.")}>Simpler</button>
              <button onClick={() => onAsk("Give me more detail about that.")}>More detail</button>
            </>
          )}
        </AnswerTools>
      )}
      {aloud && (
        <details className="aloud">
          <summary>What Nora said aloud</summary>
          <p dir="auto">{aloud}</p>
        </details>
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
