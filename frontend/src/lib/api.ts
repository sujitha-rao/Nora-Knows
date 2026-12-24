/** Types and calls for Nora's own API. The browser never talks to OpenAI over HTTP. */

/** Raise this with API_VERSION in backend/nora/main.py whenever a request or reply changes. */
export const API_VERSION = 6;

/** How an answer turned out. */
export type Status = "answered" | "from_letter" | "chat" | "not_in_handbook" | "needs_detail" | "emergency";
/** The letters that start a deadline. */
export type LetterType = "adverse_benefit_determination" | "appeal_decision_notice" | "hearing_dismissal_notice";

/** A row of a chart that is a picture. Positions are percentages of the page. */
export interface ChartRow {
  age: number;
  left: number;
  top: number;
  width: number;
  height: number;
}

/** A quote found in the handbook. `page` is printed on the page, and null on the covers. */
export interface Citation {
  page: number | null;
  /** Counts the covers too. */
  pdf_page: number;
  section: string;
  quote: string;
  /** The page is a picture, so the quote is our own transcript of it. */
  from_chart: boolean;
  rows: ChartRow[];
}

/** One due date, and the handbook sentence that sets it. */
export interface Deadline {
  key: string;
  title: string;
  due: string;
  due_text: string;
  days_left: number;
  status: "open" | "today" | "passed";
  falls_on_weekend: boolean;
  rule_days: number;
  page: number;
  quote: string;
  note: string;
}

/** All the due dates that follow from one letter. */
export interface DeadlineCard {
  letter_type: LetterType;
  /** Null until the member says when the notice arrived. */
  letter_date: string | null;
  letter_date_text: string;
  counted_from: "printed" | "received";
  waiver_services: boolean;
  today: string;
  deadlines: Deadline[];
  caution: string;
}

/** A checked answer. `verified` is false when a quote could not be confirmed. */
export interface Answer {
  status: Status;
  /** With markers: [1] stands beside what the first citation supports. */
  answer: string;
  /** Two-letter code, such as "es". */
  language: string;
  citations: Citation[];
  verified: boolean;
  deadlines: DeadlineCard | null;
  /** The due dates are for another person's letter. */
  about_someone_else?: boolean;
  follow_ups: string[];
}

/** A drafted appeal, and how to send it. */
export interface AppealLetter {
  text: string;
  address: string[];
  fax: string;
  email: string;
  page: number;
  /** The member may be in danger, so show where to get help first. */
  crisis: boolean;
}

/** What was read from a photo. Null means it was missing or unclear. */
export interface LetterReading {
  readable: boolean;
  letter_type: LetterType | null;
  letter_date: string | null;
  date_as_printed: string | null;
  decision: string | null;
  /** What the letter tells the member to do, with any due dates printed in it. */
  to_do: string | null;
  /** True when the member got what they asked for. */
  favorable: boolean | null;
  waiver_services: boolean;
  /** A sign of a scam. */
  asks_for_money?: boolean;
}

/** A letter with its due dates, or the reason there are none. */
export interface LetterResult {
  letter: LetterReading;
  deadlines: DeadlineCard | null;
  problem: string | null;
}

/** A heading in the drop-down list. `top` is how far down its page it sits, from 0 to 1. */
export interface Section {
  title: string;
  level: number;
  pdf_page: number;
  printed_page: number;
  top: number;
}

/** Words highlighted on a handbook page. `page` is the printed number, or null on the covers. */
export interface Passage {
  page: number | null;
  text: string;
}

/** The letter the conversation is about, sent with every question so it is never forgotten. */
export interface MemberLetter {
  letter_type: LetterType | null;
  letter_date: string | null;
  waiver_services: boolean;
  favorable: boolean | null;
  reading: string;
  /** The only letter so far was sent to someone else. */
  someone_else: boolean;
}

/** What a picture of a chart says. */
export interface ChartText {
  pdf_page: number;
  lines: string[];
}

/** An earlier message, as the model sees it. */
export interface Turn {
  role: "user" | "assistant";
  text: string;
}

/** A failure whose message is safe to show to the member. */
export class ApiError extends Error {}

/** What to do when the server no longer knows this browser. */
let signedOut = () => {};
/** Be told when the sign-in has ended. Returns a function that stops it. */
export const onSignedOut = (listener: () => void) => {
  signedOut = listener;
  return () => void (signedOut = () => {});
};

/** Make a request, and turn any failure into a plain message. */
async function send<T>(path: string, init: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch (error) {
    if (init.signal?.aborted) throw error; // the member pressed Cancel
    throw new ApiError("Nora's server isn't responding. Check that it is running, then try again.");
  }
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401) signedOut();
    const detail = body?.detail;
    throw new ApiError(
      typeof detail === "string" ? detail : "Something in that request wasn't right. Please try again.",
    );
  }
  return body as T;
}

