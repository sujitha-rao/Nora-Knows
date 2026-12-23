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
  /** The first character of the piece that belongs to the quote, and the one after the last. */
  start: number;
  end: number;
}

/**
 * The pieces that hold the quote. Spacing and line breaks are ignored.
 * `all` finds every place it appears, as a word search needs. Otherwise only the first counts.
 */
export function findPieces(pieces: string[], quote: string, all = false): Match[] {
  // Join the page into one string, remembering where each character came from.
  const source: { index: number; at: number }[] = [];
  let page = "";
  pieces.forEach((piece, index) => {
    for (let at = 0; at < piece.length; at++) {
      const text = clean(piece[at]!);
      page += text;
      for (let i = 0; i < text.length; i++) source.push({ index, at });
    }
  });
  const needle = clean(quote).replace(/^[."']+|[."'…]+$/g, "");
  const matches: Match[] = [];
  let from = needle ? page.indexOf(needle) : -1;
  while (from >= 0) {
    const to = from + needle.length;
    let last: Match | undefined;
    for (const { index, at } of source.slice(from, to)) {
      if (last?.index === index) last.end = at + 1;
      else matches.push((last = { index, start: at, end: at + 1 }));
    }
    from = all ? page.indexOf(needle, to) : -1;
  }
  return matches;
}
