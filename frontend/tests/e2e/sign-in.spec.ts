/** The first page: the demo button, the access code and signing out. */

import { expect, test, type Page } from "@playwright/test";

/** A second copy of the scripted server, which has an access code. */
const LOCKED = "http://127.0.0.1:8124/";
/** The only button on the first page. */
const enter = (page: Page) => page.getByRole("button", { name: "Continue as demo member" });

test("the first page says what this is and asks for nothing personal", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("It is not Aetna's website.")).toBeVisible();
  await expect(page.locator("input")).toHaveCount(0);
  await expect(page.getByLabel("Your question")).toHaveCount(0);
  await page.keyboard.press("Tab");
  await expect(enter(page)).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByLabel("Your question")).toBeVisible();
  await page.reload(); // still signed in
  await expect(page.getByLabel("Your question")).toBeVisible();
});

test("signing out clears the conversation and turns the camera off", async ({ page }) => {
  await page.goto("/");
  await enter(page).click();
  await page.getByRole("button", { name: "Show a letter" }).click();
  await expect(page.locator("video")).toBeVisible();
  const track = await page.evaluateHandle(
    () => (document.querySelector("video")!.srcObject as MediaStream).getVideoTracks()[0]!,
  );
  await page.getByLabel("Your question").fill("How do I get a ride?");
  await page.keyboard.press("Enter");
  await expect(page.getByText("Rides to appointments are free.")).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(enter(page)).toBeVisible();
  expect(await track.evaluate((t) => t.readyState)).toBe("ended");
  await enter(page).click();
  await expect(page.locator(".lead")).toContainText("Got a letter");
  await expect(page.locator(".bubble")).toHaveCount(0);
});

test("signing out ends a call that is still connecting", async ({ page }) => {
  let answer = () => {};
  await page.route("**/api/live", async (route) => {
    await new Promise<void>((done) => (answer = done));
    await route.fulfill({ json: { id: "call_7", sdp: "", max_seconds: 300 } });
  });
  await page.goto("/");
  await enter(page).click();
  const asked = page.waitForRequest("**/api/live");
  await page.getByRole("button", { name: "Talk" }).click();
  await asked;
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(enter(page)).toBeVisible();
  const closed = page.waitForRequest("**/api/live/end");
  answer();
  expect((await closed).postDataJSON()).toEqual({ id: "call_7" });
});

test("an access code is needed, and a lost session returns to the first page", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 700 });
  await page.goto(LOCKED);
  const code = page.getByLabel("Access code");
  await expect(code).toBeFocused();
  await code.fill("wrong");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("alert")).toContainText("That code isn't right");
  await code.fill("made-up-code");
  await page.keyboard.press("Enter");
  await expect(page.getByLabel("Your question")).toBeVisible();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeInViewport({ ratio: 1 });
  expect(await page.evaluate(() => document.cookie)).toBe(""); // scripts can't read the session
  await page.context().clearCookies();
  await page.getByLabel("Your question").fill("How do I get a ride?");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("alert")).toContainText("Your sign-in has ended");
  await expect(code).toBeVisible();
  await expect(enter(page)).toBeInViewport({ ratio: 1 });
});
