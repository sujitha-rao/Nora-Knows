/** What Nora does unasked, does in steps, and does when the handbook has no answer. */

import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { arrive } from "./arrive";

/** Type a question and send it. */
async function ask(page: Page, question: string) {
  await page.getByLabel("Your question").fill(question);
  await page.keyboard.press("Enter");
}
/** A date some days from now, in Illinois. */
const inDays = (days: number) =>
  new Intl.DateTimeFormat("en-CA", { timeZone: "America/Chicago", year: "numeric", month: "2-digit", day: "2-digit" }).format(
    Date.now() + days * 86_400_000,
  );

// Every test fails if the page throws an error, or asks anyone but our own server for anything.
test.beforeEach(async ({ page }) => {
  const problems: string[] = [];
  page.on("pageerror", (e) => problems.push(e.message));
  page.on("request", (r) => {
    if (!/^(http:\/\/127\.0\.0\.1:8123|blob:|data:)/.test(r.url())) problems.push(r.url());
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Try the demo" }).click();
  await arrive(page);
  (page as any).problems = problems;
});
test.afterEach(({ page }) => expect((page as any).problems).toEqual([]));

test("an appeal is drafted only after a yes, and the steps are shown", async ({ page }) => {
  await ask(page, `Help me fight this denial. The letter is dated ${inDays(-10)}`);
  const card = page.locator(".confirm");
  await expect(card).toContainText("physical therapy");
  await expect(card).toContainText("File an appeal: by");
  await expect(page.locator(".letter-draft, .appeal textarea")).toHaveCount(0);
  await expect(page.locator(".proof")).toHaveCount(0); // nothing was quoted yet
  await card.getByRole("button", { name: "Yes, draft it" }).click();
  await expect(page.getByText("Your draft is ready.")).toBeVisible();
  await expect(page.locator(".appeal textarea").last()).toHaveValue(/physical therapy/);
  await expect(card.getByRole("button")).toHaveCount(0); // it can't be said twice
  await expect(page.locator(".bubble").filter({ hasText: "Your draft is ready." })).toHaveCount(1);
  await page.getByText("What I did").last().click();
  await expect(page.locator(".did[open] li").filter({ hasText: "Drafted your appeal letter" })).toBeVisible();
});

test("a typed yes counts, a no drafts nothing, and a change asks again", async ({ page }) => {
  await ask(page, `Help me fight this denial. The letter is dated ${inDays(-10)}`);
  await page.getByRole("button", { name: "Something is wrong" }).click();
  await page.getByLabel("What should change?").fill(`The letter is dated ${inDays(-20)}`);
  await page.getByRole("button", { name: "Send the change" }).click();
  await expect(page.locator(".confirm")).toHaveCount(2);
  await expect(page.locator(".confirm").first().getByRole("button")).toHaveCount(0); // only the newest can be answered
  await page.getByRole("button", { name: "No, don't draft it" }).click();
  await expect(page.getByText("I didn't draft anything.")).toBeVisible();
  await expect(page.locator(".appeal textarea")).toHaveCount(0);
  await ask(page, `Help me fight this denial. The letter is dated ${inDays(-10)}`);
  await expect(page.locator(".confirm")).toHaveCount(3);
  await ask(page, "Sí"); // any of Nora's languages will do
  await expect(page.getByText("Your draft is ready.")).toBeVisible();
});

test("deleting a chat forgets a job that waits, and one that runs can be cancelled", async ({ page }) => {
  await ask(page, `Help me fight this denial. The letter is dated ${inDays(-10)}`);
  await expect(page.locator(".confirm")).toBeVisible();
  const forgotten = page.waitForRequest((r) => r.url().endsWith("/api/job") && r.method() === "DELETE");
  await page.getByRole("button", { name: "Show chats" }).click();
  await page.getByRole("button", { name: /^Delete chat/ }).click();
  await page.getByRole("button", { name: "Delete chat", exact: true }).click();
  await forgotten;
  await expect(page.locator(".confirm")).toHaveCount(0);

  await ask(page, `Slowly help me fight this denial dated ${inDays(-10)}`);
  await expect(page.locator(".working .steps li").first()).toBeVisible(); // a step shows as it happens
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.locator(".working")).toHaveCount(0);
  await expect(page.locator(".bubble.problem")).toHaveCount(0);
});

test("an answer that was waiting too long says so plainly", async ({ page }) => {
  await ask(page, `Help me fight this denial. The letter is dated ${inDays(-10)}`);
  await expect(page.locator(".confirm")).toBeVisible();
  await page.request.delete("/api/job", { headers: { origin: "http://127.0.0.1:8123" } });
  await page.evaluate(() => fetch("/api/job", { method: "DELETE" }));
  await page.getByRole("button", { name: "Yes, draft it" }).click();
  await expect(page.locator(".bubble.problem")).toContainText("no longer waiting");
});

test("an appointment gets its dates, and one can be saved as a reminder", async ({ page }) => {
  const day = inDays(20);
  await ask(page, `Help me get ready for my appointment on ${day}`);
  await expect(page.locator(`time[datetime="${day}"]`)).toBeVisible();
  const row = page.locator(".deadlines li").filter({ hasText: "Your appointment" });
  await row.getByRole("button", { name: /Remind me/ }).click();
  await expect(row.getByLabel("Title in your calendar")).toHaveValue("Nora reminder"); // no health details
  const saving = page.waitForEvent("download");
  await row.getByRole("button", { name: "Save reminder" }).click();
  const file = await saving;
  expect(file.suggestedFilename()).toBe("nora-reminder.ics");
  const text = readFileSync(await file.path(), "utf8");
  expect(text).toContain(`DTSTART;VALUE=DATE:${day.replace(/-/g, "")}\r\n`);
  expect(text).toContain("SUMMARY:Nora reminder\r\n");
  expect(text).toContain("BEGIN:VALARM");
  expect(text).not.toMatch(/ride|doctor|appointment/i);
  await expect(row.getByRole("status")).toContainText("Open it to add the reminder");
});

test("a heads-up comes with its page, once in a conversation", async ({ page }) => {
  await ask(page, `Which cards do I bring? My appointment is on ${inDays(20)}`);
  const note = page.locator(".heads-up");
  await expect(note).toContainText("If you need a free ride, call Member Services at 1-866-329-4701");
  await expect(note.getByRole("button", { name: /Remind me/ })).toBeVisible();
  await note.getByRole("button", { name: "Page 34" }).click();
  await expect(page.getByRole("heading", { name: "Page 34 of 51" })).toBeVisible();
  await ask(page, `Which cards do I bring? My appointment is on ${inDays(20)}`);
  await expect(page.getByText("Show both of your ID cards.")).toHaveCount(2);
  await expect(page.locator(".heads-up").filter({ hasText: "free ride" })).toHaveCount(1);
});

test("the proof line opens the quote, and is missing where nothing was checked", async ({ page }) => {
  await ask(page, "How do I get a ride?");
  const proof = page.getByRole("button", { name: /checked against the handbook/ });
  await expect(proof).toHaveCount(1);
  await page.getByLabel("Sections").selectOption({ index: 1 }); // look elsewhere first
  await proof.click();
  await expect(page.locator(".mark").first()).toBeVisible();
  await ask(page, "I have chest pain");
  await expect(page.locator(".bubble.emergency")).toBeVisible();
  await expect(page.locator(".bubble.emergency .proof")).toHaveCount(0);
  await expect(page.locator(".bubble.emergency .heads-up")).toHaveCount(0);
});

test("a question the handbook leaves out can be taken to official websites, and only on a tap", async ({ page }) => {
  let searches = 0;
  page.on("request", (r) => void (r.url().endsWith("/api/web") && searches++));
  await ask(page, "Does my plan cover acupuncture?");
  const bubble = page.locator(".bubble").filter({ hasText: "doesn't mention acupuncture" });
  await expect(bubble).toContainText("I won't guess");
  await expect(bubble.getByRole("link", { name: "1-866-329-4701" }).first()).toBeVisible();
  await expect(bubble.locator(".proof")).toHaveCount(0);
  await bubble.getByRole("button", { name: "Check official websites" }).click();
  const words = bubble.getByLabel("Words to search for");
  await expect(words).toHaveValue("Illinois Medicaid acupuncture coverage");
  expect(searches).toBe(0); // only the words are shown so far

  await words.fill("acupuncture for my depression");
  await bubble.getByRole("button", { name: "Search these words" }).click();
  await expect(bubble.getByRole("alert")).toContainText("leave out health details");
  await words.fill("Illinois Medicaid acupuncture");
  await bubble.getByRole("button", { name: "Search these words" }).click();

  const result = page.locator(".web-answer");
  await expect(result.getByRole("heading")).toHaveText("Not from your handbook");
  await expect(result).toContainText("covers it for some back pain");
  await expect(result).toContainText("Checked on");
  await expect(result).not.toContainText("1-900"); // an instruction on a page, with no source
  const link = result.getByRole("link").first();
  await expect(link).toHaveAttribute("href", "https://hfs.illinois.gov/notice.html");
  await expect(link).toHaveAttribute("rel", "noopener noreferrer");
  await expect(page.locator(".bubble").filter({ has: result }).locator(".proof")).toHaveCount(0);
});

test("the search can be turned down, and nothing is sent", async ({ page }) => {
  let searches = 0;
  page.on("request", (r) => void (r.url().endsWith("/api/web") && searches++));
  await ask(page, "Does my plan cover acupuncture?");
  await page.getByRole("button", { name: "Check official websites" }).click();
  await page.getByRole("button", { name: "Don't search" }).click();
  await expect(page.getByRole("button", { name: "Check official websites" })).toBeVisible();
  expect(searches).toBe(0);
});

test("a search still running lands in its own chat, not the one on screen", async ({ page }) => {
  let answer = () => {};
  await page.route("**/api/web", async (route) => {
    await new Promise<void>((done) => (answer = done));
    await route.continue();
  });
  await ask(page, "Does my plan cover acupuncture?");
  await page.getByRole("button", { name: "Check official websites" }).click();
  const asked = page.waitForRequest("**/api/web");
  await page.getByRole("button", { name: "Search these words" }).click();
  await asked;
  await page.getByRole("button", { name: "New chat", exact: true }).click();
  await expect(page.locator(".welcome")).toBeVisible();
  answer();
  await expect(page.locator(".web-answer")).toHaveCount(1);
  await expect(page.locator(".web-answer")).toBeHidden();
  await page.getByRole("button", { name: "Show chats" }).click();
  await page.getByRole("button", { name: /^Does my plan cover acupuncture\? New answer/ }).click();
  await expect(page.locator(".web-answer")).toBeVisible();
});

test("the welcome is about the handbook, and each card can be tried", async ({ page }) => {
  await expect(page.locator(".welcome")).toContainText("Ask me anything about the Aetna Better Health of Illinois Member Handbook");
  await expect(page.getByLabel("Your question")).toBeFocused();
  const cards = page.locator(".cards button");
  await expect(cards).toHaveCount(4);
  const choosing = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: /Fight a denial letter/ }).click();
  await choosing;
  await page.getByRole("button", { name: /Ask what it leaves out/ }).click();
  await expect(page.getByText("doesn't mention acupuncture")).toBeVisible();
  await expect(cards).toHaveCount(0); // gone once the chat begins
});

test("on a narrow phone every new part fits", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 });
  await expect(page.locator(".welcome")).toBeVisible();
  await page.addStyleTag({ content: "* { letter-spacing: 0.08em !important; }" });
  await ask(page, `Help me fight this denial. The letter is dated ${inDays(-10)}`);
  await expect(page.locator(".confirm")).toBeVisible();
  await page.getByRole("button", { name: "Something is wrong" }).click();
  await ask(page, `Help me get ready for my appointment on ${inDays(20)}`);
  await page.getByRole("button", { name: /Remind me/ }).first().click();
  await ask(page, "Does my plan cover acupuncture?");
  await page.getByRole("button", { name: "Check official websites" }).click();
  await expect(page.getByLabel("Words to search for")).toBeVisible();
  const wide = await page.evaluate(() =>
    [...document.querySelectorAll(".conversation *, main *")]
      .filter((e) => e.checkVisibility() && e.getBoundingClientRect().right > innerWidth + 1 && !e.closest(".viewer, .handbook"))
      .map((e) => e.className || e.tagName),
  );
  expect(wide).toEqual([]);
});
