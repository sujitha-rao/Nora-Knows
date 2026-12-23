/** The whole page: the conversation on the left, the handbook on the right. */

import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { Bubble } from "./components/Bubble";
import type { PageTarget } from "./components/PdfPage";
import { api, type Answer, type DeadlineCard, type LetterResult, type Passage } from "./lib/api";
import { openCamera, shrink, takePhoto } from "./lib/camera";
import { add, addSpeech, deadlineSummary, describeLetter, placeOf, toHistory, type Channel, type Message, type NewMessage } from "./lib/conversation";
import { LANGUAGES } from "./lib/languages";
import { explain, LiveSession, type LiveState } from "./lib/live";
import { hush } from "./lib/speech";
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

/** Build Nora's message for a checked answer. */
const spokenAnswer = (text: string, answer: Answer, channel: Channel): NewMessage => ({
  role: "nora",
  text,
  channel,
  answer,
});

/** Holds the shared conversation and connects typing, voice, camera and handbook to it. */
export default function App() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(""); // what Nora is doing, or empty when she is free
  const [page, setPage] = useState<PageTarget>({ pdfPage: 1 });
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
  const end = useRef<HTMLDivElement>(null);

  /** Add a message to the conversation. */
  const push = useCallback((message: NewMessage) => setMessages((all) => add(all, message)), []);
  /** Show an error as a message from Nora. */
  const complain = useCallback(
    (text: string) => push({ role: "nora", text, channel: "typed", problem: true }),
    [push],
  );

  // Check the key and the server version before the member asks anything.
  useEffect(() => {
    api.health().then((h) => setReady(h.ready), (e) => complain(e.message));
  }, [complain]);
  useEffect(() => {
    // Braces matter: newer browsers return a promise here, and React expects nothing.
    end.current?.scrollIntoView({ block: "end", behavior: "smooth" });
  }, [messages, busy]);
  useEffect(() => {
    if (video.current) video.current.srcObject = camera;
  }, [camera]);
  // Release the camera and microphone when the page closes.
  useEffect(
    () => () => {
      session.current?.stop();
      cameraRef.current?.getTracks().forEach((t) => t.stop());
    },
    [],
  );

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
  const follow = (source?: { page: number; quote: string }) => {
    if (source) setPage({ pdfPage: source.page + 2, quote: source.quote });
  };

  /** Show a checked answer. `stay` leaves the handbook where it is. */
  const showAnswer = (answer: Answer, channel: Channel, stay = false) => {
    push(spokenAnswer(answer.answer, answer, channel));
    // Someone asking about the page they are reading should not lose their place.
    if (!stay) follow(answer.citations[0] ?? answer.deadlines?.deadlines[0]);
  };
  /** Show what a letter says and its due dates. */
  const showLetter = (letter: LetterResult) => {
    push({ role: "nora", text: describeLetter(letter), channel: "photo", letter });
    follow(letter.deadlines?.deadlines[0]);
  };
  /** Show due dates worked out during a spoken conversation. */
  const showDeadlines = (card: DeadlineCard) => {
    const answer: Answer = {
      status: "answered", answer: "", language: "en", citations: [], verified: true, deadlines: card, follow_ups: [],
    };
    push(spokenAnswer(`Here are your due dates for the letter dated ${card.letter_date_text}.`, answer, "voice"));
    follow(card.deadlines[0]);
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
    setBusy("Checking the handbook");
    try {
      const answer = await api.ask(text, history, about, language || null);
      showAnswer(answer, "typed", stay);
      const dates = answer.deadlines ? ` ${deadlineSummary(answer.deadlines)}` : "";
      // If a spoken conversation is open too, let that Nora know what was typed.
      session.current?.tell(
        `The member typed: "${text.slice(0, 300)}". The screen shows this checked answer: ${answer.answer}${dates} Say it aloud in one short sentence.`,
      );
    } catch (error) {
      complain((error as Error).message);
    } finally {
      setBusy("");
    }
  }

  /** Read a letter from the camera or from an uploaded file. */
  async function readPhoto(getPhoto: () => Promise<Blob>) {
    if (busy) return;
    setBusy("Reading your letter");
    try {
      const photo = await getPhoto();
      push({ role: "user", text: "I showed you a letter.", channel: "photo" });
      const letter = await api.letter(photo);
      showLetter(letter);
      const dates = letter.deadlines ? ` ${deadlineSummary(letter.deadlines)}` : "";
      session.current?.tell(`The member shared a letter. It was read: ${describeLetter(letter)}${dates} Tell them briefly.`);
    } catch (error) {
      complain(error instanceof DOMException ? "That file isn't a photo Nora can open." : (error as Error).message);
    } finally {
      setBusy("");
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
      complain(`${explain(error)} You can upload a photo instead.`);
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
    const current = new LiveSession((sdp, history) => api.live(sdp, history, languageRef.current || null), {
      onState: (state, reason) => {
        if (session.current !== current) return; // a late event from an earlier conversation
        setLive(state);
        if (state === "on" && cameraRef.current) {
          void current.showCamera(cameraRef.current.getVideoTracks()[0]!);
        }
        if (state === "off") {
          session.current = null;
          setMuted(false);
          if (reason) complain(reason);
        }
      },
      onSpeech: (role, delta) => setMessages((all) => addSpeech(all, role, delta)),
      onAudio: (stream) => {
        if (speaker.current) speaker.current.srcObject = stream;
      },
      onTool: (name, args) =>
        runTool(name, args, {
          api,
          history: () => toHistory(latest.current),
          passage: () => passageRef.current,
          language: () => languageRef.current || null,
          photo: async () => (cameraRef.current && video.current ? takePhoto(video.current) : null),
          showAnswer: (a) => showAnswer(a, "voice", !!passageRef.current),
          showLetter,
          showDeadlines,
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
              <button className="print" onClick={() => window.print()}>
                Print or save
              </button>
            )}
          </div>
          <button className="open-page" onClick={() => setPageOpen(true)}>
            Handbook
          </button>
        </header>

        <div className="messages" role="log" aria-live="polite">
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
            <Bubble key={m.id} message={m} latest={i === messages.length - 1} onShowPage={showPage} onAsk={(q) => ask(q)} />
          ))}
          {busy && <p className="busy">{busy}</p>}
          <div ref={end} />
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
        <p className="fine-print">
          Independent demo, not run by Aetna. Questions, photos and audio go to OpenAI to be answered. Nora keeps
          no copy. Please don't share real health records.
        </p>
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
