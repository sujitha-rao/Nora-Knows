/** The first page: a username and password, or one click for the demo account. */

import { useRef, useState, type FormEvent } from "react";
import { api } from "../lib/api";
import { Icon, NoraMark, type IconName } from "./Icon";
import { Scene } from "./Scene";

/** The demo account's name and password. They are public on purpose. */
const DEMO = "demo";
/** What Nora can do, for someone who has never seen her. */
const POINTS: [IconName, string][] = [
  ["mic", "Type, talk or show a letter"],
  ["book", "See the page behind each answer"],
  ["globe", "Ask in your language"],
];

interface Props {
  /** The owner has set an access code as well. */
  needsCode: boolean;
  /** The demo account can be used on this copy. */
  demoAccount: boolean;
  /** Why the member is here again, or what is wrong with the server. */
  notice: string;
  onSignedIn: () => void;
}

/** The password goes only to Nora's own server, which checks it. The page never keeps it. */
export function SignIn({ needsCode, demoAccount, notice, onSignedIn }: Props) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [visible, setVisible] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState(notice);
  const codeBox = useRef<HTMLInputElement>(null);
  const passwordBox = useRef<HTMLInputElement>(null);

  /** Sign in, or say why not. */
  async function signIn(name: string, secret: string) {
    setBusy(true);
    setProblem("");
    try {
      await api.signIn(name, secret, code);
      onSignedIn();
    } catch (error) {
      setProblem((error as Error).message);
      setBusy(false);
      if (name !== DEMO) passwordBox.current?.select();
    }
  }
  /** The form, sent with the button or the Enter key. */
  function submit(event: FormEvent) {
    event.preventDefault();
    void signIn(username, password);
  }
  /** One click, unless a code is still missing. */
  function useDemo() {
    if (needsCode && !code.trim()) {
      setProblem("Enter the access code first.");
      codeBox.current?.focus();
    } else void signIn(DEMO, DEMO);
  }

  return (
    <main className="sign-in">
      <form onSubmit={submit}>
        <h1>
          <NoraMark />
          Nora <span>Knows</span>
        </h1>
        <p className="lead">Your handbook, explained.</p>
        <p>
          Nora is an AI assistant that answers questions about the{" "}
          <strong>Aetna Better Health of Illinois Member Handbook</strong>.
        </p>
        <div className="field">
          <label htmlFor="username">Username</label>
          <input
            id="username"
            value={username}
            maxLength={40}
            autoComplete="username"
            autoCapitalize="none"
            autoCorrect="off"
            spellCheck={false}
            autoFocus
            required
            onChange={(e) => setUsername(e.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="password">Password</label>
          <div className="password">
            <input
              id="password"
              ref={passwordBox}
              type={visible ? "text" : "password"}
              value={password}
              maxLength={128}
              autoComplete="current-password"
              autoCapitalize="none"
              autoCorrect="off"
              spellCheck={false}
              required
              aria-describedby="password-help"
              onChange={(e) => setPassword(e.target.value)}
            />
            <button type="button" aria-pressed={visible} aria-label="Show password" onClick={() => setVisible(!visible)}>
              {visible ? "Hide" : "Show"}
            </button>
          </div>
          <p id="password-help" className="fine">
            This is not Aetna's website. Don't type a password you use for Aetna or anywhere else.
          </p>
        </div>
        {needsCode && (
          <div className="field">
            <label htmlFor="code">Access code</label>
            <input
              id="code"
              ref={codeBox}
              type="password"
              value={code}
              maxLength={200}
              autoComplete="off"
              required
              aria-describedby="code-help"
              onChange={(e) => setCode(e.target.value)}
            />
            <p id="code-help" className="fine">
              From the person who shared Nora with you.
            </p>
          </div>
        )}
        {problem && (
          <p className="notice" role="alert">
            {problem}
          </p>
        )}
        <button className="primary" disabled={busy}>
          {busy ? "Signing in" : "Sign in"}
        </button>
        {demoAccount && (
          <button type="button" disabled={busy} onClick={useDemo}>
            Try the demo, no account needed
          </button>
        )}
        <p className="fine">Demo project, not an official Aetna service. Please use made-up details only.</p>
      </form>
      <div className="showcase">
        <Scene />
        <ul>
          {POINTS.map(([icon, text]) => (
            <li key={text}>
              <Icon name={icon} />
              {text}
            </li>
          ))}
        </ul>
      </div>
    </main>
  );
}
