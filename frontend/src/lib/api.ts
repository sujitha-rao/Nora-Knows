/** Types and calls for Nora's own API. The browser never talks to OpenAI over HTTP. */

/** Raise this with API_VERSION in backend/nora/main.py whenever a request or reply changes. */
export const API_VERSION = 3;

/** How an answer turned out. */
export type Status = "answered" | "not_in_handbook" | "needs_detail" | "emergency";
/** The two letters that start a deadline. */
export type LetterType = "adverse_benefit_determination" | "appeal_decision_notice";

/** A quote found in the handbook. `page` is printed on the page; `pdf_page` counts the covers too. */
export interface Citation {
  page: number;
  pdf_page: number;
  section: string;
  quote: string;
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
  letter_date: string;
  letter_date_text: string;
  today: string;
  deadlines: Deadline[];
  caution: string;
}

/** A checked answer. `verified` is false when a quote could not be confirmed. */
export interface Answer {
  status: Status;
  answer: string;
  /** Two-letter code, such as "es". */
  language: string;
  citations: Citation[];
  verified: boolean;
  deadlines: DeadlineCard | null;
  follow_ups: string[];
}

/** A drafted appeal, and how to send it. */
export interface AppealLetter {
  text: string;
  address: string[];
  fax: string;
  email: string;
  page: number;
}

/** What was read from a photo. Null means it was missing or unclear. */
export interface LetterReading {
  readable: boolean;
  letter_type: LetterType | null;
  letter_date: string | null;
  date_as_printed: string | null;
  decision: string | null;
  waiver_services: boolean;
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

/** An earlier message, as the model sees it. */
export interface Turn {
  role: "user" | "assistant";
  text: string;
}

/** A failure whose message is safe to show to the member. */
export class ApiError extends Error {}

/** Make a request, and turn any failure into a plain message. */
async function send<T>(path: string, init: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch {
    throw new ApiError("Nora's server isn't responding. Check that it is running, then try again.");
  }
  const body = await response.json().catch(() => null);
  if (!response.ok) {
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

/** Send JSON to the server and read its JSON reply. */
const post = async <T>(path: string, body: unknown) => {
  await checkServer();
  return send<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
};

/** Every call the page makes to the server. */
export const api = {
  health: checkServer,
  sections: () => send<Section[]>("/api/handbook/sections", {}),
  ask: (question: string, history: Turn[], passage: Passage | null = null, language: string | null = null) =>
    post<Answer>("/api/ask", { question, history, passage, language }),
  deadlines: (letter_type: LetterType, letter_date: string, waiver_services: boolean) =>
    post<DeadlineCard>("/api/deadlines", { letter_type, letter_date, waiver_services }),
  appeal: (letter_date: string, service: string, reason: string, keep_services: boolean) =>
    post<AppealLetter>("/api/appeal", { letter_date, service, reason, keep_services }),
  letter: async (photo: Blob) => {
    await checkServer();
    const form = new FormData();
    form.append("photo", photo, "letter.jpg");
    return send<LetterResult>("/api/letter", { method: "POST", body: form });
  },
  live: (sdp: string, history: Turn[], language: string | null = null) =>
    post<{ sdp: string; max_seconds: number }>("/api/live", { sdp, history, language }),
};

/** The shape of `api`, so tests can stand in for it. */
export type Api = typeof api;
