/** Shows the sign-in page first, and the app once someone is signed in. */

import { useEffect, useState } from "react";
import { flushSync } from "react-dom";
import App from "../App";
import { api, onSignedOut, renewConversation, type SessionState } from "../lib/api";
import { MemberContext } from "../lib/member";
import { hush } from "../lib/speech";
import { SignIn } from "./SignIn";

type State = { at: "checking" } | { at: "door" | "in"; session: SessionState; notice: string; uploading?: boolean };

/** What the first page shows until the server has said more. */
const UNKNOWN: SessionState = {
  signed_in: false, needs_code: false, demo_account: true, member: "", member_id: "", shared_account: false,
  uploads: false, uploads_offered: false, demo_uploads: false,
};

/** Go from the first page into the app, with its picture growing into the handbook where the browser can. */
function enter(change: () => void) {
  if (!document.startViewTransition || matchMedia("(prefers-reduced-motion: reduce)").matches) return change();
  const page = document.documentElement;
  page.classList.add("entering"); // the style sheet names the two panels only for this moment
  const move = document.startViewTransition(() => flushSync(change));
  move.ready.catch(() => undefined); // the browser may skip the movement, but never the change
  void move.finished.finally(() => page.classList.remove("entering"));
}

/** Leaving the app removes it from the page, which ends any call and forgets the conversation. */
export function Gate() {
  const [state, setState] = useState<State>({ at: "checking" });

  /** Ask the server who is here. `uploading` opens the page for a PDF first, `moving` shows the way in. */
  const look = (notice = "", uploading = false, moving = false) =>
    api.session().then(
      (session) => {
        const show = () => setState({ at: session.signed_in ? "in" : "door", session, notice, uploading });
        if (moving && session.signed_in) enter(show);
        else show();
      },
      (error) => setState({ at: "door", session: UNKNOWN, notice: error.message }),
    );
  useEffect(() => {
    void look();
    // Sessions run out, and a restart ends them all.
    return onSignedOut(() => {
      hush();
      renewConversation();
      // Only for someone still inside. A call's last message can arrive just after signing out.
      setState((now) =>
        now.at === "in"
          ? { at: "door", session: now.session, notice: "Your sign-in has ended. Please sign in again." }
          : now,
      );
    });
  }, []);

  /** Leave the app at once, and then tell the server, so a slow reply can't keep words on screen. */
  const signOut = () => {
    hush();
    setState({ at: "checking" });
    renewConversation();
    // Wait a moment for the app to close first, because a call sends its report as it ends.
    const stuck = "You may still be signed in. Check that Nora's server is running, then reload this page.";
    setTimeout(
      () => void api.signOut().then(() => look(), () => setState({ at: "door", session: UNKNOWN, notice: stuck })),
      0,
    );
  };

  if (state.at === "checking") return null;
  const { session, notice } = state;
  if (state.at === "in") {
    return (
      <MemberContext value={{ id: session.member_id, name: session.member, shared: session.shared_account, uploads: session.uploads, offered: session.uploads_offered }}>
        <App onSignOut={signOut} startUploading={!!state.uploading && session.uploads} />
      </MemberContext>
    );
  }
  return (
    // A new notice starts the page afresh, so it is shown.
    <SignIn
      key={notice}
      needsCode={session.needs_code}
      demoAccount={session.demo_account}
      uploads={session.uploads_offered}
      demoUploads={session.demo_uploads}
      notice={notice}
      onSignedIn={(uploading) => void look("", uploading, true)}
    />
  );
}
