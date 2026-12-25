/** Calendar files, made in the browser and never uploaded. Each holds one all-day event. */

/** What a reminder is called unless the member writes something else. Others may see their calendar. */
export const PLAIN_TITLE = "Nora reminder";

/** The characters that mean something in a calendar file, written so that they don't. */
const escape = (text: string) =>
  text
    // Control characters could end the line and add an event of someone else's making.
    .replace(/[\u0000-\u0008\u000b-\u001f\u007f]/g, " ")
    .replace(/\\/g, "\\\\")
    .replace(/;/g, "\\;")
    .replace(/,/g, "\\,")
    .replace(/\n/g, "\\n");

/** Split a line that is over 75 bytes, as the standard asks, without cutting a character in half. */
export function fold(line: string): string {
  const encoder = new TextEncoder();
  const lines: string[] = [];
  let current = "";
  let size = 0;
  for (const character of line) {
    const bytes = encoder.encode(character).length;
    if (size + bytes > 75) {
      lines.push(current);
      current = " "; // a line that starts with a space carries on the one before
      size = 1;
    }
    current += character;
    size += bytes;
  }
  return [...lines, current].join("\r\n");
}

/** The day after an ISO date. Worked out in UTC, so no clock change can move it. */
const dayAfter = (iso: string) => new Date(Date.parse(`${iso}T00:00:00Z`) + 86_400_000).toISOString().slice(0, 10);

/** When to be reminded, counted from the start of the day itself. Nothing that would already be over. */
export function alerts(daysLeft: number, hour: number): string[] {
  if (daysLeft > 7) return ["-P6DT15H", "-PT15H"]; // 9 in the morning, a week before and the day before
  if (daysLeft > 1) return ["-PT15H"];
  return hour < 17 ? ["-PT6H"] : ["PT8H"]; // 6 this evening, or 8 in the morning of the day itself
}

/** A calendar file with one all-day event. A date with no time stays the same day in every time zone. */
export function calendarFile(title: string, due: string, daysLeft: number, now = new Date(), id: string = crypto.randomUUID()): string {
  const name = escape(title.trim() || PLAIN_TITLE);
  /** 2027-01-12 as 20270112. */
  const compact = (iso: string) => iso.replace(/-/g, "");
  return (
    [
      "BEGIN:VCALENDAR",
      "VERSION:2.0",
      "PRODID:-//Nora Knows//Reminder//EN",
      "CALSCALE:GREGORIAN",
      "BEGIN:VEVENT",
      `UID:${id}`,
      `DTSTAMP:${now.toISOString().replace(/[-:]|\.\d+/g, "")}`,
      `DTSTART;VALUE=DATE:${compact(due)}`,
      `DTEND;VALUE=DATE:${compact(dayAfter(due))}`,
      `SUMMARY:${name}`,
      "TRANSP:TRANSPARENT", // the day still shows as free
      ...alerts(daysLeft, now.getHours()).flatMap((when) => [
        "BEGIN:VALARM",
        "ACTION:DISPLAY",
        `DESCRIPTION:${name}`,
        `TRIGGER:${when}`,
        "END:VALARM",
      ]),
      "END:VEVENT",
      "END:VCALENDAR",
    ]
      .map(fold)
      .join("\r\n") + "\r\n"
  );
}

/** Save text as a file on this device. */
export function saveFile(text: string, name: string, type: string) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([text], { type }));
  link.download = name;
  link.click();
  // Some browsers read the file a moment after the click.
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
