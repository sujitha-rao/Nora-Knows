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

/** A line of text, with its markers as buttons and its phone numbers as links. */
function Line({ text, citations = [], active, onOpen, fromLetter, fromPdf }: Props) {
  return splitLine(text).map((part, i) => {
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
    if (!cited) return part.text;
    // A screen reader hears the quote here, because it is not repeated below on a wide screen.
    const about = `${pageLabel(cited)}${cited.from_chart ? ", read from a picture" : ""}: "${cited.quote}"`;
    return (
      <button key={i} className="marker" aria-current={active === n - 1 || undefined} aria-label={`Source ${n}. ${about}`} title={about} onClick={() => onOpen?.(n - 1)}>
        {n}
      </button>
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
