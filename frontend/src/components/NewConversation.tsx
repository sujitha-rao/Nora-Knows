/** Clears everything and starts again, after checking that the member means it. */

import { useRef } from "react";

interface Props {
  onStart: () => void;
}

/** A button and the question it asks. The browser's own dialog handles focus and the Escape key. */
export function NewConversation({ onStart }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  return (
    <>
      <button aria-label="New conversation" onClick={() => dialog.current?.showModal()}>
        New
      </button>
      <dialog ref={dialog} aria-labelledby="new-title">
        <h2 id="new-title">Start a new conversation?</h2>
        <p>This clears your messages, letter and due dates. Nora keeps no copy, so print or save first if you need them.</p>
        <div>
          <button
            className="primary"
            onClick={() => {
              dialog.current?.close();
              onStart();
            }}
          >
            Start new
          </button>
          <button onClick={() => dialog.current?.close()}>Keep this one</button>
        </div>
      </dialog>
    </>
  );
}
