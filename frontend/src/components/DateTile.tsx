/** A date drawn like a page of a calendar. */

import { formatDate } from "../lib/text";

interface Props {
  due: string;
  /** The year is shown only when it isn't this one. */
  thisYear: string;
  language: string;
}

/** The month above the day, with the weekday below. */
export function DateTile({ due, thisYear, language }: Props) {
  /** One part of the date, in the member's language. */
  const part = (style: Intl.DateTimeFormatOptions) => formatDate(due, language, style);
  const year = due.slice(0, 4);
  return (
    <time dateTime={due}>
      <span>{part({ month: "short" })}</span>
      <strong>{Number(due.slice(8))}</strong>
      <span>
        {part({ weekday: "short" })}
        {year !== thisYear && `, ${year}`}
      </span>
    </time>
  );
}
