/** Signs out, and first offers to delete whatever is saved on this device, if anything is. */

import { useContext, useRef, useState } from "react";
import { forgetChats, keepsChats } from "../lib/chats";
import { MemberContext } from "../lib/member";
import { deleteDates, savedDates } from "../lib/saved";
import { Icon } from "./Icon";

/** The button, and a question first when dates or chats are saved. */
export function SignOut({ onSignOut }: { onSignOut: () => void }) {
  const member = useContext(MemberContext);
  const dialog = useRef<HTMLDialogElement>(null);
  const [kept, setKept] = useState(""); // what is saved here, in words

  /** Leave at once, unless something would stay behind on this device. */
  function leave() {
    const dates = savedDates(member.id).length > 0 && "due dates";
    const chats = !member.shared && keepsChats(member.id) && "chats";
    const found = [dates, chats].filter(Boolean).join(" and ");
    if (!found) return onSignOut();
    setKept(found);
    dialog.current?.showModal();
  }
  /** Delete all of it, and leave. */
  function deleteAll() {
    deleteDates(member.id);
    forgetChats(member.id);
    onSignOut();
  }

  return (
    <>
      <button className="sign-out" aria-label="Sign out" title={`Signed in as ${member.name}`} onClick={leave}>
        <Icon name="leave" />
        <span className="wide">Sign out</span>
      </button>
      <dialog ref={dialog} aria-labelledby="out-title">
        <h2 id="out-title">Keep your saved {kept} here?</h2>
        <p>Your {kept} are saved in this browser. If others use this device, delete them.</p>
        <div className="choices">
          <button className="primary" onClick={deleteAll}>
            Delete and sign out
          </button>
          <button onClick={onSignOut}>Keep and sign out</button>
          <button onClick={() => dialog.current?.close()}>Stay signed in</button>
        </div>
      </dialog>
    </>
  );
}
