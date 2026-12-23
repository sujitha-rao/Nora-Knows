import * as pdfjs from "pdfjs-dist";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import { useEffect, useRef, useState } from "react";
import { findPieces } from "../lib/highlight";

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl;

export interface PageTarget {
  pdfPage: number;
  quote?: string;
}

interface Mark {
  left: number;
  top: number;
  width: number;
  height: number;
}

let loading: Promise<pdfjs.PDFDocumentProxy> | undefined;
const loadPdf = () =>
  (loading ??= pdfjs.getDocument({ url: "/api/handbook.pdf", isEvalSupported: false }).promise.catch((e) => {
    loading = undefined;
    throw e;
  }));

const PRINTED_OFFSET = 2; // printed page 1 is the third page of the PDF

export function HandbookPage({ target, onTurn }: { target: PageTarget; onTurn: (page: number) => void }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const sheet = useRef<HTMLDivElement>(null);
  const [marks, setMarks] = useState<Mark[]>([]);
  const [size, setSize] = useState({ width: 612, height: 792 });
  const [count, setCount] = useState(0);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let stale = false;
    let task: pdfjs.RenderTask | undefined;
    (async () => {
      const pdf = await loadPdf();
      const page = await pdf.getPage(target.pdfPage);
      if (stale) return;
      const base = page.getViewport({ scale: 1 });
      const view = page.getViewport({ scale: 2 });
      const element = canvas.current!;
      element.width = view.width;
      element.height = view.height;
      setCount(pdf.numPages);
      setSize({ width: base.width, height: base.height });
      setFailed(false);

      const { items } = await page.getTextContent();
      if (stale) return;
      const pieces = items.filter((i) => "str" in i);
      const found = target.quote ? findPieces(pieces.map((p) => p.str), target.quote) : [];
      setMarks(
        found
          .map((match) => ({ ...match, piece: pieces[match.index]! }))
          .filter(({ piece }) => piece.width > 1)
          .map(({ piece: p, from, to }) => {
            const [x, y] = base.convertToViewportPoint(p.transform[4], p.transform[5]) as [number, number];
            const height = Math.abs(p.transform[3]);
            return {
              left: ((x + p.width * from) / base.width) * 100,
              top: ((y - height * 0.95) / base.height) * 100,
              width: ((p.width * (to - from)) / base.width) * 100,
              height: ((height * 1.3) / base.height) * 100,
            };
          }),
      );
      task = page.render({ canvasContext: element.getContext("2d")!, viewport: view });
      await task.promise;
    })().catch((error) => {
      if (!stale && error?.name !== "RenderingCancelledException") setFailed(true);
    });
    return () => {
      stale = true;
      task?.cancel();
    };
  }, [target.pdfPage, target.quote]);

  useEffect(() => {
    sheet.current?.querySelector(".mark")?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [marks]);

  const printed = target.pdfPage - PRINTED_OFFSET;
  return (
    <section className="handbook" aria-label="Member handbook">
      <header>
        <h2>{printed > 0 ? `Handbook page ${printed}` : "Handbook cover"}</h2>
        <button onClick={() => onTurn(target.pdfPage - 1)} disabled={target.pdfPage <= 1}>
          Previous
        </button>
        <button onClick={() => onTurn(target.pdfPage + 1)} disabled={!count || target.pdfPage >= count}>
          Next
        </button>
      </header>
      <div className="desk" ref={sheet}>
        {failed ? (
          <p className="notice">The handbook couldn't be opened. Check that data/handbook.pdf is in place.</p>
        ) : (
          <div className="sheet" style={{ aspectRatio: `${size.width} / ${size.height}` }}>
            <canvas ref={canvas} role="img" aria-label={`Picture of handbook page ${printed}`} />
            {marks.map((m, i) => (
              <span
                key={i}
                className="mark"
                style={{ left: `${m.left}%`, top: `${m.top}%`, width: `${m.width}%`, height: `${m.height}%` }}
              />
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
