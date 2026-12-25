/** Several chats at once: switching, deleting, and keeping them on the device. */

import { expect, test, type Page } from "@playwright/test";

/** Type a question and send it. */
async function ask(page: Page, question: string) {
  await page.getByLabel("Your question").fill(question);
  await page.keyboard.press("Enter");
}
const newChat = (page: Page) => page.getByRole("button", { name: "New chat", exact: true });
/** Sign in as the made-up person that the scripted server knows. */
async function signIn(page: Page) {
  await page.getByLabel("Username").fill("Sam Sample");
  await page.getByLabel("Password", { exact: true }).fill("made-up-words");
  await page.keyboard.press("Enter");
  await expect(newChat(page)).toBeVisible();
}
/** The chats in the list, by name. */
const listed = (page: Page) => page.locator(".chat-list .title");
/** Go back to a chat. */
const open = (page: Page, title: string) => page.locator(".chat").filter({ hasText: title }).click();
const bubbles = (page: Page) => page.locator(".bubble:visible");
/** Agree to keep chats on this device. */
async function keep(page: Page) {
  await page.getByRole("switch").click();
  await page.getByRole("button", { name: "Keep them here" }).click();
  await expect(page.getByRole("switch")).toBeChecked();
}
/** What this browser has stored for chats, or null. */
const stored = (page: Page) =>
  page.evaluate(() => Object.entries(localStorage).find(([key]) => key.startsWith("nora-chats-"))?.[1] ?? null);

// Wide enough for the list to sit beside the page. Every test fails if the page throws an error.
test.use({ viewport: { width: 1440, height: 900 } });
test.beforeEach(async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  (page as any).errors = errors;
  await page.goto("/");
  await signIn(page);
});
test.afterEach(({ page }) => expect((page as any).errors).toEqual([]));

test("each chat has its own messages, page and history", async ({ page }) => {
  await expect(listed(page)).toHaveCount(0);
  await ask(page, "How do I get a ride?");
  await expect(page.getByText("Rides to appointments are free.")).toBeVisible();
  await newChat(page).click();
  const sent = page.waitForRequest("**/api/ask");
  await ask(page, "Does my plan cover acupuncture?");
  expect((await sent).postDataJSON().history).toEqual([]);
  await expect(listed(page)).toHaveText(["Does my plan cover acupuncture?", "How do I get a ride?"]);
  await expect(page.getByText("Rides to appointments are free.")).toBeHidden();

  await open(page, "How do I get a ride?");
  await expect(page.getByText("Rides to appointments are free.")).toBeVisible();
  await expect(bubbles(page)).toHaveCount(2);
  await expect(page.getByRole("heading", { name: "Page 34 of 51" })).toBeVisible(); // and its page again
  const next = page.waitForRequest("**/api/ask");
  await ask(page, "both");
  expect((await next).postDataJSON().history[0].text).toBe("How do I get a ride?");
});

test("an answer finishes in its own chat while another is on screen", async ({ page }) => {
  let finish = () => {};
  await page.route("**/api/ask", async (route) => {
    await new Promise<void>((done) => (finish = done));
    await route.continue();
  }, { times: 1 });
  await ask(page, "How do I get a ride?");
  await expect(page.locator(".busy")).toBeVisible();
  await newChat(page).click();
  await expect(bubbles(page)).toHaveCount(0);
  await expect(page.locator(".busy")).toBeHidden();
  await expect(page.locator(".chat .when")).toContainText("Checking the handbook");
  await expect(page.getByRole("heading", { name: "Cover" })).toBeVisible();
  finish();
  await expect(page.locator(".chat .when")).toHaveText("New answer");
  await expect(bubbles(page)).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Cover" })).toBeVisible(); // the handbook stays put too
  await open(page, "How do I get a ride?");
  await expect(page.getByText("Rides to appointments are free.")).toBeVisible();
  await expect(page.locator(".chat .when")).toHaveText("Today");
});

test("unsent words and edits to a letter are still there on return", async ({ page }) => {
  await ask(page, "Help me fight this denial. The letter is dated 2026-12-20");
  await page.getByRole("button", { name: "Yes, draft it" }).click();
  await page.locator(".appeal textarea").last().fill("My own version");
  await page.getByLabel("Your question").fill("Half a thought");
  await newChat(page).click();
  await expect(page.getByLabel("Your question")).toHaveValue("");
  await page.getByLabel("Your question").fill("Another half");
  await open(page, "Help me fight");
  await expect(page.locator(".appeal textarea").last()).toHaveValue("My own version");
  await expect(page.getByLabel("Your question")).toHaveValue("Half a thought");
  await open(page, "Not sent: Another half");
  await expect(page.getByLabel("Your question")).toHaveValue("Another half");
});

test("a chat is deleted only after a yes, and a late answer can't bring it back", async ({ page }) => {
  await page.route("**/api/ask", () => {}, { times: 1 }); // never answers
  await ask(page, "How do I get a ride?");
  await page.getByRole("button", { name: "Delete chat: How do I get a ride?" }).click();
  await page.getByRole("button", { name: "Keep it" }).click();
  await expect(listed(page)).toHaveCount(1);
  await page.getByRole("button", { name: "Delete chat: How do I get a ride?" }).click();
  await page.getByRole("button", { name: "Delete chat", exact: true }).click();
  await expect(listed(page)).toHaveCount(0);
  await expect(page.locator(".lead")).toBeVisible();
  await expect(page.getByLabel("Your question")).toBeEnabled();
});

