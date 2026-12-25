/** A button that copies text and briefly says so. */

import { useState } from "react";
import { Icon } from "./Icon";

/** `text` is a function, so it can include edits made just before the click. */
export function CopyButton({ label, text }: { label: string; text: () => string }) {
  const [result, setResult] = useState("");

  /** Copy, then show how it went for two seconds. */
  async function copy() {
    const copied = await navigator.clipboard.writeText(text()).then(() => true, () => false);
    setResult(copied ? "Copied" : "Couldn't copy");
    setTimeout(() => setResult(""), 2000);
  }

  return (
    <button type="button" onClick={copy}>
      <Icon name="copy" />
      <span aria-live="polite">{result || label}</span>
    </button>
  );
}
