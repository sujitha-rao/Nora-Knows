/** Keeping a service during an appeal can cost money, so the voice model must be told. */

import { expect, test } from "@playwright/test";

import type { DeadlineCard } from "../../src/lib/api";
import { deadlineSummary } from "../../src/lib/conversation";

const NOTE = "You may have to pay for the services if you do not win.";

/** A card with the one step that keeps a service going. */
const card = (status: "open" | "passed") =>
  ({
    letter_type: "appeal_decision_notice",
    letter_date: "2026-12-10",
    letter_date_text: "Thursday, December 10, 2026",
    counted_from: "printed",
    deadlines: [{ key: "hearing_keep_services", title: "Keep your services", status, due_text: "Sunday, December 20, 2026", note: NOTE }],
  }) as unknown as DeadlineCard;

test("due dates read aloud say that a kept service may have to be paid for", () => {
  expect(deadlineSummary(card("open"))).toContain(NOTE);
  expect(deadlineSummary(card("passed"))).not.toContain(NOTE); // it can no longer be kept
});
