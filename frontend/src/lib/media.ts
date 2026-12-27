/** Follows the size of the window. */

import { useCallback, useSyncExternalStore } from "react";

/** The widths where the layout changes. They match styles.css. */
export const PHONE = "(max-width: 860px)";
export const NARROW = "(max-width: 1199px)";

/** Call back whenever the window changes size. */
const onWindowResize = (changed: () => void) => {
  addEventListener("resize", changed);
  return () => removeEventListener("resize", changed);
};
/** The width of the window in pixels, now and after it is resized. */
export const useWindowWidth = () => useSyncExternalStore(onWindowResize, () => innerWidth);

/** Does the window match this query, now and after it is resized? */
export const useMedia = (query: string) =>
  useSyncExternalStore(
    useCallback(
      (changed: () => void) => {
        const list = matchMedia(query);
        list.addEventListener("change", changed);
        return () => list.removeEventListener("change", changed);
      },
      [query],
    ),
    () => matchMedia(query).matches,
  );
