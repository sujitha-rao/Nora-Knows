/** A PDF someone uploaded, as this tab holds it. The file stays here, and only its words are on the server. */

import type { DocumentInfo, UploadStep } from "./api";
import { say } from "./text";

export interface OpenPdf extends DocumentInfo {
  /** The name of the file. It is shown here, and never sent anywhere. */
  name: string;
  file: Blob;
}

/** Keep in step with max_pdf_bytes, max_pdf_pages and max_scanned_pages in backend/nora/config.py. The server has the last word. */
export const MAX_MB = 50;
export const MAX_PAGES = 500;
/** The largest PDF that can be shown as a letter, as in config.py. */
export const MAX_LETTER_MB = 20;
export const MAX_SCANS = 20;

/** Questions that fit any document. */
export const PDF_TRIES = [
  "What is this document about?",
  "What dates or deadlines does it mention?",
  "What costs does it mention?",
];

/** What Nora says once she has read a PDF, with any pages that were scans or could not be read. */
export function readNote(language: string, { pages, pictures, scans, jumbled }: Pick<DocumentInfo, "pages" | "pictures" | "scans" | "jumbled">): string {
  const read = say(language, "I've read your PDF. What would you like to know? I'll answer only from this document.");
  const scanned =
    scans.length > 0 &&
    say(language, "I read these pages from pictures, so check important numbers on the page: {list}.", {
      list: scans.map((s) => s.page).join(", "),
    });
  const missed =
    pictures.length > 0 &&
    say(language, "I couldn't read these pages, because they are pictures: {list}.", { list: pictures.join(", ") });
  const mixed =
    jumbled.length > 0 &&
    say(language, "The columns on these pages are hard to follow, so check my answers on the page: {list}.", { list: jumbled.join(", ") });
  return [pages > 0 && read, scanned, missed, mixed].filter(Boolean).join("\n");
}

/** What is being done with a PDF, in words, and which part of all the work is finished, from 0 to 1. */
export function progress(step: UploadStep | undefined): { words: string; part: number } {
  if (!step) return { words: "Sending your PDF", part: 0 };
  const { doing, done, of } = step;
  const part = of ? done / of : 0;
  // Each kind of work has its own stretch of the bar, so the bar never goes back.
  if (doing === "pages") return { words: `Reading page ${Math.min(done + 1, of)} of ${of}`, part: part * 0.5 };
  if (doing === "pictures") return { words: `Looking closely at harder pages: ${done} of ${of} done`, part: 0.5 + part * 0.4 };
  return { words: "Getting a long PDF ready to search", part: 0.9 + part * 0.1 };
}

/** Is this a PDF, as far as its name and type tell? The server looks inside. */
export const isPdf = (file: Pick<File, "name" | "type">) => file.type === "application/pdf" || /\.pdf$/i.test(file.name);

/** Why a file can't even be sent as a PDF of up to `most` MB, or nothing if it can. */
export function whyNot(file: Pick<File, "name" | "type" | "size">, most = MAX_MB): string | undefined {
  if (!isPdf(file)) return "That file isn't a PDF. Please choose a PDF.";
  if (file.size > most * 1024 * 1024) return `That file is too large. Please use a PDF of up to ${most} MB.`;
  return undefined;
}
