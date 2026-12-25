/**
 * The member's chats. They live in this tab, and nowhere else unless the member chooses to keep them
 * on this device. Kept chats stay in this browser, under a random id for the signed-in person, and
 * are never sent to Nora's server.
 */

import type { JobStep } from "./api";
import type { OpenPdf } from "./pdf";
import { recount, reserveIds, type Message } from "./conversation";
import { todayInIllinois } from "./saved";

export interface Chat {
  /** Random. It also groups the chat's steps in traces. */
  id: string;
  /** When something was last said, in milliseconds. */
  updated: number;
  messages: Message[];
  /** Words typed but not sent yet. */
  draft: string;
  /** What Nora is doing, or empty when she is free. */
  doing: string;
  /** What she has finished in a job so far. */
  steps: JobStep[];
  /** An answer arrived while another chat was on screen. */
  unread: boolean;
  /** For a kept chat from an earlier day, that day. */
  from?: string;
  /** The chat is about this uploaded PDF and nothing else. Without one, it is about the handbook. */
  pdf?: OpenPdf;
}

/** Raise this when a saved message could no longer be shown. Older chats are then dropped. */
const FORMAT = 1;
/** A chat not used for this long is deleted. */
export const KEEP_DAYS = 30;
export const MOST = 30;
/** The server forgets a job that waits for a yes after this long. */
const JOB_WAITS_MS = 15 * 60_000;

/** Where one person's chats are kept in this browser. It exists only if they chose to keep them. */
const place = (memberId: string) => `nora-chats-${memberId}`;

type SavedChat = Pick<Chat, "id" | "updated" | "messages">;

/** A chat with nothing in it. */
export const newChat = (): Chat => ({
  id: crypto.randomUUID(), updated: Date.now(), messages: [], draft: "", doing: "", steps: [], unread: false,
});

/** Has anything been said in it? An error message alone doesn't count. */
export const begun = ({ messages }: Pick<Chat, "messages">) => messages.some((m) => !m.problem);

/** A name for the list: the first question, or what else it began with. */
export function titleOf({ messages, draft, pdf }: Pick<Chat, "messages" | "draft" | "pdf">): string {
  if (pdf) return pdf.name;
  if (!begun({ messages })) return `Not sent: ${draft.trim().slice(0, 80)}`;
  const first = messages.find((m) => m.role === "user" && m.text.trim());
  if (first?.channel === "photo") {
    const asked = messages.find((m) => m.role === "user" && m.channel !== "photo" && m.text.trim());
    return asked ? `Your letter: ${asked.text.slice(0, 80)}` : "Your letter";
  }
  return first ? first.text.slice(0, 100) : "Spoken chat";
}

/** Does this look like a chat? The browser's storage can hold anything. */
const isChat = (item: any): item is SavedChat =>
  typeof item?.id === "string" &&
  Number.isFinite(item.updated) &&
  Array.isArray(item.messages) &&
  item.messages.every(
    (m: any) =>
      Number.isInteger(m?.id) &&
      (m.role === "user" || m.role === "nora") &&
      typeof m.text === "string" &&
      (!m.answer || (Array.isArray(m.answer.citations) && Array.isArray(m.answer.follow_ups))),
  );

/** What is stored, newest first, without old or damaged chats. Null if this person keeps none here. */
function read(memberId: string, now: number): SavedChat[] | null {
  try {
    const text = localStorage.getItem(place(memberId));
    if (text === null) return null;
    try {
      const { format, chats } = JSON.parse(text);
      if (format !== FORMAT || !Array.isArray(chats)) return [];
      return chats
        .filter(isChat)
        .filter((c) => now - c.updated <= KEEP_DAYS * 86_400_000)
        .sort((a, b) => b.updated - a.updated);
    } catch {
      return []; // not ours, or cut short
    }
  } catch {
    return null; // the browser blocks storage
  }
}

/** Store the list. False if the browser refuses, for example because it is full. */
function write(memberId: string, chats: SavedChat[]): boolean {
  try {
    localStorage.setItem(place(memberId), JSON.stringify({ format: FORMAT, chats: chats.slice(0, MOST) }));
    return true;
  } catch {
    return false;
  }
}

/** Only what is needed to show the chat again. A call that was open is over. */
const toSave = ({ id, updated, messages }: Chat): SavedChat => ({
  id, updated, messages: messages.map((m) => (m.open ? { ...m, open: false } : m)),
});

/** Does this person keep chats in this browser? */
export const keepsChats = (memberId: string) => read(memberId, Date.now()) !== null;

/** This person's kept chats, with every date counted again from today. */
export function keptChats(memberId: string, now = Date.now()): Chat[] {
  const saved = read(memberId, now);
  if (!saved) return [];
  write(memberId, saved); // old and damaged ones are deleted, not just hidden
  const today = todayInIllinois(new Date(now));
  return saved.flatMap((chat) => {
    try {
      const messages = chat.messages.map((m) => {
        const late = m.job?.state === "waiting" && now - chat.updated > JOB_WAITS_MS;
        return { ...recount(m, today), ...(late && { settled: true }) };
      });
      reserveIds(messages);
      const day = todayInIllinois(new Date(chat.updated));
      return [{ ...newChat(), ...chat, messages, from: day < today ? day : undefined }];
    } catch {
      return []; // part of a message is missing
    }
  });
}

/** Can this chat be kept? One about an uploaded PDF can't, because the PDF would be missing. */
export const canKeep = (chat: Chat) => begun(chat) && !chat.pdf;

/** Begin keeping chats here, starting with the ones in this tab. */
export const keepChats = (memberId: string, chats: Chat[]) =>
  write(memberId, chats.filter(canKeep).map(toSave).sort((a, b) => b.updated - a.updated));

/**
 * Save one chat after it changed. The rest are read again first, because another tab may have changed
 * them. If that tab stopped keeping chats, this one must not start again.
 */
export function saveChat(memberId: string, chat: Chat): "saved" | "stopped" | "full" {
  const others = read(memberId, Date.now());
  if (!others) return "stopped";
  return write(memberId, [toSave(chat), ...others.filter((c) => c.id !== chat.id)]) ? "saved" : "full";
}

/** Delete one kept chat. */
export function dropChat(memberId: string, id: string): void {
  const all = read(memberId, Date.now());
  if (all) write(memberId, all.filter((c) => c.id !== id));
}

/** Delete every kept chat, and stop keeping them. */
export function forgetChats(memberId: string): void {
  try {
    localStorage.removeItem(place(memberId));
  } catch {
    // The browser blocks storage, so nothing is there.
  }
}
