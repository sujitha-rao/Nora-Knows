/** The panel on the left: start a chat, go back to one, delete one, and sign out. */

import { useContext, useEffect, useRef, useState } from "react";
import { begun, KEEP_DAYS, titleOf, type Chat } from "../lib/chats";
import { MemberContext } from "../lib/member";
import { todayInIllinois } from "../lib/saved";
import { formatDate } from "../lib/text";
import { Icon } from "./Icon";
import { SignOut } from "./SignOut";
import { useListWidth, WidthHandle } from "./WidthHandle";

interface Props {
  chats: Chat[];
  activeId: string;
  open: boolean;
  /** The panel lies over the page, so the page behind it is out of reach. */
  over: boolean;
  /** Chats are kept on this device. */
  /** The maximized handbook covers it. */
  behind: boolean;
  keeping: boolean;
  /** The browser has no room to save more. */
  full: boolean;
  onToggle: () => void;
  onNew: () => void;
  onOpen: (id: string) => void;
  onDelete: (id: string) => void;
  /** Turn keeping on or off. False if the browser refuses. */
  onKeep: (on: boolean) => boolean;
  onSignOut: () => void;
}

/** "Today", "Yesterday", or the date. */
function dayOf(updated: number): string {
  const day = todayInIllinois(new Date(updated));
  if (day === todayInIllinois()) return "Today";
  if (day === todayInIllinois(new Date(Date.now() - 86_400_000))) return "Yesterday";
  return formatDate(day, "en", { month: "short", day: "numeric" });
}

/** Narrow, it is a strip of buttons. Open, it also lists the chats. */
export function Sidebar(props: Props) {
  const { chats, activeId, open, over, behind, keeping, full, onToggle, onNew, onOpen, onDelete, onKeep, onSignOut } = props;
  const { name, shared } = useContext(MemberContext);
  const [leaving, setLeaving] = useState<Chat | null>(null); // the chat that may be deleted
  const [blocked, setBlocked] = useState(false);
  const toggle = useRef<HTMLButtonElement>(null);
  const latestToggle = useRef(onToggle);
  latestToggle.current = onToggle;
  const deleting = useRef<HTMLDialogElement>(null);
  const asking = useRef<HTMLDialogElement>(null);
  const size = useListWidth(over); // how wide the open list is
  // Words typed and left unsent are listed too, so they can be found again.
  const listed = chats.filter((c) => begun(c) || (c.id !== activeId && c.draft.trim())).sort((a, b) => b.updated - a.updated);

  // Over the page, the panel takes the keyboard's focus, closes with Escape, and gives the focus back.
  const covering = open && over;
  useEffect(() => {
    if (!covering) return;
    const before = document.activeElement as HTMLElement | null;
    toggle.current?.focus();
    /** Escape closes the list. */
    const onKey = (e: KeyboardEvent) => {
      // A dialog handles its own Escape key.
      if (e.key === "Escape" && !document.querySelector("dialog[open]")) latestToggle.current();
    };
    addEventListener("keydown", onKey);
    return () => {
      removeEventListener("keydown", onKey);
      // Only if nothing else has taken it, such as the question box.
      setTimeout(() => {
        const now = document.activeElement;
        if (!now || now === document.body || now === toggle.current) before?.focus();
      }, 0);
    };
  }, [covering]);

  /** Delete the chat that was asked about. */
  function confirmDelete() {
    deleting.current?.close();
    if (leaving) onDelete(leaving.id);
  }
  /** Turning it on needs a yes, because others may use this device. Turning it off deletes at once. */
  function switchKeeping() {
    setBlocked(false);
    if (keeping) onKeep(false);
    else asking.current?.showModal();
  }

  return (
    <nav
      className={`sidebar ${open ? "open" : ""}`}
      style={size.style}
      inert={behind}
      aria-label="Chats"
    >
      <div className="panel">
        <button ref={toggle} className="toggle" aria-expanded={open} aria-label={open ? "Hide chats" : "Show chats"} onClick={onToggle}>
          <Icon name="menu" />
        </button>
        <button className="new-chat" aria-label="New chat" onClick={onNew}>
          <Icon name="plus" />
          <span className="wide">New chat</span>
        </button>

        <div className="chat-list wide">
          {listed.length === 0 && <p>Your chats will be listed here.</p>}
          <ul>
            {listed.map((chat) => (
              <li key={chat.id} className={chat.id === activeId ? "here" : ""}>
                <button className="chat" aria-current={chat.id === activeId ? "true" : undefined} onClick={() => onOpen(chat.id)}>
                  <span className="title" dir="auto">
                    {chat.pdf && <b className="pdf-tag">PDF</b>} {titleOf(chat)}
                  </span>
                  <span className="when">
                    {chat.doing ? `${chat.doing}…` : chat.unread ? <b>New answer</b> : dayOf(chat.updated)}
                  </span>
                </button>
                <button
                  className="delete"
                  aria-label={`Delete chat: ${titleOf(chat)}`}
                  onClick={() => (setLeaving(chat), deleting.current?.showModal())}
                >
                  <Icon name="trash" />
                </button>
              </li>
            ))}
          </ul>
        </div>

        <div className="keep wide">
          {shared ? (
            <p>Chats on the demo account are cleared when you sign out or reload.</p>
          ) : (
            <>
              <button role="switch" aria-checked={keeping} aria-describedby="keep-help" onClick={switchKeeping}>
                Keep chats on this device
                <i aria-hidden="true" />
              </button>
              <p id="keep-help" role="status">
                {blocked
                  ? "This browser won't let me save chats."
                  : full
                    ? "There is no room to save more. Delete a chat you don't need."
                    : keeping
                      ? `Saved in this browser. Deleted after ${KEEP_DAYS} days without use.`
                      : "Off. Chats are cleared when you sign out or reload."}
              </p>
            </>
          )}
        </div>

        <div className="member">
          <i className="wide" aria-hidden="true">
            {name.slice(0, 1).toUpperCase()}
          </i>
          <span className="wide name">{name}</span>
          <SignOut onSignOut={onSignOut} />
        </div>
      </div>
      {open && <WidthHandle label="Resize the chat list" {...size} />}

      <dialog ref={deleting} aria-labelledby="delete-title">
        <h2 id="delete-title">Delete this chat?</h2>
        <p>
          {leaving && <strong dir="auto">{titleOf(leaving)}</strong>} Its messages, letter and due dates will be gone for
          good. {leaving?.pdf && "Nora's server deletes the words of the PDF too. "}Print it first if you need it.
        </p>
        <div className="choices">
          <button className="primary" onClick={confirmDelete}>
            Delete chat
          </button>
          <button onClick={() => deleting.current?.close()}>Keep it</button>
        </div>
      </dialog>
      <dialog ref={asking} aria-labelledby="keep-title">
        <h2 id="keep-title">Keep chats on this device?</h2>
        <p>
          Your chats, with what your letters say, will be saved in this browser and stay after you sign out. Anyone who can
          use this device may be able to read them, so don't do this on a shared one. Nora's server never gets a copy.
        </p>
        <div className="choices">
          <button className="primary" onClick={() => (asking.current?.close(), setBlocked(!onKeep(true)))}>
            Keep them here
          </button>
          <button onClick={() => asking.current?.close()}>Don't keep them</button>
        </div>
      </dialog>
    </nav>
  );
}
