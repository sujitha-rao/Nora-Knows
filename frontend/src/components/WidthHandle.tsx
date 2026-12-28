/**
 * The two edges that can be dragged, or moved with the arrow keys: one beside the chat list, and one
 * between the conversation and the PDF. Both last until the member signs out or reloads.
 */

import { useLayoutEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent, type Ref } from "react";
import { useWindowWidth } from "../lib/media";

/** Widths of the chat list in pixels. Once opened, it starts at its narrowest, to leave room for the page. */
const LIST = { usual: 240, min: 240, max: 460 };
/** What the conversation and the PDF beside the list need between them. */
const ROOM_BESIDE = 860;
/** The least room for the conversation and for the PDF, with the gaps around them. */
const CHAT_MIN = 410;
const PDF_MIN = 340;
/** The conversation's usual share of their room. It matches the columns of .app in styles.css. */
const CHAT_SHARE = 1 / 1.92;
/** How far one press of an arrow key moves an edge. */
const STEP = 20;

/** The width of what lies to the left of an edge, in pixels, and how far it may go. */
interface Edge {
  width: number;
  min: number;
  max: number;
  /** A double-click goes back to this. */
  usual: number;
  onWidth: (width: number) => void;
}

/** Keep a width between its limits, in whole pixels. */
const within = (width: number, min: number, max: number) => Math.round(Math.max(min, Math.min(max, width)));

/** The width of the chat list. `over`: the list lies over the page. `style` hands the width to styles.css. */
export function useListWidth(over: boolean): Edge & { style: CSSProperties } {
  const [chosen, setChosen] = useState(LIST.usual);
  const room = useWindowWidth() - ROOM_BESIDE;
  // Lying over the page, the list takes no room from it.
  const max = over ? LIST.max : Math.max(LIST.usual, Math.min(LIST.max, room));
  // A smaller window can shrink the list, but the choice comes back when there is room again.
  const width = Math.min(chosen, max);
  return {
    ...LIST,
    width,
    max,
    style: { "--list-width": `${width}px` } as CSSProperties,
    onWidth: (next) => setChosen(within(next, LIST.min, max)),
  };
}

/** The edge between the conversation and the PDF. */
export function PdfEdge() {
  const handle = useRef<HTMLDivElement>(null);
  const [room, setRoom] = useState(innerWidth); // for the conversation and the PDF together
  // A share, not a width, so both sides grow and shrink with the window and the chat list.
  const [share, setShare] = useState(CHAT_SHARE);
  const max = Math.max(CHAT_MIN, room - PDF_MIN);
  const width = within(share * room, CHAT_MIN, max);

  // Measure the room again when the window or the chat list changes size.
  useLayoutEffect(() => {
    const app = handle.current!.closest<HTMLElement>(".app")!;
    const list = app.querySelector<HTMLElement>(".sidebar")!;
    const watcher = new ResizeObserver(() => setRoom(app.clientWidth - list.offsetWidth));
    watcher.observe(app);
    watcher.observe(list);
    return () => watcher.disconnect();
  }, []);
  // The columns belong to the whole page, so the split is set there.
  useLayoutEffect(() => {
    const { style } = handle.current!.closest<HTMLElement>(".app")!;
    // On a phone they never lie side by side. The usual shares then wait for a wider window.
    const both = room >= CHAT_MIN + PDF_MIN;
    style.setProperty("--chat-part", both ? `${width}fr` : "");
    style.setProperty("--pdf-part", both ? `${room - width}fr` : "");
  }, [width, room]);

  return (
    <WidthHandle
      ref={handle}
      label="Resize the conversation and the PDF"
      width={width}
      min={CHAT_MIN}
      max={max}
      usual={CHAT_SHARE * room}
      onWidth={(next) => setShare(within(next, CHAT_MIN, max) / room)}
    />
  );
}

/** The handle itself. A double-click puts the usual width back. */
export function WidthHandle({ label, width, min, max, usual, onWidth, ref }: Edge & { label: string; ref?: Ref<HTMLDivElement> }) {
  const grip = useRef(0); // from the pointer to the edge, so the edge doesn't jump when it is caught

  /** Catch the edge. The capture keeps the drag going when the pointer runs ahead of it. */
  function grab(e: PointerEvent<HTMLDivElement>) {
    if (e.button !== 0) return;
    grip.current = width - e.clientX;
    e.currentTarget.setPointerCapture(e.pointerId);
  }
  /** Move the edge with the pointer. */
  function drag(e: PointerEvent<HTMLDivElement>) {
    if (e.currentTarget.hasPointerCapture(e.pointerId)) onWidth(e.clientX + grip.current);
  }
  /** Arrow keys move the edge. Home and End go as far as it can. */
  function press(e: KeyboardEvent) {
    const next = { ArrowLeft: width - STEP, ArrowRight: width + STEP, Home: min, End: max }[e.key];
    if (next === undefined || e.altKey || e.ctrlKey || e.metaKey) return;
    e.preventDefault();
    onWidth(next);
  }

  return (
    <div
      ref={ref}
      className="width-handle"
      role="separator"
      aria-orientation="vertical"
      aria-label={label}
      aria-valuemin={min}
      aria-valuemax={max}
      aria-valuenow={width}
      tabIndex={0}
      title="Drag to resize"
      onPointerDown={grab}
      onPointerMove={drag}
      onKeyDown={press}
      onDoubleClick={() => onWidth(usual)}
    />
  );
}
