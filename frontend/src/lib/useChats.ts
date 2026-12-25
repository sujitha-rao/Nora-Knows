/** Holds the member's chats, which one is on screen, and whether they are kept on this device. */

import { useCallback, useEffect, useRef, useState } from "react";
import { begun, canKeep, dropChat, forgetChats, keepChats, keepsChats, keptChats, newChat, saveChat, type Chat } from "./chats";
import type { Member } from "./member";
import type { Message } from "./conversation";

/** Wait this long after a change before saving, because speech arrives a word at a time. */
const SAVE_MS = 400;

/** The chats of one person: the open one, the kept ones, and moving between them. */
export function useChats(member: Member) {
  // Always starts on an empty chat, with any kept ones in the list.
  const [chats, setChats] = useState<Chat[]>(() => [newChat(), ...(member.shared ? [] : keptChats(member.id))]);
  const [activeId, setActiveId] = useState(chats[0]!.id);
  const [keeping, setKeeping] = useState(() => !member.shared && keepsChats(member.id));
  const [full, setFull] = useState(false); // the browser has no room for more

  // Answers and voice events arrive long after a render, so they read the newest values from here.
  const store = useRef(chats);
  store.current = chats;
  const activeNow = useRef(activeId);
  const saved = useRef(new Map(chats.map((c) => [c.id, c.messages]))); // what is stored of each chat

  /** One chat as it is now, or undefined once it is deleted. */
  const find = useCallback((id: string) => store.current.find((c) => c.id === id), []);
  /** Change part of a chat. Nothing happens if it has been deleted. */
  const change = useCallback(
    (id: string, part: Partial<Chat>) => setChats((all) => all.map((c) => (c.id === id ? { ...c, ...part } : c))),
    [],
  );
  /** Change what has been said in a chat, and note it if the member is looking at another one. */
  const edit = useCallback((id: string, next: (messages: Message[]) => Message[]) => {
    const updated = Date.now();
    const away = activeNow.current !== id;
    setChats((all) =>
      all.map((c) => {
        if (c.id !== id) return c;
        const messages = next(c.messages);
        return messages === c.messages ? c : { ...c, messages, updated, unread: c.unread || away };
      }),
    );
  }, []);

  /** Put a chat on screen. One that was left empty is dropped. */
  const show = useCallback((id: string) => {
    const left = activeNow.current;
    activeNow.current = id;
    setActiveId(id);
    setChats((all) =>
      all
        .filter((c) => c.id !== left || left === id || begun(c) || c.draft.trim() || c.doing)
        .map((c) => (c.id === id ? { ...c, unread: false } : c)),
    );
  }, []);
  /** Add an empty chat and put it on screen. Returns its id. */
  const start = useCallback(() => {
    const chat = newChat();
    setChats((all) => [chat, ...all]);
    show(chat.id);
    return chat.id;
  }, [show]);
  /** Delete a chat, here and on this device. */
  const remove = useCallback(
    (id: string) => {
      setChats((all) => all.filter((c) => c.id !== id));
      dropChat(member.id, id);
    },
    [member.id],
  );

  /** Keep chats on this device, or delete the kept ones and stop. False if the browser refuses. */
  const keep = useCallback(
    (on: boolean) => {
      const kept = on ? keepChats(member.id, store.current) : (forgetChats(member.id), false);
      if (kept) store.current.forEach((c) => saved.current.set(c.id, c.messages));
      setKeeping(kept);
      setFull(false);
      return kept === on;
    },
    [member.id],
  );

  // Save each chat that has changed, once it has been still for a moment.
  const save = useCallback(() => {
    for (const chat of store.current) {
      if (saved.current.get(chat.id) === chat.messages || !canKeep(chat)) continue;
      const result = saveChat(member.id, chat);
      if (result === "stopped") return setKeeping(false); // another tab turned it off
      setFull(result === "full");
      saved.current.set(chat.id, chat.messages);
    }
  }, [member.id]);
  useEffect(() => {
    if (!keeping) return;
    const timer = setTimeout(save, SAVE_MS);
    return () => clearTimeout(timer);
  }, [chats, keeping, save]);
  // The last words must not be lost when the tab closes or the member signs out.
  useEffect(() => {
    if (!keeping) return;
    window.addEventListener("pagehide", save);
    return () => {
      window.removeEventListener("pagehide", save);
      save();
    };
  }, [keeping, save]);

  return { chats, active: chats.find((c) => c.id === activeId)!, activeNow, find, change, edit, show, start, remove, keeping, keep, full };
}
