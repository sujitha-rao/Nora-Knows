/** The first page: usernames, the demo button, the access code, signing out and saved dates. */

import { expect, test, type Page } from "@playwright/test";

/** A second copy of the scripted server, which has an access code. */
const LOCKED = "http://127.0.0.1:8124/";
/** The one-click way in. */
const enter = (page: Page) => page.getByRole("button", { name: "Try the demo" });
/** Sign in as the made-up person that the scripted server knows. */
async function signInAsSam(page: Page, password = "made-up-words") {
  await page.getByLabel("Username").fill("Sam Sample");
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.keyboard.press("Enter");
}

test("the first page says what this is, and the keyboard is enough to sign in", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("This is not Aetna's website.")).toBeVisible();
  await expect(page.getByLabel("Your question")).toHaveCount(0);
  await expect(page.getByLabel("Username")).toHaveAttribute("autocomplete", "username");
  const password = page.getByLabel("Password", { exact: true });
  await expect(password).toHaveAttribute("autocomplete", "current-password");
  await expect(page.getByLabel("Username")).toBeFocused();
  await page.keyboard.type("sam sample"); // capitals don't matter in a name
  await page.keyboard.press("Tab");
  await page.keyboard.type("made-up-words");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Show password" })).toBeFocused();
  await page.keyboard.press("Space");
  await expect(password).toHaveAttribute("type", "text");
  await page.keyboard.press("Space");
  await expect(password).toHaveAttribute("type", "password");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Sign in", exact: true })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByText("Signed in as Sam Sample.")).toBeVisible();
  await expect(page.getByLabel("Your question")).toBeVisible();
  await page.reload(); // still signed in
  await expect(page.getByLabel("Your question")).toBeVisible();
});

test("the headline and the picture follow what someone wants to ask about", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator(".lead")).toHaveText("Answers from your handbook, with proof.");
  await expect(page.locator(".scene")).toContainText("How do I get a ride to my doctor?");
  await page.getByRole("button", { name: "Upload your own PDF" }).click();
  await expect(page.locator(".lead")).toHaveText("Answers from your PDF, with proof.");
  await expect(page.locator(".scene")).toContainText("How much notice do I give before I move?");
  // It plays once and then rests, so nothing moves while someone types.
  await expect
    .poll(() => page.evaluate(() => document.getAnimations().filter((a) => a.playState === "running").length), { timeout: 10_000 })
    .toBe(0);
});

test("with motion turned off, everything is in place at once", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await expect(page.locator(".scene-answer")).toHaveCSS("opacity", "1");
  await enter(page).click();
  await page.getByLabel("Your question").fill("How do I get a ride?");
  await page.keyboard.press("Enter");
  await expect(page.locator(".mark").first()).toBeVisible();
  expect(await page.evaluate(() => document.getAnimations().length)).toBe(0);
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
  await expect(page.locator(".lead")).toContainText("Hi Demo, what would you like to know?");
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
  await enter(page).click();
  await expect(page.getByRole("alert")).toContainText("Enter the access code first");
  await expect(code).toBeFocused();
  await code.fill("wrong");
  await enter(page).click();
  await expect(page.getByRole("alert")).toContainText("isn't right");
  await code.fill("made-up-code");
  await enter(page).click();
  await expect(page.getByLabel("Your question")).toBeVisible();
  await page.getByRole("button", { name: "Show chats" }).click();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeInViewport({ ratio: 1 });
  await page.keyboard.press("Escape");
  expect(await page.evaluate(() => document.cookie)).toBe(""); // scripts can't read the session
  await page.context().clearCookies();
  await page.getByLabel("Your question").fill("How do I get a ride?");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("alert")).toContainText("Your sign-in has ended");
  await expect(code).toBeVisible();
  await enter(page).scrollIntoViewIfNeeded();
  await expect(enter(page)).toBeInViewport({ ratio: 1 });
});

test("a wrong password and an unknown name get the same answer, and the demo account is one click", async ({ page }) => {
  await page.goto("/");
  await signInAsSam(page, "not-the-words");
  const alert = page.getByRole("alert");
  await expect(alert).toBeVisible();
  const said = await alert.textContent();
  await page.getByLabel("Username").fill("Nobody Here");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "Sign in", exact: true })).toBeEnabled();
  await expect(alert).toHaveText(said!);
  await enter(page).click();
  await expect(page.getByText("Signed in as Demo.")).toBeVisible();
});

