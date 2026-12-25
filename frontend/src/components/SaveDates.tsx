/** Offers to keep a card's dates in this browser, for the next time the member signs in. */

import { useContext, useState } from "react";
import type { DatedStep, Deadline } from "../lib/api";
import { MemberContext } from "../lib/member";
import { deleteDates, KINDS, saveDates } from "../lib/saved";
import { say } from "../lib/text";

interface Props {
  steps: Pick<Deadline | DatedStep, "key" | "due" | "status">[];
  language: string;
}

/** Not offered on the demo account: the next visitor would see the dates of the last one. */
export function SaveDates({ steps, language }: Props) {
  const member = useContext(MemberContext);
  const [state, setState] = useState<"closed" | "asking" | "saved" | "blocked">("closed");
  /** Nora's own words in the member's language. */
  const t = (english: string) => say(language, english);
  if (member.shared || !steps.some((s) => s.status !== "passed" && s.key in KINDS)) return null;

  if (state === "asking") {
    return (
      <div className="save-dates">
        <p>
          {t("This keeps only what each date is for and the day, in this browser. Anyone who can use this device may be able to see them, so don't do this on a shared one.")}
        </p>
        <div>
          <button className="primary" autoFocus onClick={() => setState(saveDates(member.id, steps) ? "saved" : "blocked")}>
            {t("Save these dates")}
          </button>
          <button onClick={() => setState("closed")}>{t("Don't save")}</button>
        </div>
      </div>
    );
  }
  return (
    <div className="save-dates">
      <p role="status">
        {state === "saved" && t("Saved on this device. I'll show these dates when you sign in here.")}
        {state === "blocked" && t("This browser won't let me save. Use Remind me instead.")}
      </p>
      {state === "saved" ? (
        <button onClick={() => (deleteDates(member.id), setState("closed"))}>{t("Delete saved dates")}</button>
      ) : (
        state === "closed" && <button onClick={() => setState("asking")}>{t("Save on this device")}</button>
      )}
    </div>
  );
}
