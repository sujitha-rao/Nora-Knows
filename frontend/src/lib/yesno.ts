/** Understand a typed "yes" or "no" while Nora waits for one, in every language she offers. */

/** A whole reply that means the same as pressing the button. Anything longer is a question. */
const YES = new Set([
  "yes", "yes please", "sí", "si", "sí por favor", "tak", "tak proszę", "是", "是的", "好", "好的", "네", "예", "oo", "opo",
  "نعم", "да", "да пожалуйста", "હા", "ہاں", "جی ہاں", "có", "vâng", "sì", "sì grazie", "हाँ", "हां", "जी हाँ", "जी हां",
  "oui", "oui merci", "oui s'il vous plaît", "так", "так будь ласка",
]);
/** "Hindi" alone is left out: it is Tagalog for no, but also the name of a language. */
const NO = new Set([
  "no", "no thanks", "no thank you", "no gracias", "nie", "nie dziękuję", "不", "不是", "不要", "不用", "아니요", "아니오",
  "hindi po", "huwag", "لا", "لا شكرا", "нет", "нет спасибо", "ના", "نہیں", "جی نہیں", "không", "no grazie", "नहीं", "जी नहीं",
  "non", "non merci", "ні", "ні дякую",
]);

/** Which button a typed reply stands for, or null if it is something else. */
export function yesOrNo(text: string): "yes" | "no" | null {
  const words = text
    .normalize("NFC")
    .toLowerCase()
    .replace(/’/g, "'")
    .replace(/[.!,¡。！，،।۔]/g, " ")
    .trim()
    .replace(/\s+/g, " ");
  if (YES.has(words)) return "yes";
  return NO.has(words) ? "no" : null;
}
