/** Saves a calendar file for one date, with an alert before it. */

import { useId, useState, type FormEvent } from "react";
import { calendarFile, PLAIN_TITLE, saveFile } from "../lib/calendar";
import { longDate, reveal, say } from "../lib/text";

interface Props {
  due: string;
  daysLeft: number;
  /** What the date is for, so that a screen reader can tell the buttons apart. */
  about: string;
  language: string;
}

/** Nothing is shown for a day that is here or gone, because an alert would come too late. */
export function Reminder({ due, daysLeft, about, language }: Props) {
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState(PLAIN_TITLE);
  const [saved, setSaved] = useState(false);
  const help = useId();
  /** Nora's own words in the member's language. */
  const t = (english: string, values = {}) => say(language, english, values);
  if (daysLeft < 1) return null;

  /** Make the file here. It goes only to this device. */
  function save(event: FormEvent) {
    event.preventDefault();
    saveFile(calendarFile(title, due, daysLeft), "nora-reminder.ics", "text/calendar;charset=utf-8");
    setSaved(true);
  }

  if (!open) {
    return (
      <button className="remind" aria-label={`${t("Remind me")}: ${about}`} onClick={() => setOpen(true)}>
        {t("Remind me")}
      </button>
    );
  }
  return (
    <form className="reminder" ref={reveal} onSubmit={save}>
      <label>
        {t("Title in your calendar")}
        <input autoFocus value={title} maxLength={100} aria-describedby={help} onChange={(e) => setTitle(e.target.value)} />
      </label>
      <p id={help}>{t("Others who see your calendar can read the title, so it says nothing about your health.")}</p>
      <div>
        <button className="primary">{t("Save reminder")}</button>
        <button type="button" onClick={() => (setOpen(false), setSaved(false))}>
          {t("Close")}
        </button>
      </div>
      <p role="status">
        {saved && t("Saved a calendar file for {date}. Open it to add the reminder.", { date: longDate(due, language) })}
      </p>
    </form>
  );
}
