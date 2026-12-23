/** The whole page: the conversation on the left, the handbook on the right. */

import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { Bubble } from "./components/Bubble";
import { NewConversation } from "./components/NewConversation";
import type { PageTarget } from "./components/PdfPage";
import { api, renewConversation, type Answer, type DeadlineCard, type LetterResult, type Passage } from "./lib/api";
import { openCamera, shrink, takePhoto } from "./lib/camera";
import {
  add,
  addSpeech,
  addSpokenAnswer,
  correct,
  deadlineSummary,
  describeLetter,
  endSpeech,
  memberLetter,
  placeOf,
  toHistory,
  type Channel,
  type Message,
  type NewMessage,
} from "./lib/conversation";
import { LANGUAGES } from "./lib/languages";
import { explain, LiveSession, type LiveState } from "./lib/live";
import { hush } from "./lib/speech";
import { codeOf, longDate, nameOf, say, withoutMarkers } from "./lib/text";
import { runTool } from "./lib/tools";

// PDF.js is large, so it loads after the conversation is on screen.
const Handbook = lazy(() => import("./components/Handbook").then((m) => ({ default: m.Handbook })));

/** Questions offered before the conversation begins. */
const STARTERS = [
  "How do I get a ride to my doctor?",
  "What dental care is covered for adults?",
  "My service was denied. What can I do?",
  "What are the most important things to know?",
];

/** Where the handbook opens. */
const FIRST_PAGE: PageTarget = { pdfPage: 1 };
/** The longest a spoken answer waits for Nora's voice before it is shown anyway. */
const VOICE_WAIT_MS = 3000;

interface Props {
  /** The made-up member's name. */
  member: string;
  onSignOut: () => void;
}

