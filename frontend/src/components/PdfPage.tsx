/** One page of the handbook: its picture, the selectable words over it, and any highlights. */

import * as pdfjs from "pdfjs-dist";
import { Picture as PictureButton } from "./Picture";
import { memo, useEffect, useRef, useState, type CSSProperties, type MouseEvent, type ReactNode } from "react";
import type { Box, Citation, Passage, Picture } from "../lib/api";
import { findPieces, findWords } from "../lib/highlight";
import { sentenceAt, type Piece } from "../lib/selection";

/** Where to open the handbook, and what to mark there. */
export interface PageTarget {
  pdfPage: number;
  /** A single quote, such as the rule behind a due date. */
  quote?: string;
  /** Every quote of an answer, on whatever pages they are. */
  cited?: Citation[];
  /** Which of `cited` was asked for. It stands out from the others. */
  active?: number;
  /** A word search marks every place its word appears on the page. */
  word?: string;
  /** Change the marks but leave the page where it is, for someone who is reading it. */
  stay?: boolean;
  /** The message these marks belong to. */
  from?: number;
}

/** Something to mark on one page. */
export interface Highlight {
  text: string;
  /** Mark every place these words appear, not just the first. */
  everywhere?: boolean;
  /** The number beside it, matching the marker in the answer. */
  number?: number;
  active?: boolean;
  /** Rows of a chart, lines of a scan, or a whole picture. None has words to find. */
  boxes?: Box[];
  /** Draw a line around it instead of coloring it in, so a whole picture stays readable. */
  outline?: boolean;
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

/** A mark that belongs to a highlight. */
interface NumberedMark extends Box {
  active: boolean;
  outline: boolean;
  /** Only on the first mark of its highlight. */
  number?: string;
}

/** Two quotes can come from the same row of a chart. Draw it once, with both numbers. */
function mergeSame(marks: NumberedMark[]): NumberedMark[] {
  const kept: NumberedMark[] = [];
  for (const mark of marks) {
    const same = kept.find((k) => k.top === mark.top && k.left === mark.left && k.width === mark.width);
    if (!same) kept.push(mark);
    else {
      same.active ||= mark.active;
      same.number = [same.number, mark.number].filter(Boolean).join(", ") || undefined;
    }
  }
  return kept;
}

/** Turn a mark into the CSS that positions it. */
export const place = (m: Box): CSSProperties => ({
  left: `${m.left}%`,
  top: `${m.top}%`,
  width: `${m.width}%`,
  height: `${m.height}%`,
});

/** Pages are drawn at twice their size so text stays sharp on high-resolution screens. */
const DRAW_SCALE = 2;
/** The dots across a page in the maximized pane, where the same print is shown larger. */
const LARGE_DOTS = 2200;
/** The most dots for each point of the page, so a very narrow page doesn't use too much memory. */
const LARGEST_SCALE = 4;
/** How finely to draw a page. A page that is already wide needs no more than usual. */
const drawScale = (width: number, large: boolean) =>
  large ? Math.max(DRAW_SCALE, Math.min(LARGEST_SCALE, LARGE_DOTS / width)) : DRAW_SCALE;
/** The highlighter moves down the page, line after line. A long list of marks doesn't take any longer. */
const LINE_MS = 90;
const LAST_LINE_MS = 540;
/** When a mark starts to be drawn. */
const drawnAfter = (line: number): CSSProperties => ({ animationDelay: `${100 + Math.min(line * LINE_MS, LAST_LINE_MS)}ms` });
/** How long marks take to fade once they are cleared. The same as in the style sheet. */
const FADE_MS = 250;

interface Props {
  page: PageInfo;
  /** What to mark on this page. The same list must be passed until it changes. */
  highlights?: Highlight[];
  /** This page was asked for, so report where its mark is. A new object asks again. */
  target?: PageTarget;
  /** Width on screen divided by width in PDF points. */
  scale: number;
  /** The pane fills the window, so draw the page with more detail. */
  large: boolean;
  busy: boolean;
  /** The page belongs to an uploaded PDF, not the handbook. */
  upload: boolean;
  /** Called with how far down the page the quote sits, from 0 to 1. */
  onFound: (pdfPage: number, at: number) => void;
  /** Called after a click has selected a whole sentence. */
  onPick: () => void;
  onExplain: (passage: Passage, question?: string) => void;
  /** The pictures on this page. The same list must be passed until it changes. */
  pictures?: Picture[];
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
    // A busy browser reports several changes together. Only the last one is still true.
    const watcher = new IntersectionObserver((entries) => setNear(entries.at(-1)!.isIntersecting), {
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
function PageContent(props: Omit<Props, "scale" | "children">) {
  const { page, highlights, target, busy, large, upload, pictures, onFound, onPick, onExplain } = props;
  const canvas = useRef<HTMLCanvasElement>(null);
  const layer = useRef<HTMLDivElement>(null);
  const spans = useRef<HTMLElement[]>([]); // one element per piece of text, in the same order
  const [pieces, setPieces] = useState<Piece[] | null>(null); // null until the text is loaded
  const [quoteMarks, setQuoteMarks] = useState<NumberedMark[]>([]);
  const cleared = !highlights?.length; // the marks still here are fading away

  // Draw the picture, and again with more or less detail when the pane is maximized or restored.
  useEffect(() => {
    const view = page.proxy.getViewport({ scale: drawScale(page.width, large) });
    const element = canvas.current!;
    element.width = view.width;
    element.height = view.height;
    const task = page.proxy.render({ canvasContext: element.getContext("2d")!, viewport: view });
    // Scrolling past cancels the drawing. That is expected, not an error.
    task.promise.catch((error) => {
      if (error?.name !== "RenderingCancelledException") console.warn("page_not_drawn", page.pdfPage);
    });
    return () => task.cancel();
  }, [page, large]);

  // Lay invisible text over the picture so it can be selected and read aloud.
  useEffect(() => {
    let stale = false;
    const base = page.proxy.getViewport({ scale: 1 });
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
    return () => void (stale = true);
  }, [page]);

  // Mark what an answer quoted, and report where it is so the handbook can scroll there.
  useEffect(() => {
    if (!pieces) return setQuoteMarks([]);
    if (!highlights?.length) {
      const timer = setTimeout(() => setQuoteMarks([]), FADE_MS);
      return () => clearTimeout(timer);
    }
    const box = layer.current!.getBoundingClientRect();
    const words = pieces.map((p) => p.str);

    /** The boxes around some words, measured by the browser because letters differ in width. */
    const measure = ({ text, everywhere }: Highlight): Box[] =>
      (everywhere ? findWords : findPieces)(words, text).flatMap(({ index, start, end }) => {
        const node = spans.current[index]?.firstChild;
        if (!node) return [];
        const range = document.createRange();
        range.setStart(node, start);
        range.setEnd(node, end);
        const found = range.getBoundingClientRect();
        if (found.width < 1) return [];
        return {
          left: ((found.left - box.left) / box.width) * 100,
          top: ((found.top - box.top) / box.height) * 100,
          width: (found.width / box.width) * 100,
          height: (found.height / box.height) * 100,
        };
      });

    const marks = highlights.flatMap((h) =>
      (h.boxes?.length ? h.boxes : measure(h)).map(({ left, top, width, height }, i) => ({
        left, top, width, height,
        active: !!h.active,
        outline: !!h.outline,
        number: i || !h.number ? undefined : String(h.number),
      })),
    );
    setQuoteMarks(mergeSame(marks));
    const first = marks.find((m) => m.active) ?? marks[0];
    if (target && first) onFound(page.pdfPage, first.top / 100);
  }, [highlights, target, pieces, page, onFound]);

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
        <span
          key={i}
          className={["mark", m.active && "active", m.outline && "outline", cleared && "cleared"].filter(Boolean).join(" ")}
          style={{ ...place(m), ...drawnAfter(i) }}
        />
      ))}
      {quoteMarks.map(
        (m, i) =>
          m.number &&
          !cleared && (
            <span
              key={i}
              className={m.active ? "mark-number active" : "mark-number"}
              style={{ left: `${m.left}%`, top: `${m.top}%`, ...drawnAfter(i) }}
              aria-hidden="true"
            >
              {m.number}
            </span>
          ),
      )}
      <div ref={layer} className="text-layer" onClick={pickSentence} />
      {pictures?.map((picture) => (
        <PictureButton
          key={picture.title}
          picture={picture}
          page={page}
          busy={busy}
          onAsk={() =>
            onExplain({ page: page.printed, text: `The picture "${picture.title}" on this page.` }, "What does this picture show?")
          }
        />
      ))}
      {/* Two handbook pages are pictures of charts, and a PDF can hold scans. Neither has words to select. */}
      {isPicture && (
        <button
          className="explain-chart"
          disabled={busy}
          onClick={() => onExplain({ page: page.printed, text: upload ? "Everything on this page." : "The whole chart on this page." })}
        >
          {upload ? "Explain this page" : "Explain this chart"}
        </button>
      )}
    </>
  );
}
