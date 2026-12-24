/** The first page: one button for a made-up demo member, and the owner's access code if there is one. */

import { useState, type FormEvent } from "react";
import { api } from "../lib/api";

interface Props {
  needsCode: boolean;
  /** Why the member is here again, or what is wrong with the server. */
  notice: string;
  onSignedIn: () => void;
}

/** Asks for nothing about a real person, so there is nothing here worth stealing. */
export function SignIn({ needsCode, notice, onSignedIn }: Props) {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState(notice);

  /** Sign in, or say why not. */
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setProblem("");
    try {
      // The server may have been fixed or given a code since this page opened, so ask it again.
      await api.signIn(code);
      onSignedIn();
    } catch (error) {
      setProblem((error as Error).message);
      setBusy(false);
    }
  }

  return (
    <main className="sign-in">
      <form onSubmit={submit}>
        <h1>
          Nora <span>Knows</span>
        </h1>
        <p className="lead">Your handbook, explained.</p>
        <p>
          Ask by typing, talking or showing a letter. Nora answers from the Aetna Better Health of Illinois member
          handbook and shows you the page.
        </p>
        {needsCode && (
          <div className="code">
            <label htmlFor="code">Access code</label>
            <input
              id="code"
              type="password"
              value={code}
              maxLength={200}
              autoComplete="off"
              autoFocus
              required
              aria-describedby="code-help"
              onChange={(e) => setCode(e.target.value)}
            />
            <p id="code-help">From the person who shared this demo with you. It isn't a health plan password.</p>
          </div>
        )}
        {problem && (
          <p className="notice" role="alert">
            {problem}
          </p>
        )}
        <button className="primary" disabled={busy}>
          {busy ? "Signing in" : "Continue as demo member"}
        </button>
        <p className="fine">This is a demo with a made-up member. It is not Aetna's website.</p>
      </form>
    </main>
  );
}