/** Ask for the dates around an appointment, and wait for the card. */
async function planAppointment(page: Page, date: string) {
  await page.getByLabel("Your question").fill(`Help me get ready for my appointment on ${date}`);
  await page.keyboard.press("Enter");
  await expect(page.getByText("Call to book a free ride", { exact: true })).toBeVisible();
}
/** A date some days from now, in Illinois. */
const inDays = (days: number) =>
  new Intl.DateTimeFormat("en-CA", { timeZone: "America/Chicago", year: "numeric", month: "2-digit", day: "2-digit" }).format(
    Date.now() + days * 86_400_000,
  );

test("saved dates come back for the same person only, and can be deleted", async ({ page }) => {
  await page.goto("/");
  await signInAsSam(page);
  await planAppointment(page, inDays(20));
  await page.getByRole("button", { name: "Save on this device" }).click();
  await expect(page.locator(".save-dates").getByText("don't do this on a shared one")).toBeVisible();
  expect(await page.evaluate(() => localStorage.length)).toBe(0); // nothing before the member agrees
  await page.getByRole("button", { name: "Save these dates" }).click();
  await expect(page.getByText("Saved on this device.")).toBeVisible();
  const [key, stored] = (await page.evaluate(() => Object.entries(localStorage)))[0]!;
  expect(key).toMatch(/^nora-dates-/);
  expect(key).not.toMatch(/sam/i);
  for (const item of JSON.parse(stored)) expect(Object.keys(item)).toEqual(["kind", "date"]);

  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByRole("button", { name: "Keep and sign out" }).click();
  await enter(page).click();
  await expect(page.getByText("Signed in as Demo.")).toBeVisible();
  await expect(page.getByText("Welcome back")).toHaveCount(0); // someone else's dates stay hidden
  await planAppointment(page, inDays(20));
  await expect(page.getByRole("button", { name: "Save on this device" })).toHaveCount(0);

  await page.getByRole("button", { name: "Sign out" }).click(); // the demo has nothing saved, so nothing to ask
  let asked = 0;
  await page.route("**/api/{ask,job,web}", (route) => (asked++, route.abort()));
  await signInAsSam(page);
  const back = page.locator(".welcome-back");
  await expect(back.getByRole("heading")).toHaveText("Welcome back, Sam Sample. Here are your saved dates.");
  await expect(back.getByText("20 days left")).toBeVisible();
  expect(asked).toBe(0);
  await back.getByRole("button", { name: "Delete saved dates" }).click();
  await expect(back).toHaveCount(0);
  expect(await page.evaluate(() => localStorage.length)).toBe(0);
});

test("signing out can delete the saved dates, and damaged or old ones do no harm", async ({ page }) => {
  await page.goto("/");
  await signInAsSam(page);
  await planAppointment(page, inDays(20));
  await page.getByRole("button", { name: "Save on this device" }).click();
  await page.getByRole("button", { name: "Save these dates" }).click();
  const put = (value: string) => page.evaluate((v) => localStorage.setItem(Object.keys(localStorage)[0]!, v), value);
  await put(
    JSON.stringify([
      { kind: "appeal", date: inDays(-3) },
      { kind: "hearing", date: inDays(-30) },
      { kind: "<b>made up</b>", date: inDays(5) },
      "nonsense",
    ]),
  );
  await page.reload();
  const back = page.locator(".welcome-back");
  await expect(back.locator("li")).toHaveCount(1);
  await expect(back.locator("li")).toContainText("Passed");
  await expect(back).toContainText("ask what you can still do");
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByRole("button", { name: "Delete and sign out" }).click();
  await expect(enter(page)).toBeVisible();
  expect(await page.evaluate(() => localStorage.length)).toBe(0);

  await signInAsSam(page);
  await planAppointment(page, inDays(20));
  await page.getByRole("button", { name: "Save on this device" }).click();
  await page.getByRole("button", { name: "Save these dates" }).click();
  await put("{not json");
  await page.reload();
  await expect(page.getByLabel("Your question")).toBeVisible();
  await expect(back).toHaveCount(0);
});

