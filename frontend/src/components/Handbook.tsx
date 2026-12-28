/** The handbook as one long document: scroll through it, jump to a section, highlight and ask. */

import * as pdfjs from "pdfjs-dist";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { api, type Box, type Passage, type Picture, type Section } from "../lib/api";
import type { OpenPdf } from "../lib/pdf";
import { tidy } from "../lib/selection";
import { FindBar } from "./FindBar";
import { Icon } from "./Icon";
import { PdfPage, place, type Highlight, type PageInfo, type PageTarget } from "./PdfPage";

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl;

const COVERS = 2; // printed page 1 is the third page of the PDF
const MAX_PASSAGE = 2000; // the server refuses longer highlights
const PAGE_TOP = 0.2; // a heading this close to the top is shown with the whole page

/** A spot in the document. `at` runs from 0 at the top of the page to 1 at its foot. */
interface Spot {
  pdfPage: number;
  at: number;
  /** Put the spot in the middle of the view instead of at the top. */
  centred: boolean;
}

/** An opened document, and how to let go of it. */
interface Opened {
  pages: Promise<PageInfo[]>;
  close: () => void;
}
let handbook: Opened | undefined;
const uploaded = new Map<Blob, Opened>(); // by file, so going back to a chat doesn't open it again

/** Open a PDF and measure every page. The first `covers` pages have no number of their own. */
function openPages(source: () => Promise<{ url: string } | { data: ArrayBuffer }>, covers: number): Opened {
  let task: pdfjs.PDFDocumentLoadingTask | undefined;
  const pages = (async () => {
    task = pdfjs.getDocument({ ...(await source()), isEvalSupported: false });
    const pdf = await task.promise;
    const numbers = Array.from({ length: pdf.numPages }, (_, i) => i + 1);
    const proxies = await Promise.all(numbers.map((n) => pdf.getPage(n)));
    return proxies.map((proxy, i) => {
      const { width, height } = proxy.getViewport({ scale: 1 });
      return { pdfPage: i + 1, printed: i + 1 > covers ? i + 1 - covers : null, width, height, proxy };
    });
  })();
  return { pages, close: () => void task?.destroy() };
}

/** The pages of the handbook, or of an uploaded PDF, opened once. A failure can be tried again. */
function loadPages(file?: Blob): Promise<PageInfo[]> {
  if (!file) {
    handbook ??= openPages(async () => ({ url: "/api/handbook.pdf" }), COVERS);
    return handbook.pages.catch((error) => {
      handbook = undefined;
      throw error;
    });
  }
  // The file never left this browser's memory, so it is drawn from there.
  const opened = uploaded.get(file) ?? openPages(async () => ({ data: await file.arrayBuffer() }), 0);
  uploaded.set(file, opened);
  return opened.pages.catch((error) => {
    uploaded.delete(file);
    throw error;
  });
}
/** Let go of an uploaded PDF whose chat was deleted. */
export function closePdf(file: Blob): void {
  uploaded.get(file)?.close();
  uploaded.delete(file);
}

/** The index of the last section that starts at or before a spot, or -1 on the covers. */
const sectionAt = (sections: Section[], pdfPage: number, at: number) =>
  sections.findLastIndex((s) => s.pdf_page < pdfPage || (s.pdf_page === pdfPage && s.top <= at));

/** What to mark on each page. An answer can quote several pages, so mark them all at once. */
function highlightsOf({ pdfPage, quote, word, cited, active }: PageTarget): Map<number, Highlight[]> {
  if (word) return new Map([[pdfPage, [{ text: word, everywhere: true }]]]);
  if (quote) return new Map([[pdfPage, [{ text: quote }]]]);
  const pages = new Map<number, Highlight[]>();
  cited?.forEach((c, i) => {
    const boxes = c.picture ? [c.picture] : c.boxes?.length ? c.boxes : c.rows;
    const mark = { text: c.quote, boxes, outline: !!c.picture, number: i + 1, active: i === active };
    pages.set(c.pdf_page, [...(pages.get(c.pdf_page) ?? []), mark]);
  });
  return pages;
}

const TIP_USED = "nora-tip-used"; // set in this tab once someone has asked from the page. Nothing goes on the device

/** Has someone here already asked from the page? Then the tip above it has done its job. */
function tipUsed(): boolean {
  try {
    return sessionStorage.getItem(TIP_USED) !== null;
  } catch {
    return false; // the browser blocks storage, so the tip is shown again next time
  }
}

