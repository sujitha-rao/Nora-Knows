/** What a member can do on the page, in a real browser with a scripted OpenAI. */

import { expect, test, type Page } from "@playwright/test";

/** The smallest possible PNG. The scripted OpenAI ignores what is in it. */
const PIXEL = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
  "base64",
);
/** Choose a photo of a letter. */
const upload = (page: Page) =>
  page.getByTestId("photo-input").setInputFiles({ name: "letter.png", mimeType: "image/png", buffer: PIXEL });

// Every test fails if the page throws an error, whatever else it checks.
test.beforeEach(async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  (page as any).errors = errors;
});
test.afterEach(({ page }) => expect((page as any).errors).toEqual([]));

test("a typed question opens the handbook at the highlighted quote", async ({ page }) => {
  await page.getByLabel("Your question").fill("How do I get a ride?");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByText("Rides to appointments are free.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Page 34 of 51" })).toBeVisible();
  await expect(page.locator(".mark").first()).toBeVisible();
});

test("a letter photo gives due dates that follow a corrected date", async ({ page }) => {
  await upload(page);
  await expect(page.getByText("The plan stopped your physical therapy.")).toBeVisible();
  await expect(page.getByText("2 days left", { exact: true })).toBeVisible();
  await page.getByLabel("Date on the letter").fill("2026-01-02");
  await expect(page.locator('time[datetime="2026-03-03"]')).toBeVisible();
  await page.getByLabel("What the letter says").selectOption("appeal_decision_notice");
  await expect(page.locator('time[datetime="2026-05-02"]')).toBeVisible();
  await page.getByRole("button", { name: "120-day rule, page 47" }).click();
  await expect(page.getByRole("heading", { name: "Page 47 of 51" })).toBeVisible();
});

test("the camera reads a letter", async ({ page }) => {
  await page.getByRole("button", { name: "Show a letter" }).click();
  await page.waitForFunction(() => (document.querySelector("video")?.videoWidth ?? 0) > 0);
  await page.getByRole("button", { name: "Read this letter" }).click();
  await expect(page.getByText("File an appeal", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Turn off camera" }).click();
  await expect(page.locator("video")).toHaveCount(0);
});

test("a blocked camera points to photo upload", async ({ page }) => {
  await page.evaluate(() => {
    navigator.mediaDevices.getUserMedia = () => Promise.reject(new DOMException("no", "NotAllowedError"));
  });
  await page.getByRole("button", { name: "Show a letter" }).click();
  await expect(page.getByText("You can upload a photo instead.")).toBeVisible();
});

test("an emergency stands out", async ({ page }) => {
  await page.getByLabel("Your question").fill("I have chest pain");
  await page.keyboard.press("Enter");
  await expect(page.locator(".bubble.emergency")).toContainText("Call 911 now.");
});

/** A second WebRTC peer in the page plays OpenAI's part, over a real connection. */
async function playOpenAI(page: Page) {
  await page.route("**/api/live", async (route) => {
    const { sdp } = route.request().postDataJSON();
    const answer = await page.evaluate(async (offer) => {
      const peer = new RTCPeerConnection();
      const state = ((window as any).openai = { sent: [] as any[], video: false, send: (_: object) => {} });
      peer.ondatachannel = ({ channel }) => {
        channel.onmessage = ({ data }) => state.sent.push(JSON.parse(data));
        state.send = (event) => channel.send(JSON.stringify(event));
        channel.onopen = () => state.send({ type: "session.started" });
        if (channel.readyState === "open") state.send({ type: "session.started" });
      };
      peer.ontrack = ({ track }) => {
        if (track.kind === "video") track.onunmute = () => (state.video = true);
      };
      await peer.setRemoteDescription({ type: "offer", sdp: offer });
      await peer.setLocalDescription(await peer.createAnswer());
      await new Promise<void>((done) => {
        if (peer.iceGatheringState === "complete") return done();
        peer.onicegatheringstatechange = () => peer.iceGatheringState === "complete" && done();
      });
      return peer.localDescription!.sdp;
    }, sdp);
    await route.fulfill({ json: { sdp: answer, max_seconds: 300 } });
  });
}

test("talking and showing a letter share one conversation", async ({ page }) => {
  await playOpenAI(page);
  await page.getByRole("button", { name: "Talk" }).click();
  await expect(page.getByText("Listening")).toBeVisible();
  await page.getByRole("button", { name: "Show a letter" }).click();
  await expect.poll(() => page.evaluate(() => (window as any).openai.video)).toBe(true);

  await page.evaluate(() => {
    const { send } = (window as any).openai;
    send({ type: "session.input_transcript.delta", delta: "What does this " });
    send({ type: "session.input_transcript.delta", delta: "letter mean?" });
    send({
      type: "response.event",
      event: {
        type: "response.output_item.done",
        item: { type: "function_call", call_id: "call_1", name: "read_letter", arguments: "{}" },
      },
    });
    send({ type: "response.event", event: { type: "response.completed" } });
  });
  await expect(page.getByText("What does this letter mean?")).toBeVisible();
  await expect(page.getByText("2 days left", { exact: true })).toBeVisible();
  await expect
    .poll(() => page.evaluate(() => (window as any).openai.sent.map((e: any) => e.type)))
    .toEqual(["session.thinking.append", "response.item.create", "response.create"]);
  const output = await page.evaluate(() => (window as any).openai.sent[1].item);
  expect(output.call_id).toBe("call_1");
  expect(output.output).toContain("File an appeal");

  await page.getByRole("button", { name: "End", exact: true }).click();
  await expect(page.getByText("Listening")).toHaveCount(0);
});

test("small screens switch between conversation and handbook", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 760 });
  await page.getByLabel("Your question").fill("ride");
  await page.getByRole("button", { name: "Send" }).click();
  await page.getByRole("button", { name: "Page 34" }).click();
  await expect(page.getByRole("heading", { name: "Page 34 of 51" })).toBeVisible();
  await page.getByRole("button", { name: "Back to conversation" }).click();
  await expect(page.getByText("Rides to appointments are free.")).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});

