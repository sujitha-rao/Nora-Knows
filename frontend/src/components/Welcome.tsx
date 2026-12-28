/** What is on screen before a chat begins: a greeting above the question box, and four things to try below it. */

import { useContext, useState } from "react";
import { MemberContext } from "../lib/member";
import { asStep, deleteDates, savedDates } from "../lib/saved";
import { longDate, remaining, say } from "../lib/text";
import { Icon, type IconName } from "./Icon";
import { Reminder } from "./Reminder";

/** Questions offered below the cards. */
const STARTERS = [
  "What dental care is covered for adults?",
  "How do I choose a doctor?",
  "What are the most important things to know?",
];

interface Card {
  icon: IconName;
  title: string;
  text: string;
  /** The question the card asks. Without one, it asks for a photo or PDF of a letter. */
  question?: string;
}

/** What Nora does that other chatbots don't. Every line here is something a test checks. */
const CARDS: Card[] = [
  {
    icon: "book",
    title: "See the proof on the page",
    text: "How do I get a ride to my doctor?",
    question: "How do I get a ride to my doctor?",
  },
  {
    icon: "calendar",
    title: "Plan an appointment",
    text: "What to do, and by when",
    question: "Help me get ready for my doctor's appointment.",
  },
  {
    icon: "letter",
    title: "Fight a denial letter",
    text: "Due dates and a draft appeal",
  },
  {
    icon: "search",
    title: "Ask what it leaves out",
    text: "Does my plan cover acupuncture?",
    question: "Does my plan cover acupuncture?",
  },
];

/** The dates saved in this browser, as they stand today. No model is asked. */
function SavedDates({ language }: { language: string }) {
  const member = useContext(MemberContext);
  const [dates, setDates] = useState(() => (member.shared ? [] : savedDates(member.id).map((d) => asStep(d))));
  /** Nora's own words in the member's language. */
  const t = (english: string, values = {}) => say(language, english, values);
  if (!dates.length) return null;
  return (
    <section className="welcome-back" lang={language} aria-labelledby="back-title">
      <h3 id="back-title">{t("Welcome back, {name}. Here are your saved dates.", { name: member.name })}</h3>
      <ul>
        {dates.map((d) => (
          <li key={d.key} className={d.status}>
            <strong>{t(d.title)}</strong> <span>{longDate(d.due, language)}</span>
            <span className="remaining">{remaining(d.days_left, language)}</span>
            <Reminder due={d.due} daysLeft={d.days_left} about={t(d.title)} language={language} />
          </li>
        ))}
      </ul>
      {dates.some((d) => d.status === "passed") && (
        <p>{t("If you missed a date, call Member Services at 1-866-329-4701 (TTY: 711) and ask what you can still do.")}</p>
      )}
      <button onClick={() => (deleteDates(member.id), setDates([]))}>{t("Delete saved dates")}</button>
    </section>
  );
}

/** Any saved dates, and then what Nora is for. */
export function Welcome({ language }: { language: string }) {
  const { name } = useContext(MemberContext);
  return (
    <div className="welcome">
      <SavedDates language={language} />
      <h2 className="lead">Hi {name.split(" ")[0]}, what would you like to know?</h2>
      <p>
        Ask me anything about the <strong>Aetna Better Health of Illinois Member Handbook</strong>. Type, talk or show me
        a letter, and I'll show you the page behind my answer.
      </p>
    </div>
  );
}

interface TriesProps {
  onAsk: (question: string) => void;
  /** Choose a photo or PDF of a letter. */
  onLetter: () => void;
}

/** Four cards and a few questions. They go away once the chat begins. */
export function Tries({ onAsk, onLetter }: TriesProps) {
  const { name } = useContext(MemberContext);
  return (
    <section className="tries" aria-label="Things to try">
      <ul className="cards">
        {CARDS.map(({ icon, title, text, question }) => (
          <li key={title}>
            <button onClick={() => (question ? onAsk(question) : onLetter())}>
              <Icon name={icon} />
              <strong>{title}</strong>
              <span>{text}</span>
            </button>
          </li>
        ))}
      </ul>
      <div className="follow-ups">
        {STARTERS.map((q) => (
          <button key={q} onClick={() => onAsk(q)}>
            {q}
          </button>
        ))}
      </div>
      <p className="fine">Signed in as {name}. This is an independent demo, not Aetna's website.</p>
    </section>
  );
}