/** Holds the shared conversation and connects typing, voice, camera and handbook to it. */
export default function App({ member, onSignOut }: Props) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(""); // what Nora is doing, or empty when she is free
  const [page, setPage] = useState<PageTarget>(FIRST_PAGE);
  const [passage, setPassage] = useState<Passage | null>(null);
  const [language, setLanguage] = useState(""); // empty means the language the member writes in
  const [pageOpen, setPageOpen] = useState(false); // small screens show one side at a time
  const [ready, setReady] = useState(true);
  const [live, setLive] = useState<LiveState>("off");
  const [muted, setMuted] = useState(false);
  const [camera, setCamera] = useState<MediaStream | null>(null);

  // Voice events arrive long after a render, so they read the newest values from these refs.
  const passageRef = useRef(passage);
  passageRef.current = passage;
  const languageRef = useRef(language);
  languageRef.current = language;
  const question = useRef<HTMLInputElement>(null);
  const latest = useRef(messages);
  latest.current = messages;
  const session = useRef<LiveSession | null>(null);
  const speaker = useRef<HTMLAudioElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const cameraRef = useRef<MediaStream | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const stopper = useRef<AbortController | null>(null); // cancels what Nora is doing
  const chat = useRef(0); // goes up with each new conversation, so late results of an old one are dropped
  const held = useRef<{ show: () => void; timer: ReturnType<typeof setTimeout> } | null>(null);

  /** The language for Nora's own fixed words: the chosen one, or the one she last answered in. */
  const code = () =>
    codeOf(languageRef.current) ?? latest.current.findLast((m) => m.role === "nora" && m.language)?.language ?? "en";
  /** Add a message. During a call, Nora's spoken words then join her answer instead of repeating it. */
  const push = useCallback(
    (message: NewMessage) =>
      setMessages((all) =>
        session.current && message.role === "nora" && !message.problem ? addSpokenAnswer(all, message) : add(all, message),
      ),
    [],
  );
  /** Show an error as a message from Nora. `help` adds 911 and 988, when a question went unanswered. */
  const complain = useCallback(
    (text: string, help = false) =>
      push({ role: "nora", text: say(code(), text), language: code(), channel: "typed", problem: true, help }),
    [push],
  );
  /** Show the answer that was waiting for Nora to start speaking. */
  const release = useCallback(() => {
    const waiting = held.current;
    held.current = null;
    if (!waiting) return;
    clearTimeout(waiting.timer);
    waiting.show();
  }, []);
  /** Keep a spoken answer back until Nora speaks, so the words and the voice arrive together. */
  const whenSpoken = (show: () => void) => {
    release();
    held.current = { show, timer: setTimeout(release, VOICE_WAIT_MS) };
  };

  // Check the key and the server version before the member asks anything.
  useEffect(() => {
    api.health().then((h) => setReady(h.ready), (e) => complain(e.message));
  }, [complain]);
  // Show the start of a new answer. Follow everything else to its end, such as speech as it grows.
  const newest = messages.at(-1);
  const fixed = newest?.role === "nora" && (!!newest.answer || !!newest.letter);
  const growing = fixed ? null : messages; // words spoken with an answer must not move the page
  useEffect(() => {
    const box = list.current;
    if (!box || !newest) return; // the welcome text starts at its top
    const bubble = box.querySelector<HTMLElement>(`[data-id="${newest.id}"]`);
    // Measured, because the bubble's own offset counts from the page and not from this list.
    const above = bubble ? bubble.getBoundingClientRect().top - box.getBoundingClientRect().top : 0;
    box.scrollTo({ top: fixed ? box.scrollTop + above - 12 : box.scrollHeight, behavior: "smooth" });
    // Not `newest` itself, which changes with every spoken word.
  }, [newest?.id, growing, busy]);
  useEffect(() => {
    if (video.current) video.current.srcObject = camera;
  }, [camera]);
  // Release the camera and microphone when the page closes. React doesn't run its own clean-up
  // when a tab closes, so listen for that too. It also lets the call report its length.
  useEffect(() => {
    const leave = () => {
      stopper.current?.abort();
      session.current?.stop();
      cameraRef.current?.getTracks().forEach((t) => t.stop());
    };
    window.addEventListener("pagehide", leave);
    return () => {
      window.removeEventListener("pagehide", leave);
      leave();
    };
  }, []);

  /** Open the handbook at a page the member chose. */
  const showPage = (target: PageTarget) => {
    setPage(target);
    setPageOpen(true);
  };
  /** Keep what the member highlighted, and let a live Nora know what "this" is. */
  const highlight = useCallback((next: Passage | null) => {
    setPassage(next);
    session.current?.tell(
      next
        ? `The member just highlighted this on handbook ${placeOf(next)}: "${next.text.slice(0, 900)}". If they say "this", they mean these words. Wait for them to ask.`
        : "The member cleared their highlight.",
    );
  }, []);
  /** Use a language for every answer from now on, spoken ones included. */
  const chooseLanguage = (name: string) => {
    setLanguage(name);
    session.current?.tell(name ? `The member chose ${name}. Speak ${name} from now on.` : "Speak the member's language.");
  };
  /** Move to the question box, keeping the highlight. */
  const askOwn = () => {
    setPageOpen(false);
    // On small screens the box appears only after this update.
    setTimeout(() => question.current?.focus(), 0);
  };
  /** Turn the handbook to the page behind an answer, without covering the conversation on a phone. */
  const follow = (source?: PageTarget) => {
    if (source) setPage(source);
  };
  /** The page and sentence behind the first due date on a card. */
  const ruleOf = (card?: DeadlineCard | null): PageTarget | undefined => {
    const first = card?.deadlines[0];
    return first && { pdfPage: first.page + 2, quote: first.quote };
  };

  /** Show a checked answer. `stay` leaves the handbook where it is. */
  const showAnswer = (answer: Answer, channel: Channel, stay = false) => {
    // Our own fixed messages come from the server in English. Anything else is left as it is.
    push({ role: "nora", text: say(answer.language, answer.answer), channel, answer, language: answer.language });
    const [first] = answer.citations;
    const source = first ? { pdfPage: first.pdf_page, cited: answer.citations, active: 0 } : ruleOf(answer.deadlines);
    // Someone asking about the page they are reading should not lose their place.
    if (!stay) follow(source);
  };
  /** Show what a letter says and its due dates. */
  const showLetter = (letter: LetterResult) => {
    push({ role: "nora", text: describeLetter(letter, code()), channel: "photo", letter, language: code() });
    follow(ruleOf(letter.deadlines));
  };
  /** Show due dates worked out during a spoken conversation. */
  const showDeadlines = (card: DeadlineCard, someoneElse: boolean) => {
    const answer: Answer = {
      status: "answered", answer: "", language: "en", citations: [], verified: true, deadlines: card, follow_ups: [],
      about_someone_else: someoneElse,
    };
    const language = code();
    const text = card.letter_date
      ? say(language, "Here are your due dates, counted from {date}.", { date: longDate(card.letter_date, language) })
      : say(language, "What day did you get the Dismissal Notice? Please give the month and the day.");
    push({ role: "nora", text, channel: "voice", answer, language });
    follow(ruleOf(card));
  };
  /** Use a corrected date everywhere from now on, in a call too. */
  const correctCard = (id: number, card: DeadlineCard) => {
    setMessages((all) => correct(all, id, card));
    session.current?.tell(`The member corrected the letter on screen. ${deadlineSummary(card)} Wait for them to ask.`);
  };
  /** Forget everything said and shown, and hang up. The chosen language stays. */
  const startOver = () => {
    chat.current++;
    stopper.current?.abort();
    if (held.current) clearTimeout(held.current.timer);
    held.current = null; // an answer still waiting to be shown belongs to the old conversation
    session.current?.stop();
    if (cameraRef.current) stopCamera();
    hush();
    renewConversation();
    setMessages([]);
    setBusy("");
    setDraft("");
    setPassage(null);
    setPage({ ...FIRST_PAGE });
    question.current?.focus();
  };
  /** Start something that can be cancelled. */
  const begin = (doing: string) => {
    setBusy(doing);
    return (stopper.current = new AbortController()).signal;
  };

  /** Send a typed question, along with any highlighted words. */
  async function ask(words: string, about: Passage | null = passageRef.current, stay = !!about) {
    const text = words.trim();
    if (!text || busy) return;
    const history = toHistory(latest.current);
    setDraft("");
    setPassage(null);
    setPageOpen(false);
    push({ role: "user", text, channel: "typed", passage: about ?? undefined });
    const signal = begin("Checking the handbook");
    try {
      const letter = memberLetter(latest.current);
      const answer = await api.ask(text, history, { passage: about, language: language || null, letter, signal });
      if (signal.aborted) return;
      showAnswer(answer, "typed", stay);
      const dates = answer.deadlines ? ` ${deadlineSummary(answer.deadlines)}` : "";
      // If a spoken conversation is open too, let that Nora know what was typed.
      session.current?.tell(
        `The member typed: "${text.slice(0, 300)}". The screen shows this checked answer: ${withoutMarkers(answer.answer)}${dates} Say it aloud in one short sentence.`,
      );
    } catch (error) {
      if (!signal.aborted) complain((error as Error).message, true);
    } finally {
      if (stopper.current?.signal === signal) setBusy(""); // not if something newer has started
    }
  }

  /** Read a letter from the camera or from an uploaded file. */
  async function readPhoto(getPhoto: () => Promise<Blob>) {
    if (busy) return;
    const signal = begin("Reading your letter");
    try {
      const photo = await getPhoto();
      if (signal.aborted) return; // cancelled while the photo was being prepared
      push({ role: "user", text: "I showed you a letter.", channel: "photo" });
      const letter = await api.letter(photo, nameOf(code()) ?? null, signal);
      if (signal.aborted) return;
      showLetter(letter);
      const dates = letter.deadlines ? ` ${deadlineSummary(letter.deadlines)}` : "";
      session.current?.tell(`The member shared a letter. It was read: ${describeLetter(letter)}${dates} Tell them briefly.`);
    } catch (error) {
      if (signal.aborted) return;
      complain(error instanceof DOMException ? "That file isn't a photo Nora can open." : (error as Error).message);
    } finally {
      if (stopper.current?.signal === signal) setBusy(""); // not if something newer has started
    }
  }

  /** Turn the camera on, and share it with the spoken conversation if one is open. */
  async function startCamera() {
    try {
      const stream = await openCamera();
      cameraRef.current = stream;
      setCamera(stream);
      stream.getVideoTracks()[0]!.onended = stopCamera;
      await session.current?.showCamera(stream.getVideoTracks()[0]!);
    } catch (error) {
      complain(explain(error));
      complain("You can upload a photo instead.");
    }
  }
  /** Turn the camera off everywhere. */
  function stopCamera() {
    cameraRef.current?.getTracks().forEach((t) => t.stop());
    cameraRef.current = null;
    setCamera(null);
    void session.current?.showCamera(null);
  }

  /** Start a spoken conversation. */
  function talk() {
    hush(); // so Nora doesn't hear her own reading
    const mine = chat.current;
    /** Show a result only in the conversation it was asked for in. */
    const show = (result: () => void) => {
      if (chat.current === mine) whenSpoken(result);
    };
    const current = new LiveSession((sdp, history) => api.live(sdp, history, languageRef.current || null, memberLetter(latest.current)), {
      onState: (state, reason) => {
        if (session.current !== current) return; // a late event from an earlier conversation
        setLive(state);
        if (state === "on" && cameraRef.current) {
          void current.showCamera(cameraRef.current.getVideoTracks()[0]!);
        }
        if (state === "off") {
          release();
          session.current = null;
          setMessages(endSpeech);
          setMuted(false);
          if (reason) complain(reason, true);
        }
      },
      onSpeech: (role, delta, start, end) => {
        if (chat.current !== mine) return;
        release();
        setMessages((all) => addSpeech(all, role, delta, start, end));
      },
      onAudio: (stream) => {
        if (speaker.current) speaker.current.srcObject = stream;
      },
      onReport: (report) => void api.liveEnded(report),
      onAbandoned: (id) => void api.liveEnd(id),
      onTool: (name, args) =>
        runTool(name, args, {
          api,
          history: () => toHistory(latest.current),
          passage: () => passageRef.current,
          language: () => languageRef.current || null,
          letter: () => memberLetter(latest.current),
          letterLanguage: () => nameOf(code()) ?? null,
          photo: async () => (cameraRef.current && video.current ? takePhoto(video.current) : null),
          showAnswer: (a) => show(() => showAnswer(a, "voice", !!passageRef.current)),
          showLetter: (l) => show(() => showLetter(l)),
          showDeadlines: (c, other) => show(() => showDeadlines(c, other)),
        }),
    });
    session.current = current;
    void current.start(toHistory(latest.current));
  }

  return (
    <div className={`app ${pageOpen ? "page-open" : ""}`}>
      <main className="conversation">
        <header className="top">
          <h1>
            Nora <span>Knows</span>
          </h1>
          <div className="top-tools">
            <label htmlFor="language">Answer in</label>
            <select id="language" value={language} onChange={(e) => chooseLanguage(e.target.value)}>
              <option value="">My language</option>
              {LANGUAGES.map((l) => (
                <option key={l.code} value={l.name} lang={l.code}>
                  {l.own}
                </option>
              ))}
            </select>
            {messages.length > 0 && (
              <button className="print" aria-label="Print or save" onClick={() => window.print()}>
                Print
              </button>
            )}
            {messages.length > 0 && <NewConversation onStart={startOver} />}
          </div>
          <button className="open-page" onClick={() => setPageOpen(true)}>
            Handbook
          </button>
          <button className="sign-out" title={`Signed in as ${member}, a made-up member`} onClick={onSignOut}>
            Sign out
          </button>
        </header>

        <div className="messages" role="log" aria-live="polite" ref={list}>
          {!ready && (
            <p className="notice" role="alert">
              Nora needs an OpenAI key. Add it to the .env file, then restart the server.
            </p>
          )}
          {messages.length === 0 && (
            <div className="welcome">
              <p className="lead">
                Got a letter from your health plan? <mark>Show it to me.</mark>
              </p>
              <p>
                I'll work out your due dates and open the handbook to the page that proves it. You can also type
                or talk.
              </p>
              <div className="follow-ups">
                {STARTERS.map((q) => (
                  <button key={q} onClick={() => ask(q)}>
                    {q}
                  </button>
                ))}
              </div>
            </div>
          )}
          {messages.map((m, i) => (
            <Bubble key={m.id} message={m} latest={i === messages.length - 1} onShowPage={showPage} onAsk={(q) => ask(q)} onCorrect={correctCard} />
          ))}
          {busy && (
            <p className="busy">
              <span>{busy}</span>
              <button onClick={() => stopper.current?.abort()}>Cancel</button>
            </p>
          )}
        </div>

        {camera && (
          <div className="camera">
            <video ref={video} autoPlay playsInline muted aria-label="Your camera" />
            <div>
              <p>Hold the letter flat so the date is easy to read.</p>
              <button className="primary" disabled={!!busy} onClick={() => readPhoto(() => takePhoto(video.current!))}>
                Read this letter
              </button>
              <button onClick={stopCamera}>Turn off camera</button>
            </div>
          </div>
        )}

        {live !== "off" && (
          <div className={`live ${live}`} role="status">
            <span>{live === "connecting" ? "Connecting" : muted ? "Microphone muted" : "Listening"}</span>
            <button
              onClick={() => {
                session.current?.setMuted(!muted);
                setMuted(!muted);
              }}
            >
              {muted ? "Unmute" : "Mute"}
            </button>
            <button onClick={() => session.current?.stop()}>End</button>
          </div>
        )}

        <form
          className="composer"
          onSubmit={(e) => {
            e.preventDefault();
            void ask(draft);
          }}
        >
          <label className="sr-only" htmlFor="question">
            Your question
          </label>
          {passage && (
            <div className="about">
              <p>
                <strong>Asking about {placeOf(passage)}:</strong> <mark>{passage.text}</mark>
              </p>
              <button type="button" onClick={() => highlight(null)}>
                Clear
              </button>
            </div>
          )}
          <input
            id="question"
            ref={question}
            value={draft}
            maxLength={1000}
            autoComplete="off"
            placeholder={passage ? "What do you want to know about this?" : "Ask about your plan"}
            onChange={(e) => setDraft(e.target.value)}
          />
          <button className="primary" disabled={!draft.trim() || !!busy}>
            Send
          </button>
          <div className="ways">
            <button type="button" onClick={talk} disabled={live !== "off"}>
              Talk
            </button>
            <button type="button" onClick={startCamera} disabled={!!camera}>
              Show a letter
            </button>
            <button type="button" onClick={() => picker.current?.click()} disabled={!!busy}>
              Upload a photo
            </button>
          </div>
          <input
            ref={picker}
            type="file"
            accept="image/jpeg,image/png,image/webp"
            hidden
            data-testid="photo-input"
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = ""; // so choosing the same file again still counts
              if (file) void readPhoto(() => shrink(file));
            }}
          />
        </form>
        <audio ref={speaker} autoPlay />
      </main>

      <aside>
        <button className="close-page" onClick={() => setPageOpen(false)}>
          Back to conversation
        </button>
        <Suspense fallback={null}>
          <Handbook
            target={page}
            passage={passage}
            busy={!!busy}
            onHighlight={highlight}
            onExplain={(about) => ask("What does this mean for me?", about)}
            onAskOwn={askOwn}
            onSummarize={(section) => ask("Summarize this section.", section)}
            translateTo={language === "English" ? "" : language}
            onTranslate={(about) => ask(`Translate this into ${language}.`, about)}
          />
        </Suspense>
      </aside>
    </div>
  );
}
