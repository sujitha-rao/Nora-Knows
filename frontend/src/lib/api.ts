/** Types and calls for Nora's own API. The browser never talks to OpenAI over HTTP. */

export type Status = "answered" | "not_in_handbook" | "needs_detail" | "emergency";
export type LetterType = "adverse_benefit_determination" | "appeal_decision_notice";

export interface Citation {
  page: number;
  pdf_page: number;
  section: string;
  quote: string;
}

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

export interface DeadlineCard {
  letter_type: LetterType;
  letter_date: string;
  letter_date_text: string;
  today: string;
  deadlines: Deadline[];
  caution: string;
}

export interface Answer {
  status: Status;
  answer: string;
  citations: Citation[];
  verified: boolean;
  deadlines: DeadlineCard | null;
  follow_ups: string[];
}

export interface LetterReading {
  readable: boolean;
  letter_type: LetterType | null;
  letter_date: string | null;
  date_as_printed: string | null;
  decision: string | null;
  waiver_services: boolean;
}

export interface LetterResult {
  letter: LetterReading;
  deadlines: DeadlineCard | null;
  problem: string | null;
}

export interface Turn {
  role: "user" | "assistant";
  text: string;
}

export class ApiError extends Error {}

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

const post = <T>(path: string, body: unknown) =>
  send<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

export const api = {
  health: () => send<{ ready: boolean; pages: number }>("/api/health", {}),
  ask: (question: string, history: Turn[]) => post<Answer>("/api/ask", { question, history }),
  deadlines: (letter_type: LetterType, letter_date: string, waiver_services: boolean) =>
    post<DeadlineCard>("/api/deadlines", { letter_type, letter_date, waiver_services }),
  letter: (photo: Blob) => {
    const form = new FormData();
    form.append("photo", photo, "letter.jpg");
    return send<LetterResult>("/api/letter", { method: "POST", body: form });
  },
  live: (sdp: string, history: Turn[]) =>
    post<{ sdp: string; max_seconds: number }>("/api/live", { sdp, history }),
};

export type Api = typeof api;
