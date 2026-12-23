/** Where to get help right now. Shown with every emergency, whatever the model wrote. */

import { say } from "../lib/text";

/** Two links that a phone can call. */
export function Help({ language }: { language: string }) {
  return (
    <p className="help">
      <a href="tel:911">{say(language, "Call 911")}</a>
      <a href="tel:988">{say(language, "Call or text 988")}</a>
    </p>
  );
}
