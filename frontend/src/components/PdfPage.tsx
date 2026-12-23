/** One page of the handbook: its picture, the selectable words over it, and any highlights. */

import * as pdfjs from "pdfjs-dist";
import { memo, useEffect, useRef, useState, type CSSProperties, type MouseEvent, type ReactNode } from "react";
import type { Passage } from "../lib/api";
import { findPieces } from "../lib/highlight";
import { sentenceAt, type Piece } from "../lib/selection";

/** Where to open the handbook, and the quote to mark there, if any. */
export interface PageTarget {
  pdfPage: number;
  quote?: string;
  /** Mark every place the quote appears on the page, for a word search. */
  all?: boolean;
}

/** A page's size is known before it is drawn, so the scroll bar never jumps. */
export interface PageInfo {
  pdfPage: number;
  /** The number printed on the page, or null on the two covers. */
  printed: number | null;
  width: number;
  height: number;
  proxy: pdfjs.PDFPageProxy;
}

/** A box on the page, in percent of its size, so it stays put when the page is resized. */
export interface Mark {
  left: number;
  top: number;
  width: number;
  height: number;
}

/** Turn a mark into the CSS that positions it. */
export const place = (m: Mark): CSSProperties => ({
  left: `${m.left}%`,
  top: `${m.top}%`,
  width: `${m.width}%`,
  height: `${m.height}%`,
});

/** Pages are drawn at twice their size so text stays sharp on high-resolution screens. */
const DRAW_SCALE = 2;

interface Props {
  page: PageInfo;
  /** Set only on the page that should show a quote. */
  target?: PageTarget;
  /** Width on screen divided by width in PDF points. */
  scale: number;
  busy: boolean;
  /** Called with how far down the page the quote sits, from 0 to 1. */
  onFound: (pdfPage: number, at: number) => void;
  /** Called after a click has selected a whole sentence. */
  onPick: () => void;
  onExplain: (passage: Passage) => void;
  /** The member's own highlight and its menu. */
  children?: ReactNode;
}

/** The sheet of paper. Its contents exist only while it is near the visible part of the handbook. */
export const PdfPage = memo(function PdfPage({ page, scale, children, ...rest }: Props) {
  const sheet = useRef<HTMLDivElement>(null);
  const [near, setNear] = useState(false);

  // Drawing all 63 pages at once would use hundreds of megabytes, so draw only those close by.
  useEffect(() => {
    const element = sheet.current!;
    const watcher = new IntersectionObserver(([entry]) => setNear(entry!.isIntersecting), {
      root: element.closest(".desk"),
      rootMargin: "100% 0px",
    });
    watcher.observe(element);
    return () => watcher.disconnect();
  }, []);

  const style = { aspectRatio: `${page.width} / ${page.height}`, "--scale-factor": scale } as CSSProperties;
  return (
    <div ref={sheet} className="sheet" data-page={page.pdfPage} style={style}>
      {near && <PageContent page={page} {...rest} />}
      {children}
    </div>
  );
});

/** Draws the page and its words. Unmounting frees the memory they use. */
function PageContent({ page, target, busy, onFound, onPick, onExplain }: Omit<Props, "scale" | "children">) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const layer = useRef<HTMLDivElement>(null);
  const spans = useRef<HTMLElement[]>([]); // one element per piece of text, in the same order
  const [pieces, setPieces] = useState<Piece[] | null>(null); // null until the text is loaded
  const [quoteMarks, setQuoteMarks] = useState<Mark[]>([]);

  // Draw the picture, then lay invisible text over it so it can be selected and read aloud.
  useEffect(() => {
    let stale = false;
    const base = page.proxy.getViewport({ scale: 1 });
    const view = page.proxy.getViewport({ scale: DRAW_SCALE });
    const element = canvas.current!;
    element.width = view.width;
    element.height = view.height;
    const task = page.proxy.render({ canvasContext: element.getContext("2d")!, viewport: view });
    // Scrolling past cancels the drawing. That is expected, not an error.
    task.promise.catch((error) => {
      if (error?.name !== "RenderingCancelledException") console.warn("page_not_drawn", page.pdfPage);
    });

    (async () => {
      const content = await page.proxy.getTextContent();
      if (stale) return;
      const holder = layer.current!;
      holder.replaceChildren();
      const text = new pdfjs.TextLayer({ textContentSource: content, container: holder, viewport: base });
      await text.render();
      if (stale) return;
      spans.current = text.textDivs;
      // An empty block that stops a drag past the last word from selecting the whole page.
      const stopper = document.createElement("div");
      stopper.className = "end-of-content";
      holder.append(stopper);
      setPieces(
        content.items
          .filter((i) => "str" in i)
          .map((i) => ({
            str: i.str,
            x: i.transform[4],
            y: i.transform[5],
            width: i.width,
            height: Math.abs(i.transform[3]),
          })),
      );
    })().catch(() => {
      if (!stale) console.warn("page_text_not_loaded", page.pdfPage);
    });
    return () => {
      stale = true;
      task.cancel();
    };
  }, [page]);

  // Mark the quote an answer pointed to, and report where it is so the handbook can scroll there.
  useEffect(() => {
    if (!pieces || !target?.quote) return setQuoteMarks([]);
    const box = layer.current!.getBoundingClientRect();
    const marks = findPieces(pieces.map((p) => p.str), target.quote, target.all).flatMap(({ index, start, end }) => {
      const text = spans.current[index]?.firstChild;
      if (!text) return [];
      // Letters differ in width, so ask the browser where these ones are instead of estimating.
      const range = document.createRange();
      range.setStart(text, start);
      range.setEnd(text, end);
      const words = range.getBoundingClientRect();
      if (words.width < 1) return [];
      return {
        left: ((words.left - box.left) / box.width) * 100,
        top: ((words.top - box.top) / box.height) * 100,
        width: (words.width / box.width) * 100,
        height: (words.height / box.height) * 100,
      };
    });
    setQuoteMarks(marks);
    if (marks.length) onFound(page.pdfPage, marks[0]!.top / 100);
  }, [target, pieces, page, onFound]);

  /** A plain click selects the whole sentence, list item or heading. */
  function pickSentence(event: MouseEvent) {
    const selection = getSelection();
    // Leave a drag or a double click alone: the member chose those words themselves.
    if (!pieces || !selection?.isCollapsed || event.detail > 1) return;
    const index = spans.current.indexOf(event.target as HTMLElement);
    if (index < 0) return;
    const offset = selection.anchorNode?.parentNode === event.target ? selection.anchorOffset : 0;
    const found = sentenceAt(pieces, { index, offset });
    const from = found && spans.current[found.start.index]?.firstChild;
    const to = found && spans.current[found.end.index]?.firstChild;
    if (!from || !to) return;
    selection.setBaseAndExtent(from, found.start.offset, to, found.end.offset);
    onPick();
  }

  const isPicture = pieces !== null && pieces.map((p) => p.str).join("").trim().length < 10;
  return (
    <>
      <canvas ref={canvas} aria-hidden="true" />
      {quoteMarks.map((m, i) => (
        <span key={i} className="mark" style={place(m)} />
      ))}
      <div ref={layer} className="text-layer" onClick={pickSentence} />
      {/* Two pages are pictures of charts, with no words to select. */}
      {isPicture && (
        <button
          className="explain-chart"
          disabled={busy}
          onClick={() => onExplain({ page: page.printed, text: "The whole chart on this page." })}
        >
          Explain this chart
        </button>
      )}
    </>
  );
}
