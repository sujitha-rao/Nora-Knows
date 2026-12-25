/** Read text aloud with the computer's own voices. */

/** The browser may load its voices late, so wait for them, but not for long. */
function voices(): Promise<SpeechSynthesisVoice[]> {
  const ready = speechSynthesis.getVoices();
  if (ready.length) return Promise.resolve(ready);
  return new Promise((resolve) => {
    /** Go on with whatever voices there are by now. */
    const finish = () => resolve(speechSynthesis.getVoices());
    speechSynthesis.addEventListener("voiceschanged", finish, { once: true });
    setTimeout(finish, 1000);
  });
}

/**
 * Pick a voice for a language code such as "es". Only voices stored on this device count, because
 * others send the text to their maker's servers. For English, prefer an American one.
 */
export function pickVoice<V extends Pick<SpeechSynthesisVoice, "lang" | "localService" | "default">>(
  all: V[],
  language: string,
): V | undefined {
  // Voices for Tagalog may be listed under its other code.
  const code = language.toLowerCase().split(/[-_]/)[0]!; // "es-US" also means "es"
  const codes = code === "tl" ? ["tl", "fil"] : [code];
  const fitting = all.filter((v) => v.localService && codes.includes(v.lang.toLowerCase().split(/[-_]/)[0]!));
  return fitting.find((v) => v.default) ?? fitting.find((v) => /[-_]US$/i.test(v.lang)) ?? fitting[0];
}

/** Stop reading, whoever started it. */
export const hush = () => window.speechSynthesis?.cancel();

/** Read text aloud. Resolves when it ends or is stopped, and fails if no voice fits. */
export async function readAloud(text: string, language: string): Promise<void> {
  const voice = window.speechSynthesis && pickVoice(await voices(), language);
  if (!voice) throw new Error("This device has no voice for that language.");
  hush();
  // Chrome stops long speech part-way, so read one sentence at a time.
  const parts = text.replace(/^[-•] /gm, "").match(/[^.!?。।؟\n]+[.!?。।؟]*/g) ?? [];
  await new Promise<void>((resolve) => {
    const spoken = parts.filter((p) => p.trim()).map((part) => new SpeechSynthesisUtterance(part.trim()));
    if (!spoken.length) return resolve();
    for (const utterance of spoken) {
      utterance.voice = voice;
      utterance.lang = voice.lang;
      utterance.onerror = () => resolve(); // also how the browser reports being stopped
      speechSynthesis.speak(utterance);
    }
    spoken.at(-1)!.onend = () => resolve();
  });
}
