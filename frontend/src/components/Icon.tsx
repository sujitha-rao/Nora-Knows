/** The small line drawings used on buttons, and Nora's own mark. */

/** Each drawing is one path on a 24 by 24 grid. */
const PATHS = {
  menu: "M4 5h16v14H4zM9.5 5v14",
  plus: "M12 5v14M5 12h14",
  close: "M6 6l12 12M18 6L6 18",
  trash: "M4.5 7h15M9.5 7V4.5h5V7M6.5 7l.8 12.5h9.4L17.500 7M10.200 11v5M13.800 11v5",
  mic: "M12 3.500a2.700 2.700 0 0 1 2.700 2.700v5a2.700 2.700 0 0 1-5.400 0v-5A2.700 2.700 0 0 1 12 3.500zM6 11a6 6 0 0 0 12 0M12 17v3.500",
  camera: "M3.500 8h4l1.500-2.500h6L16.500 8h4v11h-17zM12 10.200a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
  upload: "M12 15.500V4.500M7.500 9L12 4.500 16.500 9M4.500 15v4.500h15V15",
  send: "M12 19V5M6 11l6-6 6 6",
  print: "M7 8.500V4h10v4.500M7 16.500H4v-8h16v8h-3M7 13.500h10V20H7z",
  book: "M12 6.500C10 5 7 4.500 3.500 4.500v13.500c3.500 0 6.500.5 8.500 2 2-1.500 5-2 8.500-2V4.500C17 4.500 14 5 12 6.500zM12 6.500V20",
  leave: "M14 4.500H5v15h9M10 12h10.500M17 8.500l3.500 3.500-3.500 3.500",
  sound: "M4 9.500v5h3.500L12 18.500v-13L7.500 9.500zM15.500 9a4 4 0 0 1 0 6M18 6.500a8 8 0 0 1 0 11",
  copy: "M9 9h10.500v10.500H9zM15 9V4.500H4.500V15H9",
  calendar: "M4 6h16v14H4zM4 10.500h16M8.500 3.500v4M15.500 3.500v4",
  letter: "M6 3.500h8.500L18.500 7.500v13H6zM14 3.500V8h4.500M9 12.500h6.500M9 16h6.500",
  search: "M10.500 4.500a6 6 0 1 0 0 12 6 6 0 0 0 0-12zM15 15l5 5",
  up: "M6 14.500l6-6 6 6",
  down: "M6 9.500l6 6 6-6",
  enlarge: "M14 4.5h5.5V10M19.5 4.5L13.500 10.500M10 19.500H4.500V14M4.500 19.500l6-6",
  shrink: "M19.500 10H14V4.500M14 10l6-6M4.500 14H10v5.500M10 14l-6 6",
  globe: "M12 3.500a8.500 8.500 0 1 0 0 17 8.500 8.500 0 0 0 0-17zM3.500 12h17M12 3.500c5 5 5 12 0 17M12 3.500c-5 5-5 12 0 17",
  arrow: "M5 12h14M13 6l6 6-6 6",
  shield: "M12 3.500l7.500 2.500v5.500c0 4.500-3 7.500-7.500 9-4.500-1.500-7.500-4.500-7.500-9V6zM8.500 12l2.500 2.500 4.500-5",
} as const;

export type IconName = keyof typeof PATHS;

/**
 * A drawing beside words, or on a button that has its own label. Screen readers skip it.
 * Every line counts as 1 long, so the style sheet can draw it like a pen would.
 */
export const Icon = ({ name }: { name: IconName }) => (
  <svg className="icon" viewBox="0 0 24 24" aria-hidden="true">
    <path d={PATHS[name]} pathLength={1} />
  </svg>
);

/** Nora's mark: an N with a line of highlighter through it. */
export const NoraMark = () => (
  <svg className="nora-mark" viewBox="0 0 32 32" aria-hidden="true">
    <rect className="mark-tile" width="32" height="32" rx="10" />
    <rect className="mark-line" x="6" y="17" width="20" height="6" rx="1" />
    <path d="M10 23V9l12 14V9" />
  </svg>
);
