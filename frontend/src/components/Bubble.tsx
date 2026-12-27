/** One message in the conversation, with its markers, due dates and follow-up questions. */

import type { DeadlineCard, JobReply, WebResult } from "../lib/api";
import { cardOf, headsUpText, onlySpoken, placeOf, type Message } from "../lib/conversation";
import { mentionsHelp, NOT_CHECKED, say, stepLine } from "../lib/text";
import { AnswerTools } from "./AnswerTools";
import { Appointment } from "./Appointment";
import { Confirm } from "./Confirm";
import { Deadlines } from "./Deadlines";
import { HeadsUpNote } from "./HeadsUpNote";
import { Help } from "./Help";
import { Icon, NoraMark } from "./Icon";
import type { PageTarget } from "./PdfPage";
import { pageLabel, Prose } from "./Prose";
import { Steps } from "./Steps";
import { WebAnswer, WebCheck } from "./WebCheck";

/** Where a handbook with no answer leaves the member. */
const NO_ANSWER = "If the handbook doesn't say, I won't guess.";
/** The same for an uploaded PDF. */
const NOT_IN_PDF = "If the PDF doesn't say, I won't guess.";
const CALL = "Member Services can tell you: 1-866-329-4701 (TTY: 711).";

interface Props {
  message: Message;
  /** Only the newest answer offers follow-up questions. */
  latest: boolean;
  /** Nora is working on something, so a waiting job can't be answered. */
  busy: boolean;
  /** This message's quotes are the ones marked on the handbook now. */
  marked?: boolean;
  /** Which of them stands out. */
  active?: number;
  /** The chat is about an uploaded PDF, not the handbook. */
  pdf?: boolean;
  onShowPage: (target: PageTarget) => void;
  onAsk: (question: string) => void;
  /** The member corrected the date or the kind of letter. */
  onCorrect: (id: number, card: DeadlineCard) => void;
  /** The member replied to a job that was waiting for them. */
  onReply: (message: Message, reply: JobReply, words?: string) => void;
  onWebResult: (result: WebResult, language: string) => void;
}

/** Shows a message in the style that fits who said it and how it turned out. */
export function Bubble({ message, latest, busy, marked, active, pdf, onShowPage: show, onAsk, onCorrect, onReply, onWebResult }: Props) {
  const { role, answer, letter, job, spoken } = message;
  const language = message.language ?? "en";
  const citations = answer?.citations ?? [];
  const card = cardOf(message);
  const said = onlySpoken(message);
  const aloud = [message.before, spoken].filter(Boolean).join(" ");
  // A spoken warning has no checked answer behind it, so go by the words.
  const urgent =
    answer?.status === "emergency" ||
    (role === "nora" && message.channel === "voice" && mentionsHelp([!answer && message.text, ...said].join(" ")));
  const classes = ["bubble", role, message.problem && "problem", urgent && "emergency", marked && "marked"].filter(Boolean).join(" ");
  /** Quotes that were found in the handbook's own words. A chart's words are our transcript of it. */
  const proven = answer?.verified && !urgent ? citations.filter((c) => !c.from_chart).length : 0;
  const appointment = answer?.appointment;
  const headsUp = answer?.heads_up;
  const unchecked = answer?.support === "unchecked" && !urgent && say(language, NOT_CHECKED);
  const more = [
    ...(unchecked ? [unchecked] : []),
    ...(appointment?.steps.map((step) => stepLine(step, language)) ?? []),
    ...(headsUp ? [headsUpText(headsUp, language)] : []),
  ];
  /** Open a page, and remember that its marks are this message's. */
  const onShowPage = (target: PageTarget) => show({ ...target, from: message.id });
  /** Open a cited page with every quote from this answer marked, and this one standing out. */
  const open = (chosen: number) => onShowPage({ pdfPage: citations[chosen]!.pdf_page, cited: citations, active: chosen });
  return (
    <article className={classes} data-id={message.id}>
      <span className="who">
        {role === "nora" && <NoraMark />}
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
        <Prose text={message.text} citations={citations} active={marked ? active : undefined} onOpen={open} fromLetter={!!letter || answer?.status === "from_letter"} fromPdf={pdf} />
      </div>
      {unchecked && (
        <p className="unchecked" lang={language} dir="auto">
          {unchecked}
        </p>
      )}
      {(urgent || message.help) && <Help language={language} />}
      {answer?.status === "not_in_handbook" && answer.verified && (
        <div className="no-answer" lang={language} dir="auto">
          <Prose text={pdf ? say(language, NOT_IN_PDF) : [say(language, NO_ANSWER), !message.text.includes("329-4701") && say(language, CALL)].filter(Boolean).join(" ")} />
        </div>
      )}
      {proven > 0 && (
        <button
          className="proof"
          lang={language}
          onClick={() => open(citations.findIndex((c) => !c.from_chart))}
        >
          <Icon name="shield" />
          {proven === 1
            ? say(language, pdf ? "1 quote checked against your PDF" : "1 quote checked against the handbook")
            : say(language, pdf ? "{n} quotes checked against your PDF" : "{n} quotes checked against the handbook", { n: proven })}
        </button>
      )}
      {answer?.pages_read && answer.pages_in_all && !urgent && (
        <p className="looked" lang={language} dir="auto">
          {say(language, "This PDF is long, so I read the pages that fit your question best: {n} of {total}.", {
            n: answer.pages_read,
            total: answer.pages_in_all,
          })}
        </p>
      )}
      {/* On a wide screen the page beside the answer shows the quotes, so CSS hides most of this. */}
      {citations.length > 0 && (
        <ol className="citations" aria-label={pdf ? "Where this is in the PDF" : "Where this is in the handbook"}>
          {citations.map((c, i) => (
            <li key={i} className={c.from_chart ? "chart" : undefined}>
              <button className="cite" onClick={() => open(i)}>
                <span className="cite-number">{i + 1}</span> {pageLabel(c)}
              </button>
              <div>
                {c.from_chart && <strong>Read from a picture</strong>}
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
          draft={
            job?.appeal && job.proposal
              ? { letter: job.appeal, service: job.proposal.service, reason: job.proposal.reason, keep: job.proposal.keep_services }
              : undefined
          }
          onCorrect={(next) => onCorrect(message.id, next)}
          onShowPage={onShowPage}
        />
      )}
      {job?.state === "waiting" && (
        <Confirm
          job={job}
          settled={!!message.settled}
          busy={busy}
          language={language}
          onReply={(reply, words) => onReply(message, reply, words)}
        />
      )}
      {appointment && <Appointment card={appointment} language={language} onShowPage={onShowPage} />}
      {headsUp && <HeadsUpNote headsUp={headsUp} language={language} onShowPage={onShowPage} />}
      {answer?.web && (
        <WebCheck offer={answer.web} language={language} onResult={(result) => onWebResult(result, language)} />
      )}
      {message.web && <WebAnswer result={message.web} language={language} />}
      {job && job.steps.length > 0 && (
        <details className="did">
          <summary>{say(language, "What I did")}</summary>
          <Steps steps={job.steps} language={language} />
        </details>
      )}
      {(answer || (letter && !message.problem)) && (
        <AnswerTools text={message.text} citations={citations} card={card} more={more} language={language} source={pdf ? "PDF" : "Handbook"}>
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
      {latest && message.tries && (
        <div className="follow-ups">
          {message.tries.map((q) => (
            <button key={q} onClick={() => onAsk(q)}>
              {q}
            </button>
          ))}
        </div>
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
