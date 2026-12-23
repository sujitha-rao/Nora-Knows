/** Find a quoted passage among the pieces of text PDF.js reports for a page. */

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
  /** Where the quote starts and ends within the piece, from 0 to 1. */
  from: number;
  to: number;
}

/**
 * The pieces that hold the quote. Spacing and line breaks are ignored.
 * `all` finds every place it appears, as a word search needs. Otherwise only the first counts.
 */
export function findPieces(pieces: string[], quote: string, all = false): Match[] {
  // Join the page into one string, remembering which piece each character came from.
  const owner: number[] = [];
  let page = "";
  pieces.forEach((piece, index) => {
    const text = clean(piece);
    page += text;
    for (let i = 0; i < text.length; i++) owner.push(index);
  });
  const needle = clean(quote).replace(/^[."']+|[."'…]+$/g, "");
  const matches: Match[] = [];
  let start = needle ? page.indexOf(needle) : -1;
  while (start >= 0) {
    const end = start + needle.length;
    for (const index of new Set(owner.slice(start, end))) {
      const first = owner.indexOf(index);
      const length = owner.lastIndexOf(index) - first + 1;
      matches.push({
        index,
        from: Math.max(0, (start - first) / length),
        to: Math.min(1, (end - first) / length),
      });
    }
    start = all ? page.indexOf(needle, end) : -1;
  }
  return matches;
}