/** Whether the server is ready, and which version it is. */
export interface Health {
  ready: boolean;
  pages: number;
  /** Missing from servers older than the version check. */
  version?: number;
}

const OUTDATED =
  "An older copy of Nora is still running, so I can't answer properly yet. Press the Run button (F5) again, or stop Nora and start her again. Then reload this page.";

let current: Promise<Health> | undefined;

/**
 * Make sure the server is as new as this page. An older one would silently ignore what it doesn't
 * know, such as highlighted words, and answer the wrong question. Only a good result is remembered.
 */
const checkServer = () =>
  (current ??= send<Health>("/api/health", {})
    .then((health) => {
      if (health.version !== API_VERSION) throw new ApiError(OUTDATED);
      return health;
    })
    .catch((error) => {
      current = undefined;
      throw error;
    }));

/** A random id for this conversation, kept only in memory. It groups steps in traces and names nobody. */
const conversation = { "X-Nora-Conversation": crypto.randomUUID() };
/** Use a new id from now on, so two conversations are never grouped together. */
export const renewConversation = () => void (conversation["X-Nora-Conversation"] = crypto.randomUUID());

/** How a voice call went, in numbers only. The server records it if tracing is on. */
export interface CallReport {
  seconds: number;
  camera_seconds: number;
  ended_by: "member" | "time_limit" | "content" | "connection_lost" | "closed";
  tool_calls: number;
  input_tokens: number;
  cached_tokens: number;
  cache_write_tokens: number;
  output_tokens: number;
  reasoning_tokens: number;
}

/** Send JSON to the server and read its JSON reply. */
const post = async <T>(path: string, body: unknown, signal?: AbortSignal) => {
  await checkServer();
  return send<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...conversation },
    body: JSON.stringify(body),
    signal,
  });
};

/** What can go with a question, besides the conversation. */
export interface AskOptions {
  passage?: Passage | null;
  /** The name of the chosen language, or null for the one the member writes in. */
  language?: string | null;
  letter?: MemberLetter | null;
  signal?: AbortSignal;
}

/** Whether someone is signed in, and whether the owner has set an access code. */
export interface SessionState {
  signed_in: boolean;
  needs_code: boolean;
  /** The made-up member's name. */
  member: string;
}

/** Every call the page makes to the server. */
export const api = {
  health: checkServer,
  session: () => checkServer().then(() => send<SessionState>("/api/session", {})),
  signIn: (code: string) => post<SessionState>("/api/session", { code }),
  signOut: () => send<SessionState>("/api/session", { method: "DELETE" }),
  sections: () => send<Section[]>("/api/handbook/sections", {}),
  charts: () => send<ChartText[]>("/api/handbook/charts", {}),
  ask: (question: string, history: Turn[], { passage = null, language = null, letter = null, signal }: AskOptions = {}) =>
    post<Answer>("/api/ask", { question, history, passage, language, letter }, signal),
  deadlines: (letter_type: LetterType, letter_date: string | null, waiver_services: boolean) =>
    post<DeadlineCard>("/api/deadlines", { letter_type, letter_date, waiver_services }),
  appeal: (letter_date: string, service: string, reason: string, keep_services: boolean) =>
    post<AppealLetter>("/api/appeal", { letter_date, service, reason, keep_services }),
  /** The photo is the whole request. A form would make the server write it to its disk. */
  letter: async (photo: Blob, language: string | null = null, signal?: AbortSignal) => {
    await checkServer();
    const path = language ? `/api/letter?language=${language}` : "/api/letter";
    const headers = { "Content-Type": "application/octet-stream", ...conversation };
    return send<LetterResult>(path, { method: "POST", headers, body: photo, signal });
  },
  live: (sdp: string, history: Turn[], language: string | null = null, letter: MemberLetter | null = null) =>
    post<{ id: string; sdp: string; max_seconds: number }>("/api/live", { sdp, history, language, letter }),
  /** Close a call that was given up on before it connected. The server's time limit is the backup. */
  liveEnd: (id: string) => post("/api/live/end", { id }).then(() => {}, () => {}),
  /** Never fails, because a lost report must not disturb the member. Outlives the page closing. */
  liveEnded: (report: CallReport) =>
    fetch("/api/live/ended", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...conversation },
      body: JSON.stringify(report),
      keepalive: true,
    }).then(() => {}, () => {}),
};

/** The shape of `api`, so tests can stand in for it. */
export type Api = typeof api;
