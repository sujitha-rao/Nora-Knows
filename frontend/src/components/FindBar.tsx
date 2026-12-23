/** Finds an exact word or phrase in the handbook and steps through the pages that have it. */

import { useEffect, useRef, useState, type FormEvent } from "react";
import { findPieces } from "../lib/highlight";
import type { PageInfo, PageTarget } from "./PdfPage";

/** The text of every page, read once and only when someone first searches. */
const texts = new WeakMap<PageInfo[], Promise<string[][]>>();

const readAll = (pages: PageInfo[]) => {
  let all = texts.get(pages);
  if (!all) {
    all = Promise.all(
      pages.map(async (p) => {
        const { items } = await p.proxy.getTextContent();
        return items.flatMap((i) => ("str" in i ? [i.str] : []));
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
  onFound: (target: PageTarget) => void;
}

export function FindBar({ pages, pageNow, onFound }: Props) {
  const [word, setWord] = useState("");
  const [searched, setSearched] = useState(""); // the word that `hits` belongs to
  const [hits, setHits] = useState<number[]>([]); // pages that contain it
  const [at, setAt] = useState(0);
  const wanted = useRef(""); // the newest search, so a slow older one is ignored

  // Changing the word starts over.
  useEffect(() => {
    if (word.trim() !== searched) setHits([]);
  }, [word, searched]);

  /** Show one of the pages found, going round at either end. */
  function show(list: number[], index: number, term: string) {
    const next = (index + list.length) % list.length;
    setAt(next);
    onFound({ pdfPage: list[next]!, quote: term, all: true });
  }

  /** Search, or move to the next page when the word hasn't changed. */
  async function submit(event: FormEvent) {
    event.preventDefault();
    const term = word.trim();
    if (term.length < 2) return;
    if (term === searched && hits.length) return show(hits, at + 1, term);
    wanted.current = term;
    const all = await readAll(pages);
    if (wanted.current !== term) return;
    const found = pages.filter((_, i) => findPieces(all[i]!, term).length).map((p) => p.pdfPage);
    setHits(found);
    setSearched(term);
    if (found.length) show(found, Math.max(0, found.findIndex((p) => p >= pageNow)), term);
  }

  const done = searched !== "" && word.trim() === searched;
  return (
    <form className="find" role="search" onSubmit={submit}>
      <input
        type="search"
        aria-label="Find a word in the handbook"
        placeholder="Find a word"
        value={word}
        disabled={!pages.length}
        onChange={(e) => setWord(e.target.value)}
      />
      <button disabled={word.trim().length < 2}>{done && hits.length > 1 ? "Next" : "Find"}</button>
      {done && hits.length > 1 && (
        <button type="button" onClick={() => show(hits, at - 1, searched)}>
          Back
        </button>
      )}
      <span role="status">
        {done && (hits.length ? `${at + 1} of ${hits.length} ${hits.length === 1 ? "page" : "pages"}` : "Not found")}
      </span>
    </form>
  );
}
