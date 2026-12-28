/** The layout of the controls above the handbook: two rows, and a tip that goes away once it is used. */

import { expect, test, type Page } from "@playwright/test";
import { arrive } from "./arrive";

/** Go through the first page. The scripted server has no access code. */
const signIn = (page: Page) => page.getByRole("button", { name: "Try the demo" }).click();

/** Pick a section from the drop-down list. */
const openSection = (page: Page, number: number) =>
  page.getByLabel("Sections").selectOption({ label: `Section ${number} (page ${number})` });

/** Is this handbook page in the visible part of the pane? */
const inView = (page: Page, number: number) => expect(page.locator(`[data-page="${number + 2}"]`)).toBeInViewport();

test.beforeEach(async ({ page }) => {
  await page.goto("/");
  await signIn(page);
  await arrive(page);
});

/** How many rows a set of controls takes up. Things on one row share the same middle. */
const rowsOf = async (page: Page, selector: string) => {
  const middles = await page.locator(selector).evaluateAll((all) =>
    all.map((one) => one.getBoundingClientRect()).filter((r) => r.width > 1).map((r) => Math.round((r.top + r.bottom) / 2)));
  return middles.filter((y, i) => middles.findIndex((other) => Math.abs(other - y) < 4) === i).length;
};

test("the controls above the handbook take two rows, in any width", async ({ page }) => {
  const controls = ".handbook header > :not(label), .page-tools > button, .find > :is(input, button)";
  for (const width of [1280, 1000, 861]) {
    await page.setViewportSize({ width, height: 760 });
    await expect.poll(() => rowsOf(page, controls)).toBe(2);
  }
  await page.getByRole("button", { name: "Maximize" }).click();
  await expect.poll(() => rowsOf(page, controls)).toBe(2);
  await page.keyboard.press("Escape");
  // On a phone too, where the handbook is a screen of its own and needs no Maximize.
  await page.setViewportSize({ width: 375, height: 760 });
  await page.getByRole("button", { name: "Handbook", exact: true }).click();
  await expect.poll(() => rowsOf(page, controls)).toBe(2);
  await expect(page.getByRole("button", { name: "Summarize this section" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
});

test("the tip goes away once someone asks from the page, and the words stay put", async ({ page }) => {
  const tip = page.getByText("Click a sentence or picture, or drag across words, to ask Nora.");
  await expect(tip).toBeVisible();
  await openSection(page, 34);
  await inView(page, 34);
  const words = page.locator(".text-layer").getByText("two (2) business days in advance");
  const before = (await words.boundingBox())!;
  await words.click();
  await expect(page.getByRole("button", { name: "Explain this" })).toBeVisible();
  await expect(tip).toHaveCount(0);
  expect(Math.abs((await words.boundingBox())!.y - before.y)).toBeLessThan(2);
  // It stays away after a reload, and nothing is put on the device to do that.
  await page.reload(); // still signed in
  await expect(page.getByLabel("Sections")).toBeVisible();
  await expect(tip).toHaveCount(0);
  expect(await page.evaluate(() => localStorage.length)).toBe(0);
});

test("the split between the conversation and the PDF can be dragged, and both stay usable", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const edge = page.getByRole("separator", { name: "Resize the conversation and the PDF" });
  const widthOf = async (part: string) => Math.round((await page.locator(part).boundingBox())!.width);
  /** Drag the edge sideways to a place in the window. */
  const dragTo = async (x: number) => {
    await edge.hover(); // waits until nothing is moving or in the way
    await page.mouse.down();
    await page.mouse.move(x, 450, { steps: 8 });
    await page.mouse.up();
  };
  await expect(page.getByRole("heading", { name: "Cover" })).toBeVisible();
  await page.getByRole("button", { name: "Show chats" }).click();
  await expect(page.locator(".sidebar")).toHaveCSS("width", "240px"); // fully open
  await openSection(page, 34);
  await inView(page, 34);
  const [chat, pdf] = [await widthOf("main"), await widthOf("aside")];

  await dragTo(700);
  await expect.poll(() => widthOf("aside")).toBeGreaterThan(pdf + 80);
  await expect(page.locator("main")).toHaveJSProperty("offsetWidth", chat + pdf - (await widthOf("aside")));
  await inView(page, 34); // the page being read stays in view

  // At both ends there is still room to ask, and the controls above the PDF keep their two rows.
  for (const [x, narrow] of [[20, "main"], [1430, "aside"]] as const) {
    await dragTo(x);
    await expect.poll(() => widthOf(narrow)).toBeLessThan(395);
    expect(await widthOf(narrow)).toBeGreaterThan(320);
    expect(await rowsOf(page, ".handbook header > :not(label), .page-tools > button, .find > :is(input, button)")).toBe(2);
    expect(await page.locator(narrow).evaluate((e) => e.scrollWidth - e.clientWidth)).toBeLessThanOrEqual(12);
    await expect(page.getByLabel("Your question")).toBeInViewport({ ratio: 1 });
  }

  // The keyboard moves it too, and a narrower chat list leaves the limits alone.
  await edge.focus();
  await page.keyboard.press("Home");
  await expect(edge).toHaveAttribute("aria-valuenow", "410");
  await page.keyboard.press("ArrowRight");
  await expect(edge).toHaveAttribute("aria-valuenow", "430");
  await page.getByRole("button", { name: "Hide chats" }).click();
  await expect.poll(() => widthOf("main")).toBeGreaterThanOrEqual(420); // the share grows with the room

  // Maximizing still covers everything, and the split is the same afterwards.
  await expect(page.locator(".sidebar")).toHaveCSS("width", "72.25px"); // fully closed
  const kept = await widthOf("main");
  await page.getByRole("button", { name: "Maximize" }).click();
  await expect.poll(() => widthOf("aside")).toBe(1440);
  await page.keyboard.press("Escape");
  await expect.poll(() => widthOf("main")).toBe(kept);

  await edge.dblclick();
  await page.getByRole("button", { name: "Show chats" }).click();
  await expect.poll(async () => Math.abs((await widthOf("main")) - chat)).toBeLessThan(3);
  await page.setViewportSize({ width: 390, height: 800 });
  await expect(edge).toBeHidden();
  expect(await widthOf("main")).toBe(390);
});
