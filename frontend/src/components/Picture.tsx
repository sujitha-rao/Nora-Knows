/** A picture on a page of the handbook: outlined under the pointer, and larger when clicked. */

import { useEffect, useRef, useState } from "react";
import type { Picture as PictureInfo } from "../lib/api";
import { place, type PageInfo } from "./PdfPage";
import { Icon } from "./Icon";

/** Dots drawn for each point of the page, so small print is sharp when enlarged. */
const ZOOM = 4;

interface Props {
  picture: PictureInfo;
  page: PageInfo;
  busy: boolean;
  onAsk: () => void;
}

/** The button over the picture, and the larger view it opens. */
export function Picture({ picture, page, busy, onAsk }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false); // the large copy is drawn only while it is wanted
  useEffect(() => {
    if (open) dialog.current?.showModal();
  }, [open]);

  /** Close the larger view and ask about what it showed. */
  function ask() {
    dialog.current?.close();
    onAsk();
  }

  return (
    <>
      <button className="picture" style={place(picture)} aria-label={`Enlarge the picture: ${picture.title}`} onClick={() => setOpen(true)}>
        <span>
          <Icon name="enlarge" /> Enlarge
        </span>
      </button>
      {open && (
        <dialog
          ref={dialog}
          className="enlarged"
          aria-label={picture.title}
          onClose={() => setOpen(false)}
          // A click on the dark area around the view closes it.
          onClick={(e) => e.target === e.currentTarget && dialog.current?.close()}
        >
          <div className="enlarged-inside">
            <h2>{picture.title}</h2>
            {picture.note && <p className="note">{picture.note}</p>}
            <LargePicture picture={picture} page={page} />
            <details>
              <summary>Read the words in this picture</summary>
              <ul>
                {picture.lines.map((line, i) => (
                  <li key={i}>{line}</li>
                ))}
              </ul>
            </details>
            <div className="choices">
              <button className="primary" disabled={busy} onClick={ask}>
                Ask Nora about this picture
              </button>
              <button onClick={() => dialog.current?.close()}>Close</button>
            </div>
          </div>
        </dialog>
      )}
    </>
  );
}

/** That part of the page alone, drawn again from the PDF at a larger size. */
function LargePicture({ picture, page }: Pick<Props, "picture" | "page">) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const width = (picture.width / 100) * page.width; // in points
  const height = (picture.height / 100) * page.height;

  useEffect(() => {
    const element = canvas.current!;
    element.width = width * ZOOM;
    element.height = height * ZOOM;
    // Moving the page up and left leaves only the picture on the canvas.
    const viewport = page.proxy.getViewport({
      scale: ZOOM,
      offsetX: (-picture.left / 100) * page.width * ZOOM,
      offsetY: (-picture.top / 100) * page.height * ZOOM,
    });
    const task = page.proxy.render({ canvasContext: element.getContext("2d")!, viewport });
    // Closing the view cancels the drawing. That is expected, not an error.
    task.promise.catch((error) => {
      if (error?.name !== "RenderingCancelledException") console.warn("picture_not_drawn", page.pdfPage);
    });
    return () => task.cancel();
  }, [picture, page, width, height]);

  return (
    // Focusable, so the arrow keys can scroll a picture that is wider than the screen.
    <div className="enlarged-picture" tabIndex={0} role="region" aria-label="Enlarged picture">
      <canvas ref={canvas} role="img" aria-label={picture.title} style={{ minWidth: `${width * 1.2}px` }} />
    </div>
  );
}
