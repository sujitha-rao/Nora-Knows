/** The question box, with the other ways to ask: talking, the camera, and a photo or PDF. */

import { useLayoutEffect, useRef, type FormEvent, type KeyboardEvent, type Ref } from "react";
import type { Passage } from "../lib/api";
import { placeOf } from "../lib/conversation";
import { Icon } from "./Icon";

interface Props {
  draft: string;
  /** The words highlighted in the handbook, if any. */
  passage: Passage | null;
  busy: boolean;
  talking: boolean;
  cameraOn: boolean;
  /** Before a chat begins the box sits in the middle of the page. */
  centred: boolean;
  /** The chat is about an uploaded PDF. Talking and letters only work with the handbook. */
  pdf: boolean;
  box: Ref<HTMLTextAreaElement>;
  onDraft: (words: string) => void;
  onSend: () => void;
  onClearPassage: () => void;
  onTalk: () => void;
  onCamera: () => void;
  onUpload: () => void;
}

/** Glides from the middle of the page to its foot when a chat begins. */
export function Composer(props: Props) {
  const { draft, passage, busy, talking, cameraOn, centred, pdf, box, onDraft, onSend, onClearPassage, onTalk, onCamera, onUpload } = props;
  const form = useRef<HTMLFormElement>(null);
  const was = useRef({ centred, top: 0 }); // where the box was drawn last time

  useLayoutEffect(() => {
    const { top } = form.current!.getBoundingClientRect();
    const from = was.current;
    was.current = { centred, top };
    if (!from.centred || centred || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    form.current!.animate([{ transform: `translateY(${from.top - top}px)` }, { transform: "none" }], {
      duration: 450, easing: "cubic-bezier(0.2, 0.8, 0.2, 1)",
    });
  });

  /** Enter sends, and Shift+Enter starts a new line. Enter may also pick a character while typing Chinese. */
  function onKey(event: KeyboardEvent) {
    if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
    event.preventDefault();
    onSend();
  }

  return (
    <form
      ref={form}
      className="composer"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        onSend();
      }}
    >
      {passage && (
        <div className="about">
          <p>
            <strong>Asking about {placeOf(passage)}:</strong> <mark>{passage.text}</mark>
          </p>
          <button type="button" onClick={onClearPassage}>
            Clear
          </button>
        </div>
      )}
      <label className="sr-only" htmlFor="question">
        Your question
      </label>
      <textarea
        id="question"
        ref={box}
        rows={1}
        value={draft}
        maxLength={1000}
        autoComplete="off"
        placeholder={passage ? "What do you want to know about this?" : pdf ? "Ask about this PDF" : "Ask about the handbook"}
        onChange={(e) => onDraft(e.target.value)}
        onKeyDown={onKey}
      />
      <div className="ways">
        {!pdf && (
          <>
            <button type="button" onClick={onTalk} disabled={talking}>
              <Icon name="mic" />
              Talk
            </button>
            <button type="button" onClick={onCamera} disabled={cameraOn}>
              <Icon name="camera" />
              Show a letter
            </button>
            <button type="button" onClick={onUpload} disabled={busy}>
              <Icon name="upload" />
              Upload a letter
            </button>
          </>
        )}
        <button className="primary send" aria-label="Send" disabled={!draft.trim() || busy}>
          <Icon name="send" />
        </button>
      </div>
    </form>
  );
}