test("a browser that blocks storage says so", async ({ page }) => {
  await page.addInitScript(() => {
    Storage.prototype.setItem = Storage.prototype.getItem = () => {
      throw new DOMException("blocked", "SecurityError");
    };
  });
  await page.goto("/");
  await signInAsSam(page);
  await planAppointment(page, inDays(20));
  await page.getByRole("button", { name: "Save on this device" }).click();
  await page.getByRole("button", { name: "Save these dates" }).click();
  await expect(page.getByText("This browser won't let me save.")).toBeVisible();
});

test("the sign-in page fits a narrow phone with wide letters", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 });
  await page.goto(LOCKED);
  await page.addStyleTag({ content: "* { letter-spacing: 0.08em !important; }" });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
  await enter(page).scrollIntoViewIfNeeded();
  await expect(enter(page)).toBeInViewport({ ratio: 1 });
});

for (const [device, width, height] of [["laptop", 1280, 640], ["phone", 390, 664], ["small phone", 375, 620]] as const) {
  test(`on a ${device}, the page says who Nora is and signing in needs no scrolling`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await page.goto("/");
    await expect(page.getByText("Nora is an AI assistant that answers questions about")).toBeInViewport({ ratio: 1 });
    for (const field of ["Username", "Password"]) {
      await expect(page.getByRole("textbox", { name: field, exact: true })).toBeInViewport({ ratio: 1 });
    }
    await expect(page.getByRole("button", { name: "Sign in", exact: true })).toBeInViewport({ ratio: 1 });
    await expect(page.getByRole("button", { name: "Try the demo" })).toBeInViewport({ ratio: 1 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  });
}

test("choosing one's own PDF first opens the upload screen, and signing out starts afresh", async ({ page }) => {
  await page.goto("/");
  const choice = (name: string) => page.getByRole("button", { name });
  await expect(choice("Ask about the Aetna handbook")).toHaveAttribute("aria-pressed", "true");
  await choice("Upload your own PDF").click();
  await expect(page.getByText("a PDF you choose")).toBeVisible();
  await signInAsSam(page); // the same sign-in, sent with the Enter key
  await expect(page.getByRole("heading", { name: "Ask about your own PDF" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Choose a PDF" })).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(choice("Ask about the Aetna handbook")).toHaveAttribute("aria-pressed", "true");
  await enter(page).click();
  await expect(page.locator(".lead")).toContainText("what would you like to know?");
});

test("the demo account opens the upload screen too, where it may upload", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Upload your own PDF" }).click();
  await enter(page).click();
  await expect(page.getByRole("button", { name: "Choose a PDF" })).toBeVisible();
});

/** Change what the server says about uploads, as a hosted copy would. */
async function sessionSays(page: Page, changes: object) {
  await page.route("**/api/session", async (route) => {
    const reply = await route.fetch();
    await route.fulfill({ response: reply, json: { ...(await reply.json()), ...changes } });
  });
}

test("where the demo account can't upload, the page says so before anyone tries", async ({ page }) => {
  await sessionSays(page, { demo_uploads: false, uploads: false });
  await page.goto("/");
  await expect(page.getByText("can't upload PDFs here")).toHaveCount(0);
  await page.getByRole("button", { name: "Upload your own PDF" }).click();
  await expect(page.getByRole("status")).toContainText("The demo account can't upload PDFs here. Sign in with your own");
  await page.getByRole("button", { name: "Try the demo with the handbook" }).click();
  await expect(page.locator(".lead")).toContainText("what would you like to know?");
});

test("with uploads switched off, there is nothing to choose", async ({ page }) => {
  await sessionSays(page, { uploads_offered: false, demo_uploads: false, uploads: false });
  await page.goto("/");
  await expect(enter(page)).toBeVisible();
  await expect(page.getByRole("button", { name: "Upload your own PDF" })).toHaveCount(0);
  await page.getByRole("button", { name: "Try the demo" }).click();
  await expect(page.locator(".lead")).toContainText("what would you like to know?");
  await expect(page.getByRole("button", { name: "Upload your own PDF" })).toHaveCount(0);
});
