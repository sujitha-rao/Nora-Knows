/** Finds an exact word or phrase in the handbook and steps through the pages that have it. */

import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, type Picture } from "../lib/api";
import { findWords } from "../lib/highlight";
import type { OpenPdf } from "../lib/pdf";
import { Icon } from "./Icon";
import type { PageInfo, PageTarget } from "./PdfPage";

/** The words of one page. The ones inside pictures are kept apart, because they can't be marked. */
interface PageWords {
  printed: string[];
  drawn: string[];
}

/** The text of every page, read once and only when someone first searches. */
const texts = new WeakMap<PageInfo[], Promise<PageWords[]>>();

/** Read every page, or reuse what was read before. */
const readAll = (pages: PageInfo[], pdf?: OpenPdf) => {
  let all = texts.get(pages);
  if (!all) {
    // Words in pictures come from the server, and the search works without them.
    const pictures: Promise<Pick<Picture, "pdf_page" | "lines">[]> = pdf
      ? Promise.resolve(pdf.scans.map(({ page, lines }) => ({ pdf_page: page, lines })))
      : api.pictures().catch(() => []);
    all = Promise.all(
      pages.map(async (p) => {
        const { items } = await p.proxy.getTextContent();
        return {
          printed: items.flatMap((i) => ("str" in i ? [i.str] : [])),
          drawn: (await pictures).filter((one) => one.pdf_page === p.pdfPage).flatMap((one) => one.lines),
        };
      }),
    );
    texts.set(pages, all);
  }
  return all;
};

interface Props {
  pages: PageInfo[];
  /** The search starts from the page being read. */
  pageNow: number;
  /** The uploaded PDF these pages belong to. Without one, it is the handbook. */
  pdf?: OpenPdf;
  onFound: (target: PageTarget) => void;
}

/** Finds a word in the handbook, and steps through the pages that have it. */
export function FindBar({ pages, pageNow, pdf, onFound }: Props) {
  const [word, setWord] = useState("");
  const [searched, setSearched] = useState(""); // the word that `hits` belongs to
  const [hits, setHits] = useState<number[]>([]); // pages that contain it
  const [at, setAt] = useState(0);
  const [drawn, setDrawn] = useState<number[]>([]); // pages where only a picture has the word
  const wanted = useRef(""); // the newest search, so a slow older one is ignored

  // Changing the word starts over.
  useEffect(() => {
    if (word.trim() !== searched) setHits([]);
  }, [word, searched]);

  /** Show one of the pages found, going round at either end. */
  function show(list: number[], index: number, term: string) {
    const next = (index + list.length) % list.length;
    setAt(next);
    onFound({ pdfPage: list[next]!, word: term });
  }

  /** Search, or move to the next page when the word hasn't changed. */
  async function submit(event: FormEvent) {
    event.preventDefault();
    const term = word.trim();
    if (term.length < 2) return;
    if (term === searched && hits.length) return show(hits, at + 1, term);
    wanted.current = term;
    const all = await readAll(pages, pdf);
    if (wanted.current !== term) return;
    /** The pages whose printed or drawn words hold what was searched for. */
    const having = (kind: keyof PageWords) =>
      pages.filter((_, i) => findWords(all[i]![kind], term).length).map((p) => p.pdfPage);
    const printed = having("printed");
    const onlyDrawn = having("drawn").filter((n) => !printed.includes(n));
    const found = [...printed, ...onlyDrawn].sort((a, b) => a - b);
    setHits(found);
    setDrawn(onlyDrawn);
    setSearched(term);
    if (found.length) show(found, Math.max(0, found.findIndex((p) => p >= pageNow)), term);
  }

  // The words in a picture can't be marked, so say where to look.
  const inPicture = hits.length > 0 && drawn.includes(hits[at]!);
  const done = searched !== "" && word.trim() === searched;
  const several = done && hits.length > 1;
  const action = several ? "Next" : "Find"; // the name of the first button, whose icon changes with it
  return (
    <form className="find" role="search" onSubmit={submit}>
      <input
        type="search"
        aria-label={pdf ? "Find a word in the PDF" : "Find a word in the handbook"}
        placeholder="Find a word"
        value={word}
        disabled={!pages.length}
        onChange={(e) => setWord(e.target.value)}
      />
      <button className="icon-only" aria-label={action} title={action} disabled={word.trim().length < 2}>
        <Icon name={several ? "down" : "search"} />
      </button>
      {several && (
        <button className="icon-only" type="button" aria-label="Back" title="Back" onClick={() => show(hits, at - 1, searched)}>
          <Icon name="up" />
        </button>
      )}
      <span role="status">
        {done &&
          (hits.length
            ? `${at + 1} of ${hits.length} ${hits.length === 1 ? "page" : "pages"}${inPicture ? ", in a picture" : ""}`
            : "Not found")}
      </span>
    </form>
  );
}
