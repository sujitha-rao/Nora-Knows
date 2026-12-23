/** Work out which sentence was clicked, from the pieces of text PDF.js reports for a page. */

/** A run of text and where it sits on the page. */
export interface Piece {
  str: string;
  /** Left edge, width, baseline (counted from the page's foot) and letter height, in PDF points. */
  x: number;
  width: number;
  y: number;
  height: number;
}

/** A character: which piece it is in, and how far along. */
export interface Spot {
  index: number;
  offset: number;
}

const BULLET = /^\s*[•●▪-]\s*$/;
/** How much room a line may leave unused and still run on to the next. */
const RAGGED_EDGE = 36;
const ENDS = /[.?!]["”’)]?(?=\s|$)/g;

/** Do two pieces sit on one line? */
const sameLine = (a: Piece, b: Piece) => Math.abs(a.y - b.y) < 3;
/** The right edge of a piece. */
const right = (p: Piece) => p.x + p.width;

/** Where the line, or the table cell, that holds piece `i` begins. */
function lineStart(all: Piece[], i: number): number {
  while (
    i > 0 &&
    sameLine(all[i - 1]!, all[i]!) &&
    !BULLET.test(all[i - 1]!.str) &&
    all[i]!.x - right(all[i - 1]!) < all[i]!.height * 1.5
  ) {
    i--;
  }
  return all[i]!.x;
}

/** The line stopped early: the next word would have fitted before the next cell or the margin. */
function stoppedEarly(all: Piece[], previous: Piece, next: Piece): boolean {
  const beside = all.filter((p) => Math.abs(p.y - previous.y) < 10 && p.x > right(previous) + previous.height);
  const limit = Math.min(Math.max(...all.map(right)), ...beside.map((p) => p.x));
  const word = next.str.trimStart().split(/\s/)[0]!;
  return right(previous) + (next.width * word.length) / next.str.length + RAGGED_EDGE < limit;
}

/** A new paragraph, heading, list item or table cell starts at piece `i`. */
function startsBlock(all: Piece[], i: number): boolean {
  const previous = all[i - 1]!;
  const next = all[i]!;
  if (BULLET.test(next.str) || BULLET.test(previous.str)) return true;
  if (/^\s*[•●▪]/.test(next.str)) return true;
  if (Math.abs(previous.height - next.height) > 1) return true;
  if (sameLine(previous, next)) return next.x - right(previous) > next.height * 1.5;
  if (Math.abs(previous.y - next.y) > Math.max(previous.height, next.height) * 1.75) return true;
  if (Math.abs(lineStart(all, i - 1) - next.x) > 30) return true;
  return stoppedEarly(all, previous, next);
}

/** The start and end of the sentence, list item or heading around a spot. */
export function sentenceAt(pieces: Piece[], spot: Spot): { start: Spot; end: Spot } | null {
  // Blank pieces hold only spacing and have no useful height.
  const real = pieces.map((p, index) => ({ ...p, index })).filter((p) => p.str.trim());
  const at = real.findIndex((p) => p.index === spot.index);
  if (at < 0 || BULLET.test(real[at]!.str)) return null;

  // Widen from the clicked piece to the paragraph, list item or cell around it.
  let first = at;
  while (first > 0 && !startsBlock(real, first)) first--;
  let last = at;
  while (last < real.length - 1 && !startsBlock(real, last + 1)) last++;

  const block = real.slice(first, last + 1);
  const starts: number[] = [];
  let text = "";
  for (const piece of block) {
    starts.push(text.length);
    text += `${piece.str} `;
  }
  const clicked = starts[at - first]! + Math.min(spot.offset, real[at]!.str.length - 1);

  // Then narrow that down to the sentence that was clicked.
  let from = 0;
  let to = text.trimEnd().length;
  for (const match of text.matchAll(ENDS)) {
    const end = match.index + match[0].length;
    // "P. L." and "W. Washington" are initials, not sentence ends.
    if (/(^|[\s.])[A-Z]\.$/.test(text.slice(0, match.index + 1))) continue;
    if (end <= clicked) from = end;
    else {
      to = end;
      break;
    }
  }
  while (/[\s•●▪]/.test(text[from] ?? "") && from < to) from++;

  /** Turn a position in the joined text back into a piece and an offset. */
  const locate = (position: number): Spot => {
    let i = block.length - 1;
    while (i > 0 && starts[i]! > position) i--;
    return { index: block[i]!.index, offset: Math.min(position - starts[i]!, block[i]!.str.length) };
  };
  const end = locate(to - 1);
  return { start: locate(from), end: { index: end.index, offset: end.offset + 1 } };
}

/** Clean up selected text: no bullets, line breaks or doubled spaces. */
export const tidy = (text: string) =>
  text
    .replace(/[•●▪]/g, " ")
    .replace(/\s+/g, " ")
    .replace(/ ([,.;:!?])/g, "$1")
    .trim();
