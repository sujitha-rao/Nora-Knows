/** Languages for answers. Names must match `Language` in backend/nora/answers/schemas.py. */

export interface Language {
  name: string;
  /** What speakers of the language call it. */
  own: string;
  code: string;
}

export const LANGUAGES: Language[] = [
  { name: "English", own: "English", code: "en" },
  { name: "Spanish", own: "Español", code: "es" },
  { name: "Polish", own: "Polski", code: "pl" },
  { name: "Chinese", own: "中文", code: "zh" },
  { name: "Korean", own: "한국어", code: "ko" },
  { name: "Tagalog", own: "Tagalog", code: "tl" },
  { name: "Arabic", own: "العربية", code: "ar" },
  { name: "Russian", own: "Русский", code: "ru" },
  { name: "Gujarati", own: "ગુજરાતી", code: "gu" },
  { name: "Urdu", own: "اردو", code: "ur" },
  { name: "Vietnamese", own: "Tiếng Việt", code: "vi" },
  { name: "Italian", own: "Italiano", code: "it" },
  { name: "Hindi", own: "हिन्दी", code: "hi" },
  { name: "French", own: "Français", code: "fr" },
  { name: "Ukrainian", own: "Українська", code: "uk" },
];
