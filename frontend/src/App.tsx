/** The whole page: the list of chats, the one on screen, and the handbook. */

import { lazy, Suspense, useCallback, useContext, useEffect, useRef, useState } from "react";
import { Bubble } from "./components/Bubble";
import { Composer } from "./components/Composer";
import { Icon } from "./components/Icon";
import type { PageTarget } from "./components/PdfPage";
import { Sidebar } from "./components/Sidebar";
import { Thinking } from "./components/Thinking";
import { ModePicker, UploadPanel } from "./components/Upload";
import { Tries, Welcome } from "./components/Welcome";
import { PdfEdge } from "./components/WidthHandle";
import {
  api,
  ApiError,
  renewConversation,
  type Answer,
  type DeadlineCard,
  type JobKind,
  type JobReply,
  type JobResult,
  type JobStep,
  type LetterResult,
  type Passage,
  type Turn,
  type WebResult,
  type UploadStep,
} from "./lib/api";
import { openCamera, shrink, takePhoto } from "./lib/camera";
import {
  add,
  addSpeech,
  addSpokenAnswer,
  correct,
  deadlineSummary,
  describeLetter,
  endSpeech,
  headsUpsShown,
  markedBy,
  memberLetter,
  placeOf,
  toHistory,
  type Channel,
  type Message,
  type NewMessage,
} from "./lib/conversation";
import { LANGUAGES } from "./lib/languages";
import { explain, LiveSession, type LiveState } from "./lib/live";
import { NARROW, PHONE, useMedia } from "./lib/media";
import { MemberContext } from "./lib/member";
import { isPdf, MAX_LETTER_MB, PDF_TRIES, readNote, whyNot, type OpenPdf } from "./lib/pdf";
import { hush } from "./lib/speech";
import { answerText, codeOf, longDate, nameOf, say, sayError, withoutMarkers } from "./lib/text";
import { jobForVoice, runTool } from "./lib/tools";
import { useChats } from "./lib/useChats";
import { yesOrNo } from "./lib/yesno";

// PDF.js is large, so it loads after the conversation is on screen.
const Handbook = lazy(() => import("./components/Handbook").then((m) => ({ default: m.Handbook })));

/** Where the handbook opens. */
const FIRST_PAGE: PageTarget = { pdfPage: 1 };
/** The longest a spoken answer waits for Nora's voice before it is shown anyway. */
const VOICE_WAIT_MS = 3000;

/** The page and sentence behind the first due date on a card. */
const ruleOf = (card?: DeadlineCard | null): PageTarget | undefined => {
  const first = card?.deadlines[0];
  return first && { pdfPage: first.page + 2, quote: first.quote };
};
/** The page behind an answer, with its quotes marked. */
const sourceOf = (answer: Answer): PageTarget | undefined => {
  const [first] = answer.citations;
  return first ? { pdfPage: first.pdf_page, cited: answer.citations, active: 0 } : ruleOf(answer.deadlines);
};
/** Where the handbook was when a chat was left: the page behind its newest answer. */
const pageOf = (messages: Message[]): PageTarget => {
  for (const m of messages.toReversed()) {
    const source = m.answer ? sourceOf(m.answer) : ruleOf(m.letter?.deadlines);
    if (source) return source;
  }
  return { ...FIRST_PAGE };
};

/** The same page with nothing marked on it. */
const unmarked = (page: PageTarget): PageTarget =>
  page.cited || page.quote || page.word ? { pdfPage: page.pdfPage, stay: true } : page;

interface Props {
  onSignOut: () => void;
  /** Open with the page for a PDF, as chosen on the sign-in page. */
  startUploading: boolean;
}

