/** Find a quoted passage among the pieces of text PDF.js reports for a page. */

const clean = (text: string) =>
  text
    .normalize("NFKC")
    .replace(/[‐‑‒–—−]/g, "-")
    .replace(/[‘’]/g, "'")
    .replace(/[“”]/g, '"')
    .replace(/[\s•●®™]/g, "")
    .toLowerCase();

export interface Match {
  index: number;
  /** Where the quote starts and ends within the piece, from 0 to 1. */
  from: number;
  to: number;
}

/** The pieces that hold the quote. Spacing and line breaks are ignored. */
export function findPieces(pieces: string[], quote: string): Match[] {
  const owner: number[] = [];
  let page = "";
  pieces.forEach((piece, index) => {
    const text = clean(piece);
    page += text;
    for (let i = 0; i < text.length; i++) owner.push(index);
  });
  const needle = clean(quote).replace(/^[."']+|[."'…]+$/g, "");
  const start = needle ? page.indexOf(needle) : -1;
  if (start < 0) return [];
  const matches: Match[] = [];
  for (const index of new Set(owner.slice(start, start + needle.length))) {
    const first = owner.indexOf(index);
    const length = owner.lastIndexOf(index) - first + 1;
    matches.push({
      index,
      from: Math.max(0, (start - first) / length),
      to: Math.min(1, (start + needle.length - first) / length),
    });
  }
  return matches;
}