/** Pick a section from the drop-down list. */
const openSection = (page: Page, number: number) =>
  page.getByLabel("Sections").selectOption({ label: `Section ${number} (page ${number})` });

/** Is this handbook page in the visible part of the pane? */
const inView = (page: Page, number: number) => expect(page.locator(`[data-page="${number + 2}"]`)).toBeInViewport();

test("the section list is a drop-down that opens the right page", async ({ page }) => {
  await expect(page.getByLabel("Sections").locator("option")).toHaveCount(52); // 51 and the prompt
  await openSection(page, 34);
  await expect(page.getByRole("heading", { name: "Page 34 of 51" })).toBeVisible();
  await inView(page, 34);
});

test("the handbook scrolls from page to page, and the list keeps up", async ({ page }) => {
  await openSection(page, 34);
  await inView(page, 34);
  const pane = page.getByRole("region", { name: "Handbook pages" });
  await pane.hover();
  const height = await pane.locator("[data-page]").first().evaluate((e) => (e as HTMLElement).offsetHeight);
  await page.mouse.wheel(0, height);
  await expect(page.getByRole("heading", { name: "Page 35 of 51" })).toBeVisible();
  await expect(page.getByLabel("Sections").locator("option:checked")).toHaveText("Section 35 (page 35)");
  await page.mouse.wheel(0, -2 * height);
  await expect(page.getByRole("heading", { name: "Page 33 of 51" })).toBeVisible();
  // Only the pages close by are drawn, however long the handbook is.
  expect(await page.locator(".sheet canvas").count()).toBeLessThan(8);
});

test("an older server is reported instead of answering the wrong question", async ({ page }) => {
  await page.route("**/api/health", (route) => route.fulfill({ json: { ready: true, pages: 63 } }));
  let asked = false;
  page.on("request", (r) => (asked ||= r.url().endsWith("/api/ask")));
  await page.reload();
  await expect(page.getByText("An older copy of Nora is still running").first()).toBeVisible();
  await page.getByLabel("Your question").fill("How do I get a ride?");
  await page.keyboard.press("Enter");
  await expect(page.getByText("An older copy of Nora is still running")).toHaveCount(2);
  expect(asked).toBe(false);
});

test("clicking a sentence highlights it and Nora explains it", async ({ page }) => {
  await openSection(page, 34);
  await page.locator(".text-layer").getByText("two (2) business days in advance").click();
  await expect(page.locator(".mark.mine").first()).toBeVisible();
  const sent = page.waitForRequest("**/api/ask");
  await page.getByRole("button", { name: "Explain this" }).click();
  expect((await sent).postDataJSON().passage).toEqual({
    page: 34,
    text: "Call us at least two (2) business days in advance and we will arrange a ride.",
  });
  await expect(page.locator(".bubble.user blockquote")).toContainText("Highlighted on page 34");
  await expect(page.locator(".mark.mine")).toHaveCount(0);
});

test("dragging across words highlights just those for my own question", async ({ page }) => {
  await openSection(page, 34);
  const line = page.locator(".text-layer").getByText("two (2) business days in advance");
  const box = (await line.boundingBox())!;
  await page.mouse.move(box.x + 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 3, box.y + box.height / 2, { steps: 8 });
  await page.mouse.up();
  await page.getByRole("button", { name: "Ask my own question" }).click();
  await expect(page.getByLabel("Your question")).toBeFocused();
  const about = await page.locator(".about mark").innerText();
  expect(about).toMatch(/^Call us at least/);
  expect(about.length).toBeLessThan(50);
  await page.getByLabel("Your question").fill("How do I get a ride?");
  const sent = page.waitForRequest("**/api/ask");
  await page.keyboard.press("Enter");
  expect((await sent).postDataJSON().passage.text).toBe(about);
});
