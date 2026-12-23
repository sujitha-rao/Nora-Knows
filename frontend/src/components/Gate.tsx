/** Shows the sign-in page first, and the app once someone is signed in. */

import { useEffect, useState } from "react";
import App from "../App";
import { api, onSignedOut, renewConversation } from "../lib/api";
import { hush } from "../lib/speech";
import { SignIn } from "./SignIn";

type State = { at: "checking" } | { at: "door"; needsCode: boolean; notice: string } | { at: "in"; member: string };

/** Leaving the app removes it from the page, which ends any call and forgets the conversation. */
export function Gate() {
  const [state, setState] = useState<State>({ at: "checking" });

  /** Ask the server who is here. */
  const look = (notice = "") =>
    api.session().then(
      (s) => setState(s.signed_in ? { at: "in", member: s.member } : { at: "door", needsCode: s.needs_code, notice }),
      (error) => setState({ at: "door", needsCode: false, notice: error.message }),
    );
  useEffect(() => {
    void look();
    // Sessions run out, and a restart ends them all.
    return onSignedOut(() => {
      hush();
      renewConversation();
      // Only for someone still inside. A call's last message can arrive just after signing out.
      setState((now) =>
        now.at === "in" ? { at: "door", needsCode: true, notice: "Your sign-in has ended. Please sign in again." } : now,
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
    setTimeout(() => void api.signOut().then(() => look(), () => setState({ at: "door", needsCode: false, notice: stuck })), 0);
  };

  if (state.at === "checking") return null;
  if (state.at === "in") return <App member={state.member} onSignOut={signOut} />;
  // A new notice starts the page afresh, so it is shown.
  return <SignIn key={state.notice} needsCode={state.needsCode} notice={state.notice} onSignedIn={() => void look()} />;
}
