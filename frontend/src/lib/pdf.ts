/** A PDF someone uploaded, as this tab holds it. The file stays here, and only its words are on the server. */

import type { DocumentInfo } from "./api";
import { say } from "./text";

export interface OpenPdf extends DocumentInfo {
  /** The name of the file. It is shown here, and never sent anywhere. */
  name: string;
  file: Blob;
}

/** Keep in step with max_pdf_bytes and max_pdf_pages in backend/nora/config.py. The server has the last word. */
export const MAX_MB = 20;
export const MAX_PAGES = 100;

/** Questions that fit any document. */
export const PDF_TRIES = [
  "What is this document about?",
  "What dates or deadlines does it mention?",
  "What costs does it mention?",
];

/** What Nora says once she has read a PDF, with any pages she could not read. */
export function readNote(language: string, { pages, pictures }: Pick<DocumentInfo, "pages" | "pictures">): string {
  const read = say(language, "I've read your PDF. What would you like to know? I'll answer only from this document.");
  if (!pictures.length) return read;
  const missed = say(language, "I couldn't read these pages, because they are pictures: {list}.", { list: pictures.join(", ") });
  return pages > 0 ? `${read}\n${missed}` : missed;
}

/** Why a file can't even be sent, or nothing if it can. */
export function whyNot(file: Pick<File, "name" | "type" | "size">): string | undefined {
  if (file.type !== "application/pdf" && !/\.pdf$/i.test(file.name)) return "That file isn't a PDF. Please choose a PDF.";
  if (file.size > MAX_MB * 1024 * 1024) return `That file is too large. Please use a PDF of up to ${MAX_MB} MB.`;
  return undefined;
}
