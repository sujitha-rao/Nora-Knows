/** The limited web search: the member sees and can change the words first, and what comes back is
 * kept apart from the handbook. */

import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { api, type WebOffer, type WebResult } from "../lib/api";
import { longDate, reveal, say } from "../lib/text";

/** The only sites a link may open. The server checks the page as well. */
const SITES = ["www.aetnabetterhealth.com", "aetnabetterhealth.com", "hfs.illinois.gov", "www.hfs.illinois.gov", "abe.illinois.gov"];

/** A link this page is willing to open, or null. */
export function safeLink(url: string): string | null {
  try {
    const link = new URL(url);
    return link.protocol === "https:" && SITES.includes(link.hostname) ? link.href : null;
  } catch {
    return null;
  }
}

interface OfferProps {
  offer: WebOffer;
  language: string;
  onResult: (result: WebResult) => void;
}

/** The button, and then the words it would send. Nothing leaves before "Search these words". */
export function WebCheck({ offer, language, onResult }: OfferProps) {
  const [state, setState] = useState<"closed" | "open" | "busy" | "done">("closed");
  const [words, setWords] = useState(offer.query);
  const [problem, setProblem] = useState("");
  const help = useId();
  const stopper = useRef<AbortController>(null);
  /** Nora's own words in the member's language. */
  const t = (english: string, values = {}) => say(language, english, values);
  // Nothing should go on searching once the chat is deleted.
  useEffect(() => () => stopper.current?.abort(), []);

  /** Search once with the words as they stand. */
  async function search(event: FormEvent) {
    event.preventDefault();
    setState("busy");
    setProblem("");
    stopper.current = new AbortController();
    const { signal } = stopper.current;
    try {
      const result = await api.searchWeb(offer.id, words.trim(), signal);
      setState("done");
      onResult(result);
    } catch (error) {
      if (signal.aborted) return;
      setProblem((error as Error).message);
      setState("open");
    }
  }

  if (state === "done") return null;
  if (state === "closed") {
    return (
      <button className="web-offer" onClick={() => setState("open")}>
        {t("Check official websites")}
      </button>
    );
  }
  // A refusal names the word it is about, which stays as the member typed it.
  const [refusal, word] = problem.match(/^(Please leave out (?:names|health details): )(.+)$/)?.slice(1) ?? [];
  return (
    <form className="web-check" lang={language} ref={reveal} onSubmit={search}>
      <label>
        {t("Words to search for")}
        <input autoFocus value={words} maxLength={200} aria-describedby={help} onChange={(e) => setWords(e.target.value)} />
      </label>
      <p id={help}>
        {t("Only these words are sent to OpenAI's web search, which looks at the plan's Illinois pages, HFS and ABE. Leave out names and anything about your health.")}
      </p>
      {problem && (
        <p className="notice" role="alert">
          {refusal ? t(`${refusal}{word}`, { word }) : t(problem)}
        </p>
      )}
      <div className="choices">
        <button className="primary" disabled={state === "busy" || !words.trim()}>
          {t(state === "busy" ? "Searching" : "Search these words")}
        </button>
        <button type="button" disabled={state === "busy"} onClick={() => setState("closed")}>
          {t("Don't search")}
        </button>
      </div>
    </form>
  );
}

/** What the websites said, with its sources. It never carries the handbook's marks. */
export function WebAnswer({ result, language }: { result: WebResult; language: string }) {
  /** Nora's own words in the member's language. */
  const t = (english: string, values = {}) => say(language, english, values);
  const links = result.sources.map((s) => ({ ...s, href: safeLink(s.url) }));
  return (
    <section className="web-answer">
      <h3 lang={language}>{t("Not from your handbook")}</h3>
      {result.found ? (
        <>
          <div className="prose" dir="auto">
            {result.text.split("\n").map((line, i) => (
              <p key={i}>{line}</p>
            ))}
          </div>
          <ol lang={language}>
            {links.map(({ href, title }, i) => (
              <li key={i}>
                {href ? (
                  <a href={href} target="_blank" rel="noopener noreferrer">
                    {title} ({new URL(href).hostname})
                  </a>
                ) : (
                  title
                )}
              </li>
            ))}
          </ol>
          <p lang={language}>{t("Websites can be out of date or about other plans. Call Member Services at 1-866-329-4701 (TTY: 711) to be sure.")}</p>
        </>
      ) : (
        <p lang={language}>
          {t("The official websites didn't answer that either, and I won't guess. Call Member Services at 1-866-329-4701 (TTY: 711).")}
        </p>
      )}
      <p className="checked" lang={language}>
        {t("Checked on {date}. Searched for: {words}", { date: longDate(result.checked_on, language), words: result.query })}
      </p>
    </section>
  );
}
