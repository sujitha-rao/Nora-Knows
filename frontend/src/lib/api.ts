/** Types and calls for Nora's own API. The browser never talks to OpenAI over HTTP. */

/** Raise this with API_VERSION in backend/nora/main.py whenever a request or reply changes. */
export const API_VERSION = 14;

/** How an answer turned out. */
export type Status = "answered" | "from_letter" | "chat" | "not_in_handbook" | "needs_detail" | "emergency";
/** The letters that start a deadline. */
export type LetterType = "adverse_benefit_determination" | "appeal_decision_notice" | "hearing_dismissal_notice";

/** A part of a page. Positions are percentages of its size, so they fit however large it is drawn. */
export interface Box {
  left: number;
  top: number;
  width: number;
  height: number;
}

/** A row of a chart that is a picture. */
export interface ChartRow extends Box {
  age: number;
}

/** A quote found in the handbook. `page` is printed on the page, and null on the covers. */
export interface Citation {
  page: number | null;
  /** Counts the covers too. */
  pdf_page: number;
  section: string;
  quote: string;
  /** The words are in a picture, so the quote is our own transcript of it. */
  from_chart: boolean;
  rows: ChartRow[];
  /** Where that picture is, when the page has other words too. */
  picture?: Box | null;
  /** The lines of a scanned page that hold the quote. */
  boxes?: Box[];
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

/** Something to do by a date, worked out by the server from a date the member gave. */
export interface DatedStep {
  key: string;
  title: string;
  due: string;
  days_left: number;
  status: "open" | "today" | "passed";
  page: number;
  quote: string;
  note: string;
}

/** The dates around one appointment. */
export interface AppointmentCard {
  date: string;
  steps: DatedStep[];
}

/** Something useful the member did not ask about. `text` may hold {date}, which `step` fills in. */
export interface HeadsUp {
  key: string;
  text: string;
  page: number;
  quote: string;
  step: DatedStep | null;
}

/** Work that takes several steps. */
export type JobKind = "appeal" | "appointment";

/** An offer to check official websites. Nothing is searched until the member agrees. */
export interface WebOffer {
  id: string;
  query: string;
}

/** What official websites say. It is never mixed with the handbook. */
export interface WebResult {
  found: boolean;
  /** With markers: [1] stands for the first source. */
  text: string;
  sources: { title: string; url: string }[];
  query: string;
  checked_on: string;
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
  /** Was each sentence compared with its quote? Missing in chats kept by an older version. */
  support?: "checked" | "unchecked" | "quotes_only";
  deadlines: DeadlineCard | null;
  /** The due dates are for another person's letter. */
  about_someone_else?: boolean;
  /** How many pages were read, and how many there are. Only for a PDF too long to be read whole. */
  pages_read?: number | null;
  pages_in_all?: number | null;
  follow_ups: string[];
  heads_up?: HeadsUp | null;
  appointment?: AppointmentCard | null;
  /** The page starts this job at once, and shows no answer yet. */
  job?: JobKind | null;
  web?: WebOffer | null;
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

/** Something the agent has finished. */
export interface JobStep {
  key: "letter" | "handbook" | "dates" | "appointment" | "draft" | "check";
  page: number | null;
}

/** What the member agrees to before an appeal is drafted. */
export interface Proposal {
  letter_date: string;
  service: string;
  reason: string;
  keep_services: boolean;
  someone_else: boolean;
}

/** How far a job got. While it waits, `id` goes back with the member's reply. */
export interface JobResult {
  state: "waiting" | "done";
  id: string | null;
  proposal: Proposal | null;
  answer: Answer | null;
  appeal: AppealLetter | null;
  steps: JobStep[];
}

/** What the member can say at a pause. */
export type JobReply = "yes" | "no" | "change";

/** What was read from a letter. Null means it was missing or unclear. */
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

/** A picture in the handbook that can be enlarged, and what it says. */
export interface Picture extends Box {
  pdf_page: number;
  title: string;
  /** Our own remark about it, not the handbook's words. */
  note: string;
  lines: string[];
}

/** An earlier message, as the model sees it. */
export interface Turn {
  role: "user" | "assistant";
  text: string;
}

/** What the server read in a PDF someone uploaded. It keeps the words for a while, and not the file. */
export interface DocumentInfo {
  id: string;
  pages: number;
  sections: Section[];
  /** Pages with no words to read, because they are pictures. */
  pictures: number[];
  /** Pages whose words were read from a picture. */
  scans: ScannedPage[];
  /** Pages with columns that could not be put in order. */
  jumbled: number[];
}

/** How far the reading of a PDF has come. */
export interface UploadStep {
  doing: "pages" | "pictures" | "search";
  done: number;
  of: number;
}

/** A scanned page and its lines, which the word search uses. */
export interface ScannedPage {
  page: number;
  lines: string[];
}

/** A failure whose message is safe to show to the member. */
export class ApiError extends Error {
  /** `status` is the HTTP status, or 0 when there was no reply. */
  constructor(message: string, readonly status = 0) {
    super(message);
  }
}

/** What to do when the server no longer knows this browser. */
let signedOut = () => {};
/** Be told when the sign-in has ended. Returns a function that stops it. */
export const onSignedOut = (listener: () => void) => {
  signedOut = listener;
  return () => void (signedOut = () => {});
};

const NO_SERVER = "Nora's server isn't responding. Check that it is running, then try again.";

/** Make a request. Any failure becomes a plain message. */
async function reach(path: string, init: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch (error) {
    if (init.signal?.aborted) throw error; // the member pressed Cancel
    throw new ApiError(NO_SERVER);
  }
  if (!response.ok) {
    if (response.status === 401) signedOut();
    const detail = (await response.json().catch(() => null))?.detail;
    throw new ApiError(
      typeof detail === "string" ? detail : "Something in that request wasn't right. Please try again.",
      response.status,
    );
  }
  return response;
}

/** Make a request and read its JSON reply. */
const send = async <T>(path: string, init: RequestInit) =>
  (await (await reach(path, init)).json().catch(() => null)) as T;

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
const conversation: Record<string, string> = { "X-Nora-Conversation": crypto.randomUUID() };
/** Use another id from now on, so two conversations are never grouped together. */
export const renewConversation = (id: string = crypto.randomUUID()) => void (conversation["X-Nora-Conversation"] = id);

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

/** Start or go on with a job. Its steps arrive one by one, and then its result. */
async function runJob(path: string, body: unknown, onStep: (step: JobStep) => void, signal?: AbortSignal, chat?: string) {
  await checkServer();
  const headers = { "Content-Type": "application/json", ...conversation, ...(chat && { "X-Nora-Conversation": chat }) };
  return follow<JobStep, JobResult>(path, { method: "POST", headers, body: JSON.stringify(body), signal }, onStep);
}

/** Make a request whose reply comes in steps, one JSON object to a line, and wait for its result. */
async function follow<Step, Result>(path: string, init: RequestInit, onStep: (step: Step) => void) {
  const response = await reach(path, init);
  const reader = response.body!.getReader();
  const decoder = new TextDecoder();
  let waiting = "";
  while (true) {
    const { done, value } = await reader.read().catch((error) => {
      if (init.signal?.aborted) throw error;
      throw new ApiError(NO_SERVER);
    });
    waiting += decoder.decode(value, { stream: !done });
    const lines = waiting.split("\n");
    waiting = lines.pop()!; // the last line may not be whole yet
    for (const line of lines) {
      const sent = JSON.parse(line);
      if (sent.type === "step") onStep(sent.step);
      else if (sent.type === "result") return sent.result as Result;
      else {
        if (sent.status === 401) signedOut();
        throw new ApiError(sent.detail, sent.status);
      }
    }
    if (done) throw new ApiError(NO_SERVER); // it stopped before the end
  }
}

/** What can go with a question, besides the conversation. */
export interface AskOptions {
  passage?: Passage | null;
  /** The name of the chosen language, or null for the one the member writes in. */
  language?: string | null;
  letter?: MemberLetter | null;
  /** The keys of heads-ups already given, so none is repeated. */
  headsUpsShown?: string[];
  signal?: AbortSignal;
}

/** What starts a job. */
export interface JobOptions {
  history: Turn[];
  language: string | null;
  letter: MemberLetter | null;
  onStep: (step: JobStep) => void;
  signal?: AbortSignal;
  /** The conversation it belongs to, when that is no longer the one on screen. */
  chat?: string;
}

/** Whether someone is signed in, and whether the owner has set an access code. */
export interface SessionState {
  signed_in: boolean;
  needs_code: boolean;
  /** Offer the one-click way in. */
  demo_account: boolean;
  /** The signed-in name. */
  member: string;
  /** Random, and different for each person. Saved dates are kept under it. */
  member_id: string;
  /** This is the demo account, which anyone may use. */
  shared_account: boolean;
  /** This person may ask about a PDF of their own. */
  uploads: boolean;
  /** Uploading is switched on here, for some accounts at least. */
  uploads_offered: boolean;
  /** The demo account may upload too. */
  demo_uploads: boolean;
}

/** Asked for once, because the handbook and the word search both need it. */
let pictures: Promise<Picture[]> | undefined;

/** Every call the page makes to the server. */
export const api = {
  health: checkServer,
  session: () => checkServer().then(() => send<SessionState>("/api/session", {})),
  signIn: (username: string, password: string, code: string) =>
    post<SessionState>("/api/session", { username, password, code }),
  signOut: () => send<SessionState>("/api/session", { method: "DELETE" }),
  sections: () => send<Section[]>("/api/handbook/sections", {}),
  pictures: () => (pictures ??= send<Picture[]>("/api/handbook/pictures", {}).catch((error) => {
    pictures = undefined; // so it can be tried again
    throw error;
  })),
  ask: (question: string, history: Turn[], { passage = null, language = null, letter = null, headsUpsShown = [], signal }: AskOptions = {}) =>
    post<Answer>("/api/ask", { question, history, passage, language, letter, heads_ups_shown: headsUpsShown }, signal),
  startJob: (kind: JobKind, question: string, { history, language, letter, onStep, signal, chat }: JobOptions) =>
    runJob("/api/job", { kind, question, history, language, letter }, onStep, signal, chat),
  replyToJob: (id: string, reply: JobReply, words: string, onStep: (step: JobStep) => void, signal?: AbortSignal) =>
    runJob("/api/job/reply", { id, reply, words }, onStep, signal),
  /** Forget anything still waiting for the member. Never fails, because the server forgets it soon anyway. */
  forgetJobs: () => fetch("/api/job", { method: "DELETE" }).then(() => {}, () => {}),
  /** Search a few official websites with exactly these words. */
  searchWeb: (id: string, query: string, signal?: AbortSignal) => post<WebResult>("/api/web", { id, query }, signal),
  deadlines: (letter_type: LetterType, letter_date: string | null, waiver_services: boolean) =>
    post<DeadlineCard>("/api/deadlines", { letter_type, letter_date, waiver_services }),
  appeal: (letter_date: string, service: string, reason: string, keep_services: boolean) =>
    post<AppealLetter>("/api/appeal", { letter_date, service, reason, keep_services }),
  /** The photo or PDF is the whole request. A form would make the server write it to its disk. */
  letter: async (file: Blob, language: string | null = null, signal?: AbortSignal) => {
    await checkServer();
    const path = language ? `/api/letter?language=${language}` : "/api/letter";
    const headers = { "Content-Type": "application/octet-stream", ...conversation };
    return send<LetterResult>(path, { method: "POST", headers, body: file, signal });
  },
  /** Have a PDF read, and hear how it is going. Its name is not sent, because the server has no use for it. */
  uploadPdf: async (file: Blob, signal?: AbortSignal, onStep: (step: UploadStep) => void = () => {}) => {
    await checkServer();
    const headers = { "Content-Type": "application/pdf", Accept: "application/x-ndjson", ...conversation };
    return follow<UploadStep, DocumentInfo>("/api/document", { method: "POST", headers, body: file, signal }, onStep);
  },
  /** Ask about an uploaded PDF. The answer comes from that PDF only. */
  askPdf: (id: string, question: string, history: Turn[], { passage = null, language = null, signal }: AskOptions = {}) =>
    post<Answer>(`/api/document/${encodeURIComponent(id)}/ask`, { question, history, passage, language }, signal),
  /** Forget a PDF. Never fails, because the server forgets it soon anyway. Outlives the page closing. */
  forgetPdf: (id: string) =>
    fetch(`/api/document/${encodeURIComponent(id)}`, { method: "DELETE", keepalive: true }).then(() => {}, () => {}),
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
