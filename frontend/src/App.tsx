import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { Bubble } from "./components/Bubble";
import type { PageTarget } from "./components/HandbookPage";
import { api, type Answer, type DeadlineCard, type LetterResult } from "./lib/api";
import { openCamera, shrink, takePhoto } from "./lib/camera";
import { add, addSpeech, deadlineSummary, describeLetter, toHistory, type Channel, type Message, type NewMessage } from "./lib/conversation";
import { explain, LiveSession, type LiveState } from "./lib/live";
import { runTool } from "./lib/tools";

// PDF.js is large, so it loads after the conversation is on screen.
const HandbookPage = lazy(() => import("./components/HandbookPage").then((m) => ({ default: m.HandbookPage })));

const STARTERS = [
  "How do I get a ride to my doctor?",
  "What dental care is covered for adults?",
  "My service was denied. What can I do?",
];

const spokenAnswer = (text: string, answer: Answer, channel: Channel): NewMessage => ({
  role: "nora",
  text,
  channel,
  answer,
});

export default function App() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState("");
  const [page, setPage] = useState<PageTarget>({ pdfPage: 1 });
  const [pageOpen, setPageOpen] = useState(false); // small screens show one side at a time
  const [ready, setReady] = useState(true);
  const [live, setLive] = useState<LiveState>("off");
  const [muted, setMuted] = useState(false);
  const [camera, setCamera] = useState<MediaStream | null>(null);

  const latest = useRef(messages);
  latest.current = messages;
  const session = useRef<LiveSession | null>(null);
  const speaker = useRef<HTMLAudioElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const cameraRef = useRef<MediaStream | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const end = useRef<HTMLDivElement>(null);

  const push = useCallback((message: NewMessage) => setMessages((all) => add(all, message)), []);
  const complain = useCallback(
    (text: string) => push({ role: "nora", text, channel: "typed", problem: true }),
    [push],
  );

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
  useEffect(
    () => () => {
      session.current?.stop();
      cameraRef.current?.getTracks().forEach((t) => t.stop());
    },
    [],
  );

  const showPage = (target: PageTarget) => {
    setPage(target);
    setPageOpen(true);
  };
  const follow = (source?: { page: number; quote: string }) => {
    if (source) setPage({ pdfPage: source.page + 2, quote: source.quote });
  };

  const showAnswer = (answer: Answer, channel: Channel) => {
    push(spokenAnswer(answer.answer, answer, channel));
    follow(answer.citations[0] ?? answer.deadlines?.deadlines[0]);
  };
  const showLetter = (letter: LetterResult) => {
    push({ role: "nora", text: describeLetter(letter), channel: "photo", letter });
    follow(letter.deadlines?.deadlines[0]);
  };
  const showDeadlines = (card: DeadlineCard) => {
    const answer: Answer = {
      status: "answered", answer: "", citations: [], verified: true, deadlines: card, follow_ups: [],
    };
    push(spokenAnswer(`Here are your due dates for the letter dated ${card.letter_date_text}.`, answer, "voice"));
    follow(card.deadlines[0]);
  };

  async function ask(question: string) {
    const text = question.trim();
    if (!text || busy) return;
    const history = toHistory(latest.current);
    setDraft("");
    push({ role: "user", text, channel: "typed" });
    setBusy("Checking the handbook");
    try {
      const answer = await api.ask(text, history);
      showAnswer(answer, "typed");
      const dates = answer.deadlines ? ` ${deadlineSummary(answer.deadlines)}` : "";
      session.current?.tell(
        `The member typed: "${text.slice(0, 300)}". The screen shows this checked answer: ${answer.answer}${dates} Say it aloud in one short sentence.`,
      );
    } catch (error) {
      complain((error as Error).message);
    } finally {
      setBusy("");
    }
  }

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
  function stopCamera() {
    cameraRef.current?.getTracks().forEach((t) => t.stop());
    cameraRef.current = null;
    setCamera(null);
    void session.current?.showCamera(null);
  }

  function talk() {
    const current = new LiveSession(api.live, {
      onState: (state, reason) => {
        if (session.current !== current) return;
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
          photo: async () => (cameraRef.current && video.current ? takePhoto(video.current) : null),
          showAnswer: (a) => showAnswer(a, "voice"),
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
            <Bubble key={m.id} message={m} latest={i === messages.length - 1} onShowPage={showPage} onAsk={ask} />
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
          <input
            id="question"
            value={draft}
            maxLength={1000}
            autoComplete="off"
            placeholder="Ask about your plan"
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
              e.target.value = "";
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
          <HandbookPage target={page} onTurn={(pdfPage) => setPage({ pdfPage })} />
        </Suspense>
      </aside>
    </div>
  );
}
