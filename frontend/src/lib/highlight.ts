/** Find a quoted passage, or a word, among the pieces of text PDF.js reports for a page. */

/** Remove differences between a quote and the page that don't matter, including all spaces. */
const clean = (text: string) =>
  text
    .normalize("NFKC")
    .replace(/[‐‑‒–—−]/g, "-")
    .replace(/[‘’]/g, "'")
    .replace(/[“”]/g, '"')
    .replace(/[\s•●®™]/g, "")
    .toLowerCase();

/** A piece of text that holds part of the quote. */
export interface Match {
  index: number;
  /** The first character of the piece that belongs to the quote, and the one after the last. */
  start: number;
  end: number;
}

/** One character, where it came from, and what stood just before it. */
interface Letter {
  char: string;
  index: number;
  at: number;
  /** "break" is the edge of a piece, which may or may not be the edge of a word. */
  gap: "none" | "space" | "break";
}

/** Join the pieces into single characters without spaces, remembering where each came from. */
function letters(pieces: string[]): Letter[] {
  const found: Letter[] = [];
  let gap: Letter["gap"] = "space";
  pieces.forEach((piece, index) => {
    if (gap === "none") gap = "break";
    for (let at = 0; at < piece.length; at++) {
      const text = clean(piece[at]!);
      if (!text) gap = "space";
      for (const char of text) {
        found.push({ char, index, at, gap });
        gap = "none";
      }
    }
  });
  return found;
}

/** Is there a word on both sides of this spot, so that a space there matters? */
const insideWords = (all: Letter[], i: number) =>
  !!all[i - 1] && !!all[i] && /[\p{L}\p{N}]/u.test(all[i - 1]!.char) && /[\p{L}\p{N}]/u.test(all[i]!.char);

/** Every match from here to there, as the pieces that hold it. */
function piecesOf(source: Letter[]): Match[] {
  const matches: Match[] = [];
  for (const { index, at } of source) {
    const last = matches.at(-1);
    if (last?.index === index) last.end = at + 1;
    else matches.push({ index, start: at, end: at + 1 });
  }
  return matches;
}

/** A part of a table quote this short could be anywhere, so it is not looked for. */
const SHORTEST_PART = 5;

/**
 * Where each part of a quote from a table is. The PDF can store a table in another order than it is
 * read, such as all labels first, so the longest part that is there is found, then the next one.
 * Nothing is returned unless every part is found. A part that is there twice, such as "within two
 * weeks", is left unmarked, because the wrong row could light up.
 */
function findParts(text: string, needle: string): [number, number][] {
  const parts: [number, number][] = [];
  for (let from = 0; from < needle.length; ) {
    let to = from + SHORTEST_PART;
    if (to > needle.length || !text.includes(needle.slice(from, to))) return [];
    while (to < needle.length && text.includes(needle.slice(from, to + 1))) to++;
    const at = text.indexOf(needle.slice(from, to));
    const once = text.indexOf(needle.slice(from, to), at + 1) < 0;
    if (once) parts.push([at, at + to - from]);
    from = to;
  }
  return parts;
}

/** The pieces that hold the first place a quote appears. Spacing and line breaks are ignored. */
export function findPieces(pieces: string[], quote: string): Match[] {
  const page = letters(pieces);
  const text = page.map((l) => l.char).join("");
  const needle = clean(quote).replace(/^[."']+|[."'…]+$/g, "");
  const from = needle ? text.indexOf(needle) : -1;
  if (from >= 0) return piecesOf(page.slice(from, from + needle.length));
  return findParts(text, needle).flatMap(([start, end]) => piecesOf(page.slice(start, end)));
}

/** Terms this short must be a whole word. "ER" would otherwise find "error". */
const SHORT = 3;

/** Every place a word or phrase appears. It must begin where a word begins, so "ride" finds "rides". */
export function findWords(pieces: string[], term: string): Match[] {
  // A hyphen counts as a space, so "over the counter" finds "over-the-counter".
  const loose = (text: string) => text.replace(/[-‐‑‒–—−]/g, " ");
  const page = letters(pieces.map(loose));
  const wanted = letters([loose(term)]);
  const text = page.map((l) => l.char).join("");
  const needle = wanted.map((l) => l.char).join("");
  const matches: Match[] = [];
  for (let from = needle ? text.indexOf(needle) : -1; from >= 0; from = text.indexOf(needle, from + 1)) {
    const to = from + needle.length;
    const startsWord = !insideWords(page, from) || page[from]!.gap !== "none";
    const endsWord = needle.length > SHORT || !insideWords(page, to) || page[to]!.gap !== "none";
    // Spaces must agree too, or "then" would find "the network".
    const spaced = wanted.every((l, i) => {
      if (!i || !insideWords(page, from + i)) return true;
      const gap = page[from + i]!.gap;
      return gap === "break" || gap === l.gap;
    });
    if (startsWord && endsWord && spaced) matches.push(...piecesOf(page.slice(from, to)));
  }
  return matches;
}
