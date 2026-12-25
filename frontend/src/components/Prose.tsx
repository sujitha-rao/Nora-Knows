/** Text from Nora or the member, with markers as buttons and phone numbers as links. */

import type { Citation } from "../lib/api";
import { isMemberServices, splitLine } from "../lib/text";

/** The start of a sentence or button about a citation, such as "Page 34". */
export const pageLabel = ({ page }: Citation) => (page ? `Page ${page}` : "Cover");

interface Props {
  text: string;
  citations?: Citation[];
  /** The citation that stands out on the page now. */
  active?: number;
  onOpen?: (index: number) => void;
  /** The words came from a letter, which could be a scam, so its phone numbers can't be tapped. */
  fromLetter?: boolean;
  /** The words came from an uploaded PDF, which nobody has checked, so no number in it can be tapped. */
  fromPdf?: boolean;
}

/** Punctuation right after a marker, which must stay on the marker's line. */
const TAIL = /^[.,;:!?)]+/;

/** A line of text, with its markers as buttons and its phone numbers as links. */
function Line({ text, citations = [], active, onOpen, fromLetter, fromPdf }: Props) {
  const parts = splitLine(text);
  /** Is this part a marker with a citation behind it? */
  const isMarker = (i: number) => parts[i]?.kind === "marker" && !!citations[Number(parts[i].text.slice(1, -1)) - 1];
  return parts.map((part, i) => {
    if (part.kind === "phone") {
      if (fromPdf) return part.text;
      if (fromLetter && !isMemberServices(part.text)) return part.text;
      return (
        <a key={i} href={`tel:+1${part.text.replace(/\D/g, "").slice(-10)}`}>
          {part.text}
        </a>
      );
    }
    const n = part.kind === "marker" ? Number(part.text.slice(1, -1)) : 0;
    const cited = citations[n - 1];
    // The marker before this has already taken any punctuation at the start.
    if (!cited) return isMarker(i - 1) ? part.text.replace(TAIL, "") : part.text;
    const next = parts[i + 1];
    const tail = next && next.kind !== "phone" && !isMarker(i + 1) ? (TAIL.exec(next.text)?.[0] ?? "") : "";
    // A screen reader hears the quote here, because it is not repeated below on a wide screen.
    const about = `${pageLabel(cited)}${cited.from_chart ? ", read from a picture" : ""}: "${cited.quote}"`;
    return (
      <span key={i} className="cited">
        <button className="marker" aria-current={active === n - 1 || undefined} aria-label={`Source ${n}. ${about}`} title={about} onClick={() => onOpen?.(n - 1)}>
          {n}
        </button>
        {tail}
      </span>
    );
  });
}

/** Plain paragraphs and "- " lists only, so nothing a model writes can become HTML. */
export function Prose({ text, ...line }: Props) {
  const blocks: { list: boolean; lines: string[] }[] = [];
  for (const row of text.split("\n").map((l) => l.trim()).filter(Boolean)) {
    const list = /^[-•] /.test(row);
    const last = blocks.at(-1);
    if (list && last?.list) last.lines.push(row.slice(2));
    else blocks.push({ list, lines: [list ? row.slice(2) : row] });
  }
  return blocks.map((b, i) =>
    b.list ? (
      <ul key={i}>
        {b.lines.map((l, j) => (
          <li key={j}>
            <Line text={l} {...line} />
          </li>
        ))}
      </ul>
    ) : (
      <p key={i}>
        <Line text={b.lines[0]!} {...line} />
      </p>
    ),
  );
}