/** Connects typing, voice, camera and handbook to the chat on screen. */
export default function App({ onSignOut, startUploading }: Props) {
  const member = useContext(MemberContext);
  const { chats, active, activeNow, find, change, edit, show, start, remove, keeping, keep, full } = useChats(member);
  const { messages, doing: busy } = active;
  const empty = messages.length === 0;
  const [uploading, setUploading] = useState(startUploading); // the empty chat asks for a PDF instead of a question
  const choosing = empty && uploading;
  const [page, setPage] = useState<PageTarget>(FIRST_PAGE);
  const marked = markedBy(messages, page); // the message whose quotes are marked in the handbook
  const [passage, setPassage] = useState<Passage | null>(null);
  const [language, setLanguage] = useState(""); // empty means the language the member writes in
  const [pageOpen, setPageOpen] = useState(false); // small screens show one side at a time
  const [large, setLarge] = useState(false); // the handbook was maximized
  const [ready, setReady] = useState(true);
  const [live, setLive] = useState<LiveState>("off");
  const [muted, setMuted] = useState(false);
  const [camera, setCamera] = useState<MediaStream | null>(null);
  const phone = useMedia(PHONE);
  const filling = large && !phone; // it covers everything else. On a phone it always does when open.
  const narrow = useMedia(NARROW); // the list of chats then lies over the page
  const [listOpen, setListOpen] = useState(false); // it starts as a strip of buttons, at any width

  // Voice events arrive long after a render, so they read the newest values from these refs.
  const passageRef = useRef(passage);
  passageRef.current = passage;
  const languageRef = useRef(language);
  languageRef.current = language;
  const chatsNow = useRef(chats);
  chatsNow.current = chats;
  const question = useRef<HTMLTextAreaElement>(null);
  const session = useRef<LiveSession | null>(null);
  const callChat = useRef(""); // the chat that the call belongs to
  const speaker = useRef<HTMLAudioElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const cameraRef = useRef<MediaStream | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const stoppers = useRef(new Map<string, AbortController>()); // cancels what Nora is doing in each chat
  const held = useRef<{ show: () => void; timer: ReturnType<typeof setTimeout> } | null>(null);

  // Everything below takes the chat it is for, because the member may open another one meanwhile.
  /** What has been said in a chat. */
  const said = useCallback((id: string) => find(id)?.messages ?? [], [find]);
  /** The language for Nora's own fixed words: the chosen one, or the one she last answered in. */
  const code = (id: string) =>
    codeOf(languageRef.current) ?? said(id).findLast((m) => m.role === "nora" && m.language)?.language ?? "en";
  /** Add a message. During a call, Nora's spoken words then join her answer instead of repeating it. */
  const push = useCallback(
    (id: string, message: NewMessage) => {
      const spoken = session.current && callChat.current === id && message.role === "nora" && !message.problem;
      edit(id, (all) => (spoken ? addSpokenAnswer(all, message) : add(all, message)));
    },
    [edit],
  );
  /** Show an error as a message from Nora. `help` adds 911 and 988, when a question went unanswered. */
  const complain = useCallback(
    (id: string, text: string, help = false) =>
      push(id, { role: "nora", text: sayError(code(id), text), language: code(id), channel: "typed", problem: true, help }),
    [push],
  );
  /** Let the Nora on a call know what happened on screen, if it happened in the chat she is in. */
  const tell = (id: string, words: string) => {
    if (callChat.current === id) session.current?.tell(words);
  };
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

  // Ready for typing as soon as the page opens.
  useEffect(() => focusBox(), []);
  // A window made smaller has no room for the list beside the page, so don't cover the page with it.
  useEffect(() => {
    if (narrow) setListOpen(false);
  }, [narrow]);
  // Check the key and the server version before the member asks anything.
  useEffect(() => {
    api.health().then((h) => setReady(h.ready), (e) => complain(activeNow.current, e.message));
  }, [complain, activeNow]);
  // Show the start of a new answer. Follow everything else to its end, such as speech as it grows.
  const newest = messages.at(-1);
  const opened = useRef(new Set<string>()); // the chats seen since signing in
  opened.current.add(active.id);
  const shown = useRef(active.id); // the chat that was on screen last time
  const fixed = newest?.role === "nora" && (!!newest.answer || !!newest.letter);
  const growing = fixed ? null : messages; // words spoken with an answer must not move the page
  useEffect(() => {
    const box = list.current;
    const switched = shown.current !== active.id;
    shown.current = active.id;
    if (!box || !newest) return; // the welcome text starts at its top
    const bubble = box.querySelector<HTMLElement>(`[data-id="${newest.id}"]`);
    // Measured, because the bubble's own offset counts from the page and not from this list.
    const above = bubble ? bubble.getBoundingClientRect().top - box.getBoundingClientRect().top : 0;
    box.scrollTo({ top: fixed ? box.scrollTop + above - 12 : box.scrollHeight, behavior: switched ? "instant" : "smooth" });
    // Not `newest` itself, which changes with every spoken word.
  }, [active.id, newest?.id, growing, busy]);
  // Escape brings the conversation back.
  useEffect(() => {
    if (!filling) return;
    /** An enlarged picture handles its own Escape key, and holding the key closes only that. */
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !e.repeat && !document.querySelector("dialog[open]")) closePage();
    };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, [filling]);
  useEffect(() => {
    if (video.current) video.current.srcObject = camera;
  }, [camera]);
  // Steps are grouped by chat when tracing is on.
  useEffect(() => renewConversation(active.id), [active.id]);
  // Release the camera and microphone when the page closes. React doesn't run its own clean-up
  // when a tab closes, so listen for that too. It also lets the call report its length.
  useEffect(() => {
    /** Stop everything that is running, listening or watching. */
    const leave = () => {
      stoppers.current.forEach((s) => s.abort());
      chatsNow.current.forEach((c) => c.pdf && void api.forgetPdf(c.pdf.id));
      session.current?.stop();
      cameraRef.current?.getTracks().forEach((t) => t.stop());
    };
    window.addEventListener("pagehide", leave);
    return () => {
      window.removeEventListener("pagehide", leave);
      leave();
    };
  }, []);

  /** Go back to the conversation, from the handbook on a small screen or a maximized one. */
  const closePage = () => {
    setPageOpen(false);
    setLarge(false);
  };
  /** Maximize the handbook, or bring the conversation back beside it. */
  const resizePage = () => {
    if (large) return closePage();
    setLarge(true);
    setPageOpen(true); // so it stays on screen if the window shrinks, or is zoomed, to a phone's width
  };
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
    closePage();
    // On small screens the box appears only after this update.
    setTimeout(() => question.current?.focus(), 0);
  };
  /**
   * Mark what is behind an answer in the handbook, and turn to it, without covering the conversation
   * on a phone. The marks of the answer before it go, even when this one has none of its own.
   */
  const follow = (id: string, source?: PageTarget, stay = false) => {
    if (id === activeNow.current) setPage((now) => (source ? { ...source, stay } : unmarked(now)));
  };

  /** Show a checked answer, and what a job made with it. `stay` leaves the handbook where it is. */
  const showAnswer = (id: string, answer: Answer, channel: Channel, stay = false, job?: JobResult) => {
    // Our own fixed messages come from the server in English. Anything else is left as it is.
    push(id, { role: "nora", text: answerText(answer), channel, answer, job, language: answer.language });
    // Someone asking about the page they are reading should not lose their place.
    follow(id, sourceOf(answer), stay);
  };
  /** Show how a job ended, or what it needs the member to agree to. Only the newest one can be answered. */
  const showJob = (id: string, job: JobResult, channel: Channel, language: string) => {
    if (job.state === "done") return showAnswer(id, job.answer!, channel, false, job);
    edit(id, (all) => all.map((m) => (m.job?.state === "waiting" ? { ...m, settled: true } : m)));
    const text = say(language, "Before I draft anything, please check this against your letter.");
    push(id, { role: "nora", text, channel, job, language });
    follow(id, ruleOf(job.answer?.deadlines));
  };
  /** Show what official websites said. The conversation with the model never includes it. */
  const showWeb = (id: string, web: WebResult, language: string) =>
    push(id, { role: "nora", text: "", channel: "typed", web, language });
  /** Show what a letter says and its due dates. */
  const showLetter = (id: string, letter: LetterResult) => {
    push(id, { role: "nora", text: describeLetter(letter, code(id)), channel: "photo", letter, language: code(id) });
    follow(id, ruleOf(letter.deadlines));
  };
  /** Show due dates worked out during a spoken conversation. */
  const showDeadlines = (id: string, card: DeadlineCard, someoneElse: boolean) => {
    const answer: Answer = {
      status: "answered", answer: "", language: "en", citations: [], verified: true, deadlines: card, follow_ups: [],
      about_someone_else: someoneElse,
    };
    const language = code(id);
    const text = card.letter_date
      ? say(language, "Here are your due dates, counted from {date}.", { date: longDate(card.letter_date, language) })
      : say(language, "What day did you get the Dismissal Notice? Please give the month and the day.");
    push(id, { role: "nora", text, channel: "voice", answer, language });
    follow(id, ruleOf(card));
  };
  /** Use a corrected date everywhere from now on, in a call too. */
  const correctCard = (id: string, message: number, card: DeadlineCard) => {
    edit(id, (all) => correct(all, message, card));
    tell(id, `The member corrected the letter on screen. ${deadlineSummary(card)} Wait for them to ask.`);
  };

  /** Hang up, turn off the camera and stop reading aloud, before another chat comes on screen. */
  const quiet = () => {
    release(); // an answer still waiting for her voice goes to the chat it belongs to
    session.current?.stop();
    if (cameraRef.current) stopCamera();
    hush();
    setPassage(null);
    closePage();
    setUploading(false);
    if (narrow) setListOpen(false);
  };
  /** Be ready for typing. On a phone that would cover half the page with the keyboard. */
  const focusBox = () => {
    if (!phone) setTimeout(() => question.current?.focus(), 0);
  };
  /** Go back to a chat. Whatever Nora is doing in the other one carries on. */
  const openChat = (id: string) => {
    if (id !== activeNow.current) {
      quiet();
      show(id);
      setPage(pageOf(said(id)));
    } else if (narrow) setListOpen(false);
    focusBox();
  };
  /** Start another chat. The chosen language stays. */
  const startChat = () => {
    if (empty) {
      if (narrow) setListOpen(false);
      closePage();
      setUploading(false);
      return focusBox();
    }
    quiet();
    start();
    setPage({ ...FIRST_PAGE });
    focusBox();
  };
  /** Delete a chat, and stop whatever it was waiting for. */
  const deleteChat = (id: string) => {
    stoppers.current.get(id)?.abort();
    stoppers.current.delete(id);
    const pdf = find(id)?.pdf;
    if (pdf) {
      void api.forgetPdf(pdf.id);
      void import("./components/Handbook").then((m) => m.closePdf(pdf.file));
    }
    if (said(id).some((m) => m.job?.state === "waiting" && !m.settled)) void api.forgetJobs();
    if (id === activeNow.current) {
      if (held.current) clearTimeout(held.current.timer);
      held.current = null;
      startChat();
    }
    remove(id);
  };

  /** Start something that can be cancelled. */
  const begin = (id: string, doing: string) => {
    change(id, { doing, steps: [] });
    const stopper = new AbortController();
    stoppers.current.set(id, stopper);
    return stopper.signal;
  };
  /** It is over, unless something newer has started in that chat. */
  const finish = (id: string, signal: AbortSignal) => {
    if (stoppers.current.get(id)?.signal === signal) change(id, { doing: "" });
  };

  /** Take the agent's steps as they arrive, unless the member has cancelled. */
  const onStep = (id: string, signal: AbortSignal) => {
    const steps: JobStep[] = [];
    return (step: JobStep) => {
      steps.push(step);
      if (!signal.aborted) change(id, { steps: [...steps] });
    };
  };

  /** Start a job for a question. Its steps show while it works. */
  const startJob = (id: string, kind: JobKind, question: string, history: Turn[], signal: AbortSignal) => {
    change(id, { doing: "Working on it" });
    const letter = memberLetter(said(id));
    return api.startJob(kind, question, {
      history, language: languageRef.current || null, letter, onStep: onStep(id, signal), signal, chat: id,
    });
  };

  /** Send the member's yes, no or change to the job that is waiting. */
  async function replyToJob(message: Message, reply: JobReply, words = "") {
    if (busy) return;
    const id = active.id;
    const language = message.language ?? "en";
    const reads = { yes: say(language, "Yes, draft it"), no: say(language, "No, don't draft it"), change: words };
    edit(id, (all) => all.map((m) => (m.id === message.id ? { ...m, settled: true } : m)));
    push(id, { role: "user", text: reads[reply], channel: "typed" });
    list.current?.focus(); // the button that was pressed is gone
    const signal = begin(id, "Working on it");
    try {
      const job = await api.replyToJob(message.job!.id!, reply, words, onStep(id, signal), signal);
      if (signal.aborted) return;
      showJob(id, job, "typed", language);
      tell(
        id,
        `The member pressed "${reads[reply]}" on screen. This is now on the screen: ${JSON.stringify(jobForVoice(job))} Tell them briefly.`,
      );
    } catch (error) {
      if (!signal.aborted) complain(id, (error as Error).message, reply === "change");
    } finally {
      finish(id, signal);
    }
  }

  /** Have a PDF read, and make the empty chat about it. A failure is shown beside the button. */
  async function openPdf(file: File, signal: AbortSignal, onStep: (step: UploadStep) => void) {
    const id = active.id;
    const info = await api.uploadPdf(file, signal, onStep);
    // Cancelled, or the chat was left, while the PDF was being read. Nobody will ask about it.
    if (signal.aborted || activeNow.current !== id) return void api.forgetPdf(info.id);
    quiet(); // a call and the camera only know the handbook
    change(id, { pdf: { ...info, name: file.name, file }, draft: "" });
    push(id, { role: "nora", text: readNote(code(id), info), language: code(id), channel: "typed", note: true, tries: PDF_TRIES });
    setPage({ ...FIRST_PAGE });
    focusBox();
  }

  /** Ask about the chat's PDF. If the server has forgotten it by now, it is read again first. */
  async function askPdf(id: string, pdf: OpenPdf, text: string, history: Turn[], about: Passage | null, signal: AbortSignal) {
    const options = { passage: about, language: language || null, signal };
    try {
      return await api.askPdf(pdf.id, text, history, options);
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 410) throw error;
      const again = await api.uploadPdf(pdf.file, signal);
      if (!find(id)) return void api.forgetPdf(again.id); // the chat was deleted meanwhile
      change(id, { pdf: { ...pdf, id: again.id } });
      return api.askPdf(again.id, text, history, options);
    }
  }

  /** Send a typed question, along with any highlighted words. */
  async function ask(words: string, about: Passage | null = passageRef.current, stay = !!about) {
    const text = words.trim();
    if (!text || busy) return;
    const id = active.id;
    const waiting = messages.at(-1);
    const said = yesOrNo(text);
    if (said && waiting?.job?.state === "waiting" && !waiting.settled) {
      change(id, { draft: "" });
      return replyToJob(waiting, said);
    }
    const history = toHistory(messages);
    change(id, { draft: "" });
    setPassage(null);
    closePage();
    setPage(unmarked); // the marks belong to the answer before this question
    push(id, { role: "user", text, channel: "typed", passage: about ?? undefined });
    const pdf = active.pdf;
    const signal = begin(id, pdf ? "Checking your PDF" : "Checking the handbook");
    try {
      if (pdf) {
        const answer = await askPdf(id, pdf, text, history, about, signal);
        if (answer && !signal.aborted) showAnswer(id, answer, "typed", stay);
        return;
      }
      const letter = memberLetter(messages);
      const answer = await api.ask(text, history, {
        passage: about, language: language || null, letter, headsUpsShown: headsUpsShown(messages), signal,
      });
      if (signal.aborted) return;
      if (answer.job) {
        const job = await startJob(id, answer.job, text, history, signal);
        if (signal.aborted) return;
        showJob(id, job, "typed", codeOf(language) ?? answer.language);
        tell(
          id,
          `The member typed: "${text.slice(0, 300)}". This is now on the screen: ${JSON.stringify(jobForVoice(job))} Tell them briefly.`,
        );
        return;
      }
      showAnswer(id, answer, "typed", stay);
      const dates = answer.deadlines ? ` ${deadlineSummary(answer.deadlines)}` : "";
      // If a spoken conversation is open too, let that Nora know what was typed.
      tell(
        id,
        `The member typed: "${text.slice(0, 300)}". The screen shows this checked answer: ${withoutMarkers(answer.answer)}${dates} Say it aloud in one short sentence.`,
      );
    } catch (error) {
      if (!signal.aborted) complain(id, (error as Error).message, true);
    } finally {
      finish(id, signal);
    }
  }

  /** Read a letter from the camera or from an uploaded file. `watching` is the camera it was shown to, if any. */
  async function readLetter(getFile: () => Promise<Blob>, watching: MediaStream | null = null) {
    if (busy) return;
    const id = active.id;
    const signal = begin(id, "Reading your letter");
    try {
      const file = await getFile();
      if (signal.aborted) return; // cancelled while the file was being prepared
      push(id, { role: "user", text: "I showed you a letter.", channel: "photo" });
      const letter = await api.letter(file, nameOf(code(id)) ?? null, signal);
      if (signal.aborted) return;
      showLetter(id, letter);
      doneWatching(watching, letter);
      const dates = letter.deadlines ? ` ${deadlineSummary(letter.deadlines)}` : "";
      tell(id, `The member shared a letter. It was read: ${describeLetter(letter)}${dates} Tell them briefly.`);
    } catch (error) {
      if (signal.aborted) return;
      complain(id, error instanceof DOMException ? "That file isn't a photo or PDF that Nora can open." : (error as Error).message);
    } finally {
      finish(id, signal);
    }
  }

  /** Turn the camera on, and share it with the spoken conversation if one is open. */
  async function startCamera() {
    const id = active.id;
    try {
      const stream = await openCamera();
      // The browser may have asked first, and another chat may be on screen by now.
      if (activeNow.current !== id) return stream.getTracks().forEach((t) => t.stop());
      cameraRef.current = stream;
      setCamera(stream);
      stream.getVideoTracks()[0]!.onended = stopCamera;
      await session.current?.showCamera(stream.getVideoTracks()[0]!);
    } catch (error) {
      complain(id, explain(error));
      complain(id, "You can upload a photo or PDF instead.");
    }
  }
  /** Turn the camera off everywhere. */
  function stopCamera() {
    cameraRef.current?.getTracks().forEach((t) => t.stop());
    cameraRef.current = null;
    setCamera(null);
    void session.current?.showCamera(null);
  }
  /**
   * Turn the camera off once it has done its job. It stays on when the letter could not be read, so the
   * member can try again, and when it is no longer the camera that took the photo.
   */
  function doneWatching(watching: MediaStream | null, { letter, deadlines }: LetterResult) {
    const read = letter.readable || deadlines;
    if (read && watching && watching === cameraRef.current) stopCamera();
  }

  /** Start a spoken conversation. */
  function talk() {
    hush(); // so Nora doesn't hear her own reading
    const id = active.id;
    callChat.current = id;
    let connected = false; // true once Nora has started listening
    let watching: MediaStream | null = null; // the camera that took this call's latest photo
    const current: LiveSession = new LiveSession((sdp, history) => api.live(sdp, history, languageRef.current || null, memberLetter(said(id))), {
      onState: (state, reason) => {
        if (session.current !== current) return; // a late event from an earlier conversation
        setLive(state);
        if (state === "on") connected = true;
        if (state === "on" && cameraRef.current) {
          void current.showCamera(cameraRef.current.getVideoTracks()[0]!);
        }
        if (state === "off") {
          release();
          session.current = null;
          // Hanging up turns the camera off too. A call that never started leaves it as it was.
          if (connected && cameraRef.current) stopCamera();
          edit(id, endSpeech);
          setMuted(false);
          if (reason) complain(id, reason, true);
        }
      },
      onSpeech: (role, delta, start, end) => {
        if (session.current !== current) return;
        release();
        edit(id, (all) => addSpeech(all, role, delta, start, end));
      },
      onAudio: (stream) => {
        if (speaker.current) speaker.current.srcObject = stream;
      },
      onReport: (report) => void api.liveEnded(report),
      onAbandoned: (id) => void api.liveEnd(id),
      onTool: (name, args) =>
        runTool(name, args, {
          api,
          history: () => toHistory(said(id)),
          passage: () => passageRef.current,
          language: () => languageRef.current || null,
          letter: () => memberLetter(said(id)),
          headsUpsShown: () => headsUpsShown(said(id)),
          startJob: async (kind, question) => {
            // Two at once would leave the first with no way to cancel it.
            if (find(id)?.doing) throw new Error("Nora is still working on something else.");
            const signal = begin(id, "Working on it");
            try {
              const job = await startJob(id, kind, question, toHistory(said(id)), signal);
              if (signal.aborted) throw new Error("The member pressed Cancel.");
              const language = code(id);
              whenSpoken(() => showJob(id, job, "voice", language));
              return job;
            } catch (error) {
              throw signal.aborted ? new Error("The member pressed Cancel.") : error;
            } finally {
              finish(id, signal);
            }
          },
          letterLanguage: () => nameOf(code(id)) ?? null,
          photo: async () => {
            if (session.current !== current || !cameraRef.current || !video.current) return null;
            watching = cameraRef.current;
            return takePhoto(video.current);
          },
          showAnswer: (a) => whenSpoken(() => showAnswer(id, a, "voice", !!passageRef.current)),
          showLetter: (l) => {
            doneWatching(watching, l); // now, not when she speaks, because the photo is already read
            whenSpoken(() => showLetter(id, l));
          },
          showDeadlines: (c, other) => whenSpoken(() => showDeadlines(id, c, other)),
        }),
    });
    session.current = current;
    void current.start(toHistory(said(id)));
  }

  /** A chosen file, ready to send. A photo is made smaller first, and a PDF goes as it is. */
  async function letterFile(file: File): Promise<Blob> {
    if (!isPdf(file)) return shrink(file);
    const problem = whyNot(file, MAX_LETTER_MB);
    if (problem) throw new Error(problem);
    return file;
  }
  /** Choose a photo or PDF of a letter. On a phone this can open the camera too. */
  const pickLetter = () => picker.current?.click();
  const covered = listOpen && narrow;
  return (
    <div className={`app ${pageOpen ? "page-open" : ""} ${filling ? "page-large" : ""}`}>
      <Sidebar
        chats={chats}
        activeId={active.id}
        open={listOpen}
        over={narrow}
        behind={filling}
        keeping={keeping}
        full={full}
        onToggle={() => setListOpen(!listOpen)}
        onNew={startChat}
        onOpen={openChat}
        onDelete={deleteChat}
        onKeep={keep}
        onSignOut={onSignOut}
      />
      {covered && <div className="scrim" onClick={() => setListOpen(false)} />}
      <main className={`conversation ${empty ? "empty" : ""}`} inert={covered || filling}>
        <header className="top">
          <button className="open-list" aria-label="Show chats" onClick={() => setListOpen(true)}>
            <Icon name="menu" />
          </button>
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
            {!empty && (
              <button className="print" aria-label="Print or save" title="Print or save" onClick={() => window.print()}>
                <Icon name="print" />
              </button>
            )}
            {!empty && (
              <button className="new-here" aria-label="Start a new chat" onClick={startChat}>
                <Icon name="plus" />
              </button>
            )}
          </div>
          <button className="open-page" onClick={() => setPageOpen(true)}>
            <Icon name="book" />
            {active.pdf ? "PDF" : "Handbook"}
          </button>
        </header>

        {!ready && (
          <p className="notice no-key" role="alert">
            Nora needs an OpenAI key. Add it to the .env file, then restart the server.
          </p>
        )}
        {/* Other chats stay on the page, hidden, so an edited appeal letter is still there on return. */}
        {chats.filter((chat) => opened.current.has(chat.id)).map((chat) => {
          const here = chat.id === active.id;
          return (
            <div
              key={chat.id}
              className="messages"
              role="log"
              aria-live="polite"
              tabIndex={-1}
              hidden={!here}
              ref={here ? list : undefined}
            >
              {chat.messages.length === 0 && here && (
                <>
                  <ModePicker uploading={uploading} onPick={setUploading} />
                  {!uploading && <Welcome language={codeOf(language) ?? "en"} />}
                </>
              )}
              {chat.from && (
                <p className="day">From {longDate(chat.from, "en")}. Days left are counted again from today.</p>
              )}
              {chat.messages.map((m, i) => (
                <Bubble
                  key={m.id}
                  message={m}
                  latest={i === chat.messages.length - 1}
                  busy={!!chat.doing}
                  marked={here && m.id === marked}
                  active={page.active}
                  pdf={!!chat.pdf}
                  onShowPage={showPage}
                  onAsk={(q) => ask(q)}
                  onCorrect={(message, card) => correctCard(chat.id, message, card)}
                  onReply={replyToJob}
                  onWebResult={(result, spoken) => showWeb(chat.id, result, spoken)}
                />
              ))}
              {chat.doing && (
                <Thinking
                  doing={chat.doing}
                  steps={chat.steps}
                  language={code(chat.id)}
                  onCancel={() => stoppers.current.get(chat.id)?.abort()}
                />
              )}
            </div>
          );
        })}

        {camera && (
          <div className="camera">
            <video ref={video} autoPlay playsInline muted aria-label="Your camera" />
            <div>
              <p>Hold the letter flat so the date is easy to read.</p>
              <button className="primary" disabled={!!busy} onClick={() => readLetter(() => takePhoto(video.current!), camera)}>
                Read this letter
              </button>
              <button onClick={stopCamera}>Turn off camera</button>
            </div>
          </div>
        )}

        {live !== "off" && (
          <div className={`live ${live} ${muted ? "muted" : ""}`} role="status">
            <i className="waves" aria-hidden="true">
              <b />
              <b />
              <b />
              <b />
            </i>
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

        {choosing && <UploadPanel key={active.id} language={codeOf(language) ?? "en"} onFile={openPdf} />}
        {!choosing && <Composer
          draft={active.draft}
          passage={passage}
          busy={!!busy}
          talking={live !== "off"}
          cameraOn={!!camera}
          centred={empty}
          pdf={!!active.pdf}
          box={question}
          onDraft={(draft) => change(active.id, { draft })}
          onSend={() => void ask(active.draft)}
          onClearPassage={() => highlight(null)}
          onTalk={talk}
          onCamera={startCamera}
          onUpload={pickLetter}
        />}
        {empty && !uploading && <Tries onAsk={(q) => ask(q)} onLetter={pickLetter} />}
        <input
          ref={picker}
          type="file"
          accept="image/jpeg,image/png,image/webp,application/pdf,.pdf"
          hidden
          data-testid="letter-input"
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = ""; // so choosing the same file again still counts
            if (file) void readLetter(() => letterFile(file));
          }}
        />
        <audio ref={speaker} autoPlay />
        <PdfEdge />
      </main>

      <aside inert={covered}>
        <button className="close-page" onClick={() => closePage()}>
          Back to conversation
        </button>
        <Suspense fallback={null}>
          <Handbook
            key={active.pdf ? active.id : "handbook"}
            pdf={active.pdf}
            target={page}
            passage={passage}
            busy={!!busy}
            large={filling}
            onResize={resizePage}
            onHighlight={highlight}
            onClear={() => setPage(unmarked)}
            onExplain={(about, words = "What does this mean for me?") => ask(words, about)}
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