/** Remember that the tip was used. It is a yes and nothing else: not who, when or what. */
function rememberTip() {
  try {
    sessionStorage.setItem(TIP_USED, "yes");
  } catch {
    // The tip still goes away until the page is reloaded.
  }
}

/** Slide a page in from the side it lies on, so a jump feels like leafing there. Nothing waits for it. */
function slideIn(sheet: Element | null | undefined, down: boolean) {
  if (!sheet || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  sheet.animate([{ opacity: 0.3, transform: `translateY(${down ? 56 : -56}px)` }, {}], {
    duration: 380,
    easing: "cubic-bezier(0.2, 0.8, 0.2, 1)",
  });
}

interface Props {
  /** The uploaded PDF to show. Without one, it is the handbook. */
  pdf?: OpenPdf;
  /** The page to open. A new object reopens it, even for the same page. */
  target: PageTarget;
  passage: Passage | null;
  busy: boolean;
  /** The pane fills the window. */
  large: boolean;
  /** Maximize the pane, or bring the conversation back beside it. */
  onResize: () => void;
  onHighlight: (passage: Passage | null) => void;
  /** Take every highlight off the page. */
  onClear: () => void;
  /** Ask about some words or a picture. The question is "What does this mean for me?" unless given. */
  onExplain: (passage: Passage, question?: string) => void;
  onAskOwn: () => void;
  onSummarize: (section: Passage) => void;
  /** The language chosen for answers. Empty when it is English or automatic. */
  translateTo: string;
  onTranslate: (passage: Passage) => void;
}

/** The handbook pane. The app owns the highlighted words; this owns where they are drawn. */
export function Handbook(props: Props) {
  const { pdf, target, passage, busy, large, onResize, onHighlight, onClear } = props;
  const { onAskOwn, onSummarize, translateTo, onTranslate } = props;
  const covers = pdf ? 0 : COVERS;
  const file = pdf?.file;
  const desk = useRef<HTMLDivElement>(null); // the part that scrolls
  const spot = useRef<Spot>({ pdfPage: 1, at: 0, centred: false }); // where the member is reading
  const jumpedTo = useRef(NaN); // scroll position left by our own last jump
  const fitted = useRef(0); // the page width that scroll positions were last worked out for
  const pressed = useRef(false); // a mouse button or finger is down on the text
  const [pages, setPages] = useState<PageInfo[]>([]);
  const [sections, setSections] = useState<Section[]>([]);
  const listed = useRef(sections); // for callbacks that must not change when the list arrives
  listed.current = sections;
  const [pictures, setPictures] = useState<Map<number, Picture[]>>(new Map()); // by page of the PDF
  const [failed, setFailed] = useState(false);
  const [sheetWidth, setSheetWidth] = useState(0);
  const [pageNow, setPageNow] = useState(1);
  const [sectionNow, setSectionNow] = useState(-1);
  const [found, setFound] = useState<PageTarget | null>(null); // a search result, until a new target
  const [picked, setPicked] = useState<{ pdfPage: number; marks: Box[] } | null>(null);
  const tip = useRef<HTMLParagraphElement>(null);
  const tipSpace = useRef(0); // the height the tip leaves behind when it goes
  const [showTip, setShowTip] = useState(() => !tipUsed());

  /** The member asked from the page, so the tip isn't needed any more. */
  const dropTip = useCallback(() => {
    if (!tip.current) return;
    tipSpace.current = tip.current.offsetHeight;
    rememberTip();
    setShowTip(false);
  }, []);

  // The pages move up into the tip's place. Scroll by as much, so the words just clicked stay put.
  useLayoutEffect(() => {
    if (!showTip && desk.current) desk.current.scrollTop -= tipSpace.current;
    tipSpace.current = 0;
  }, [showTip]);

  /** Ask about some words or a picture on the page. */
  const explain = useCallback<Props["onExplain"]>((about, question) => {
    dropTip();
    props.onExplain(about, question);
  }, [dropTip, props.onExplain]);

  useEffect(() => {
    let left = false; // the pane may show something else by the time a PDF is open
    loadPages(file).then((all) => left || setPages(all), () => left || setFailed(true));
    if (pdf) {
      setSections(pdf.sections);
      return () => void (left = true);
    }
    // Without the list the handbook still scrolls, so a failure here is not worth a warning.
    api.sections().then(setSections, () => setSections([]));
    // Without these the pictures are still on the page, but can't be clicked.
    api.pictures().then((all) => {
      const numbers = new Set(all.map((p) => p.pdf_page));
      setPictures(new Map([...numbers].map((n) => [n, all.filter((p) => p.pdf_page === n)])));
    }, () => undefined);
    return () => void (left = true);
    // The app gives each document a pane of its own, so this never changes.
  }, [file]);

  /** Scroll to a spot. While the handbook is hidden it is remembered and used when it appears. */
  const reveal = useCallback((next: Spot) => {
    spot.current = next;
    const view = desk.current;
    const sheet = view?.querySelector<HTMLElement>(`[data-page="${next.pdfPage}"]`);
    if (!view?.clientHeight || !sheet) return;
    const inside = next.centred || next.at >= PAGE_TOP ? next.at * sheet.offsetHeight : 0;
    view.scrollTop = sheet.offsetTop + inside - (next.centred ? view.clientHeight / 2 : 12);
    jumpedTo.current = view.scrollTop;
    setPageNow(next.pdfPage);
  }, []);

  // An answer, a citation or a due date asked for a page. A layout effect runs before the page looks
  // for its quote, which then has the last word on where to scroll.
  useLayoutEffect(() => {
    setFound(null);
    if (target.stay) return; // only the marks change
    const from = spot.current.pdfPage;
    reveal({ pdfPage: target.pdfPage, at: 0, centred: false });
    setSectionNow(sectionAt(listed.current, target.pdfPage, PAGE_TOP));
    if (from !== target.pdfPage) {
      slideIn(desk.current?.querySelector(`[data-page="${target.pdfPage}"]`), target.pdfPage > from);
    }
  }, [target, reveal]);

  // The PDF has just loaded. Go to the last spot asked for, which may be a section picked meanwhile.
  useEffect(() => {
    if (pages.length) reveal(spot.current);
  }, [pages, reveal]);

  /** Go to a page that has the word being searched for. Its marks then centre the view. */
  function showFound(next: PageTarget) {
    setFound(next);
    reveal({ pdfPage: next.pdfPage, at: 0, centred: false });
    setSectionNow(sectionAt(sections, next.pdfPage, PAGE_TOP));
  }

  /** The quote's page has loaded and says where the quote is, so move it into the middle. */
  const showQuote = useCallback(
    (pdfPage: number, at: number) => {
      reveal({ pdfPage, at, centred: true });
      // A heading and its first mark can differ by a hair, so allow a little.
      setSectionNow(sectionAt(listed.current, pdfPage, at + 0.02));
    },
    [reveal],
  );

  // Fit the pages to the pane, and keep the reading position when its width changes.
  useEffect(() => {
    const view = desk.current;
    if (!view || !pages.length) return;
    fitted.current = 0;
    const watcher = new ResizeObserver(() => {
      const now = view.querySelector<HTMLElement>("[data-page]")?.offsetWidth ?? 0;
      if (now === fitted.current) return;
      fitted.current = now;
      if (!now) return; // hidden, as on a phone while the conversation is open
      setSheetWidth(now);
      reveal(spot.current);
    });
    watcher.observe(view);
    return () => watcher.disconnect();
  }, [pages, reveal]);

  /** Follow the member as they scroll, using whatever is in the middle of the view. */
  function follow() {
    const view = desk.current!;
    if (!view.clientHeight || Math.abs(view.scrollTop - jumpedTo.current) < 2) return;
    const sheets = [...view.querySelectorAll<HTMLElement>("[data-page]")];
    // The pane was just resized. The old scroll position means nothing until the pages are refitted.
    if (sheets[0]?.offsetWidth !== fitted.current) return;
    jumpedTo.current = NaN;
    const middle = view.scrollTop + view.clientHeight / 2;
    const sheet = sheets.findLast((s) => s.offsetTop <= middle) ?? sheets[0];
    if (!sheet) return;
    const pdfPage = Number(sheet.dataset.page);
    const at = (middle - sheet.offsetTop) / sheet.offsetHeight;
    spot.current = { pdfPage, at, centred: true };
    setPageNow(pdfPage);
    setSectionNow(sectionAt(sections, pdfPage, at));
  }

  /**
   * Turn the browser's selection into a highlight that stays while the member types. `keep` leaves
   * the selection too, so someone using the keyboard can go on extending it.
   */
  const capture = useCallback((keep = false) => {
    const selection = getSelection();
    if (!selection?.rangeCount || selection.isCollapsed) return;
    let range = selection.getRangeAt(0);
    const start = range.startContainer;
    const layer = (start instanceof Element ? start : start.parentElement)?.closest(".text-layer");
    const sheet = layer?.closest<HTMLElement>("[data-page]");
    if (!layer || !sheet || !desk.current?.contains(layer)) return;
    if (!layer.contains(range.endContainer)) {
      // The drag ran onto the next page. A highlight has one page number, so stop at this page's foot.
      selection.setBaseAndExtent(start, range.startOffset, layer, layer.childNodes.length);
      range = selection.getRangeAt(0);
    }
    const text = tidy(selection.toString()).slice(0, MAX_PASSAGE);
    if (text.length < 2) return;

    const box = sheet.getBoundingClientRect();
    const seen = new Set<string>();
    const marks = [...range.getClientRects()]
      // Skip line breaks, and the odd box that covers a large part of the page.
      .filter((r) => r.width > 1 && r.height > 1 && r.height < box.height / 8)
      .map((r) => ({
        left: ((r.left - box.left) / box.width) * 100,
        top: ((r.top - box.top) / box.height) * 100,
        width: (r.width / box.width) * 100,
        height: (r.height / box.height) * 100,
      }))
      // Browsers can report the same words twice, which would darken the highlight.
      .filter((m) => {
        const key = [m.left, m.top, m.width].map((n) => n.toFixed(1)).join();
        return !seen.has(key) && seen.add(key);
      });
    if (!marks.length) return;
    if (!keep) selection.removeAllRanges();
    const pdfPage = Number(sheet.dataset.page);
    setPicked({ pdfPage, marks });
    dropTip();
    onHighlight({ page: pdfPage > covers ? pdfPage - covers : null, text });
  }, [onHighlight, covers, dropTip]);

  /** A click has selected a sentence. The page is redrawn only when its props change, so keep this one. */
  const capturePick = useCallback(() => capture(), [capture]);

  // Notice when a selection is finished, by mouse, touch or keyboard.
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    /** Look at the selection after a pause, starting the pause again each time. */
    const later = (wait: number, keep = false) => {
      clearTimeout(timer);
      timer = setTimeout(() => capture(keep), wait);
    };
    /** A drag may be starting on the page's words. */
    const press = (event: PointerEvent) => {
      const layer = event.target instanceof Element && event.target.closest(".text-layer");
      if (!layer) return;
      pressed.current = true;
      layer.classList.add("selecting");
    };
    /** The drag has ended. */
    const release = () => {
      if (!pressed.current) return;
      pressed.current = false;
      document.querySelectorAll(".selecting").forEach((l) => l.classList.remove("selecting"));
      // Let a click or double click finish changing the selection first.
      later(10);
    };
    // A selection can also change with no button down: by keyboard, by a screen reader, or by the
    // drag handles on a touch screen. Wait for a pause, since each key press changes it a little.
    const changed = () => {
      if (!pressed.current) later(700, !matchMedia("(pointer: coarse)").matches);
    };
    addEventListener("pointerdown", press);
    addEventListener("pointerup", release);
    addEventListener("pointercancel", release);
    document.addEventListener("selectionchange", changed);
    return () => {
      clearTimeout(timer);
      removeEventListener("pointerdown", press);
      removeEventListener("pointerup", release);
      removeEventListener("pointercancel", release);
      document.removeEventListener("selectionchange", changed);
    };
  }, [capture]);

  /** Open the section chosen in the drop-down list. */
  function openSection(index: number) {
    const section = sections[index]!;
    reveal({ pdfPage: section.pdf_page, at: section.top, centred: false });
    setSectionNow(index);
  }

  /** Ask for a summary of the section in the list, including the smaller parts inside it. */
  function summarize() {
    const section = sections[sectionNow];
    if (!section) return;
    const next = sections.slice(sectionNow + 1).find((s) => s.level <= section.level);
    const last = next ? Math.max(section.printed_page, next.printed_page - (next.top < PAGE_TOP ? 1 : 0)) : pages.length - covers;
    onSummarize({
      page: section.printed_page,
      text: `The whole section "${section.title}", from page ${section.printed_page} to page ${last}.`,
    });
  }

  /** The member's highlight with its menu, for the page it is on. */
  function highlightOn(pdfPage: number) {
    // The conversation can clear the highlight too, so `passage` has the last word.
    if (!passage || picked?.pdfPage !== pdfPage) return undefined;
    const top = Math.min(...picked.marks.map((m) => m.top));
    const bottom = Math.max(...picked.marks.map((m) => m.top + m.height));
    const above = bottom > 85 && top > 12; // no room below, near the foot of the page
    return (
      <>
        {picked.marks.map((m, i) => (
          <span key={i} className="mark mine" style={place(m)} />
        ))}
        <div
          className="menu"
          role="group"
          aria-label="Highlighted words"
          style={above ? { bottom: `${100.5 - top}%` } : { top: `${bottom + 0.7}%` }}
        >
          <button className="primary" disabled={busy} onClick={() => explain(passage)}>
            Explain this
          </button>
          {translateTo && (
            <button disabled={busy} onClick={() => onTranslate(passage)}>
              Translate to {translateTo}
            </button>
          )}
          <button onClick={onAskOwn}>Ask my own question</button>
          <button onClick={() => onHighlight(null)}>Clear</button>
        </div>
      </>
    );
  }

  const printed = pages[pageNow - 1]?.printed;
  const shown = found ?? target;
  const highlights = useMemo(() => highlightsOf(shown), [shown]);
  return (
    <section className="handbook" aria-label={pdf ? "Your PDF" : "Member handbook"}>
      {pdf && (
        <p className="file-name" title={pdf.name}>
          {pdf.name}
        </p>
      )}
      <header>
        <h2>{printed ? `Page ${printed} of ${pages.length - covers}` : "Cover"}</h2>
        {/* The list shows a section's name, so its label is for screen readers. */}
        <label className="sr-only" htmlFor="sections">
          Sections
        </label>
        <select
          id="sections"
          value={sectionNow}
          disabled={!sections.length}
          onChange={(e) => openSection(Number(e.target.value))}
        >
          <option value={-1} disabled>
            Choose a section
          </option>
          {sections.map((s, i) => (
            // Browsers trim ordinary spaces in options, so parts are indented with fixed ones.
            <option key={i} value={i}>
              {`${"\u00a0".repeat((s.level - 1) * 5)}${s.title} (page ${s.printed_page})`}
            </option>
          ))}
        </select>
        {/* One button for both, so the keyboard's focus stays on it. */}
        <button
          className="resize icon-only"
          aria-label={large ? "Restore" : "Maximize"}
          title={large ? "Restore: bring the chat back (Esc)" : "Maximize: fill the window with the PDF"}
          onClick={onResize}
        >
          <Icon name={large ? "shrink" : "enlarge"} />
        </button>
      </header>
      <div className="page-tools">
        <button disabled={busy || sectionNow < 0} onClick={summarize}>
          {/* A narrow pane shows only the first word. Screen readers always get all of them. */}
          <span>
            Summarize<span className="rest"> this section</span>
          </span>
        </button>
        <FindBar pages={pages} pageNow={pageNow} pdf={pdf} onFound={showFound} />
      </div>
      {showTip && (
        <p className="hint" ref={tip}>
          Click a sentence{pdf ? "" : " or picture"}, or drag across words, to ask Nora.
        </p>
      )}
      {/* Focusable, so the arrow and Page Down keys scroll it. */}
      <div className="desk" ref={desk} onScroll={follow} tabIndex={0} role="region" aria-label={pdf ? "PDF pages" : "Handbook pages"}>
        {failed && (
          <p className="notice">
            {pdf
              ? "This browser couldn't draw the PDF. You can still ask about it."
              : "The handbook couldn't be opened. Check that data/handbook.pdf is in place."}
          </p>
        )}
        {pages.map((page) => (
          <PdfPage
            key={page.pdfPage}
            page={page}
            highlights={highlights.get(page.pdfPage)}
            target={shown.pdfPage === page.pdfPage && !shown.stay ? shown : undefined}
            pictures={pictures.get(page.pdfPage)}
            scale={sheetWidth / page.width}
            large={large}
            busy={busy}
            upload={!!pdf}
            onFound={showQuote}
            onPick={capturePick}
            onExplain={explain}
          >
            {highlightOn(page.pdfPage)}
          </PdfPage>
        ))}
      </div>
      {/* Floats over the corner of the pages, so they don't move when it comes and goes. */}
      {highlights.size > 0 && (
        <button className="clear-marks" onClick={() => (setFound(null), onClear())}>
          Clear highlights
        </button>
      )}
    </section>
  );
}
