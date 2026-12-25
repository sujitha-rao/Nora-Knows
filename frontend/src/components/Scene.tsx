/** The moving picture beside the sign-in form: a question, the page that answers it, and the proof marked. */

import { NoraMark } from "./Icon";

/** One question, played out from asking to proof. */
interface Story {
  asked: string;
  /** The heading and number of the page. */
  title: string;
  page: number;
  /** Words on that page, each marked as proof. */
  quotes: string[];
  /** The answer, in pieces. Each piece rests on the quote in the same place. */
  answer: string[];
}

/** Word for word from page 34 of the handbook. */
const HANDBOOK: Story = {
  asked: "How do I get a ride to my doctor?",
  title: "Transportation services",
  page: 34,
  quotes: [
    "Aetna Better Health of Illinois offers free transportation to appointments",
    "If you need transportation, please call us at 1-866-329-4701 (TTY: 711) at least two (2) business days in advance",
  ],
  answer: ["Rides are free.", "Call at least two business days ahead."],
};
/** A made-up lease, for someone who wants to ask about their own PDF. */
const OWN_PDF: Story = {
  asked: "How much notice do I give before I move?",
  title: "Moving out",
  page: 3,
  quotes: ["The tenant must give 60 days' notice before moving out", "The notice must be in writing"],
  answer: ["Give 60 days' notice.", "Put it in writing."],
};

/**
 * Plays once, in about four seconds, and again when the choice beside it changes. It never loops, so
 * nothing moves while someone types a password. Only decoration, so screen readers skip it. With
 * motion turned off it is a still picture.
 */
export function Scene({ uploading }: { uploading: boolean }) {
  const { asked, title, page, quotes, answer } = uploading ? OWN_PDF : HANDBOOK;
  return (
    // A new key starts the picture from the beginning.
    <div key={title} className="scene" aria-hidden="true">
      <p className="scene-asked">{asked}</p>
      <div className="scene-page">
        <strong>{title}</strong>
        <i style={{ width: "88%" }} />
        {quotes.map((quote, i) => (
          <p key={quote}>
            <b>{i + 1}</b>
            <mark>{quote}</mark>
          </p>
        ))}
        <i style={{ width: "94%" }} />
        <i style={{ width: "62%" }} />
        <small>{page}</small>
      </div>
      <p className="scene-answer">
        <NoraMark />
        <span>
          {answer.map((words, i) => (
            <span key={words}>
              {words} <b>{i + 1}</b>{" "}
            </span>
          ))}
        </span>
      </p>
    </div>
  );
}
