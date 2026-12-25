/** Shows the sign-in page first, and the app once someone is signed in. */

import { useEffect, useState } from "react";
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

/** Leaving the app removes it from the page, which ends any call and forgets the conversation. */
export function Gate() {
  const [state, setState] = useState<State>({ at: "checking" });

  /** Ask the server who is here. `uploading` opens the page for a PDF first. */
  const look = (notice = "", uploading = false) =>
    api.session().then(
      (session) => setState({ at: session.signed_in ? "in" : "door", session, notice, uploading }),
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
      <MemberContext value={{ id: session.member_id, name: session.member, shared: session.shared_account, uploads: session.uploads }}>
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
      onSignedIn={(uploading) => void look("", uploading)}
    />
  );
}