test("nothing is stored until the member agrees, and turning it off deletes it", async ({ page }) => {
  await ask(page, "How do I get a ride?");
  await expect(page.getByText("Rides to appointments are free.")).toBeVisible();
  await page.getByRole("switch").click();
  await page.getByRole("button", { name: "Don't keep them" }).click();
  await page.waitForTimeout(600); // longer than it waits before saving
  expect(await page.evaluate(() => localStorage.length)).toBe(0);

  await keep(page);
  expect(await stored(page)).toContain("Rides to appointments are free.");
  expect(await page.evaluate(() => Object.keys(localStorage).join())).not.toMatch(/sam/i);
  await newChat(page).click();
  await ask(page, "Does my plan cover acupuncture?");
  await expect(page.getByText("doesn't mention acupuncture")).toBeVisible();
  await page.reload(); // at once, before the usual wait
  await expect(listed(page)).toHaveText(["Does my plan cover acupuncture?", "How do I get a ride?"]);
  await expect(page.locator(".lead")).toBeVisible(); // it opens on an empty chat
  await open(page, "Does my plan cover acupuncture?");
  await expect(page.getByText("doesn't mention acupuncture")).toBeVisible();
  await page.getByRole("button", { name: "Delete chat: Does my plan" }).click();
  await page.getByRole("button", { name: "Delete chat", exact: true }).click();
  expect(await stored(page)).not.toContain("acupuncture");

  await page.getByRole("switch").click();
  await expect(page.getByRole("switch")).not.toBeChecked();
  expect(await stored(page)).toBeNull();
  await expect(listed(page)).toHaveCount(1); // still here in this tab
});

test("kept chats stay with their owner, and signing out can delete them", async ({ page }) => {
  await ask(page, "How do I get a ride?");
  await keep(page);
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("dialog")).toContainText("Your chats are saved in this browser.");
  await page.getByRole("button", { name: "Keep and sign out" }).click();
  await page.getByRole("button", { name: "Try the demo" }).click();
  await expect(page.getByText("Chats on the demo account are cleared")).toBeVisible();
  await expect(page.getByRole("switch")).toHaveCount(0);
  await expect(listed(page)).toHaveCount(0);
  await page.getByRole("button", { name: "Sign out" }).click();
  await signIn(page);
  await expect(listed(page)).toHaveText(["How do I get a ride?"]);
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByRole("button", { name: "Delete and sign out" }).click();
  await expect(page.getByLabel("Username")).toBeVisible();
  expect(await page.evaluate(() => localStorage.length)).toBe(0);
});

test("another tab's chats are not lost, and damaged ones do no harm", async ({ page, context }) => {
  await ask(page, "How do I get a ride?");
  await expect(page.getByText("Rides to appointments are free.")).toBeVisible();
  await keep(page);
  const other = await context.newPage();
  await other.goto("/");
  await ask(other, "Does my plan cover acupuncture?");
  await expect(other.getByText("doesn't mention acupuncture")).toBeVisible();
  await expect.poll(() => stored(other)).toContain("acupuncture");
  await ask(page, "both"); // this tab doesn't know about the other chat
  await expect.poll(async () => (await stored(page))!.includes('"both"')).toBe(true);
  expect(await stored(page)).toContain("acupuncture");
  // Turned off in one tab, it must not start again from the other.
  await other.getByRole("switch").click();
  await ask(page, "How do I get a ride?");
  await expect(page.getByRole("switch")).not.toBeChecked();
  expect(await stored(page)).toBeNull();

  await keep(page);
  await page.evaluate(() => {
    const key = Object.keys(localStorage)[0]!;
    localStorage.setItem(key, '{"format":1,"chats":[{"id":"x","updated":9e12,"messages":[{"id":1}]},7]}');
  });
  await other.reload();
  await expect(other.locator(".lead")).toBeVisible();
  await expect(listed(other)).toHaveCount(0);
});

test("on a phone the list covers the page, and closes with Escape, a tap beside it or a choice", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  const show = page.getByRole("button", { name: "Show chats" });
  const list = page.getByRole("navigation", { name: "Chats" }).locator(".panel");
  await expect(list).toBeHidden(); // it was open beside the page, and must not cover it now
  await ask(page, "How do I get a ride?");
  await show.click();
  await expect(list).toBeVisible();
  await expect(page.locator("main")).toHaveAttribute("inert", "");
  await page.keyboard.press("Escape");
  await expect(list).toBeHidden();
  await expect(show).toBeFocused();
  await show.click();
  await page.locator(".scrim").click({ position: { x: 380, y: 400 } });
  await expect(list).toBeHidden();
  await show.click();
  await newChat(page).click();
  await expect(list).toBeHidden();
  await expect(page.locator(".lead")).toBeVisible();
  await show.click();
  await open(page, "How do I get a ride?");
  await expect(list).toBeHidden();
  await expect(page.getByText("Rides to appointments are free.")).toBeVisible();
});

test("the page works with motion turned off", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.reload();
  await expect(page.locator(".cards button").first()).toBeVisible();
  await ask(page, "How do I get a ride?");
  await expect(page.getByText("Rides to appointments are free.")).toBeVisible();
  expect(await page.evaluate(() => document.getAnimations().length)).toBe(0);
});
