/** What a member can do on the page, in a real browser with a scripted OpenAI. */

import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";

/** The smallest possible PNG. The scripted OpenAI ignores what is in it. */
const PIXEL = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
  "base64",
);
/** Choose a photo of a letter. */
const upload = (page: Page) =>
  page.getByTestId("letter-input").setInputFiles({ name: "letter.png", mimeType: "image/png", buffer: PIXEL });

/** The start of a PDF is enough here, because the test below answers in the server's place. */
const PDF_LETTER = { name: "letter.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4 a made-up letter") };

/** Go through the first page. The scripted server has no access code. */
const signIn = (page: Page) => page.getByRole("button", { name: "Try the demo" }).click();
/** Wait until the first page's picture has grown into the handbook, which can't feel the mouse before. */
async function arrive(page: Page) {
  await page.getByLabel("Your question").waitFor(); // signing in can be slow on a busy computer
  await expect(page.locator("html")).not.toHaveClass(/entering/);
}

// Every test fails if the page throws an error, whatever else it checks.
test.beforeEach(async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  await signIn(page);
  await arrive(page);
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

test("a PDF letter is sent as it is, and gives due dates like a photo", async ({ page }) => {
  const sent: string[] = [];
  // Caught on its way and swapped for a photo, so the scripted server gives its usual letter.
  await page.route("**/api/letter*", async (route) => {
    sent.push(route.request().postDataBuffer()!.toString());
    await route.continue({ postData: PIXEL });
  });
  await expect(page.getByRole("button", { name: "Upload a letter" })).toBeVisible();
  await expect(page.getByTestId("letter-input")).toHaveAttribute("accept", /application\/pdf/);
  await page.getByTestId("letter-input").setInputFiles(PDF_LETTER);
  await expect(page.getByText("The plan stopped your physical therapy.")).toBeVisible();
  await expect(page.getByText("2 days left", { exact: true })).toBeVisible();
  expect(sent).toEqual(["%PDF-1.4 a made-up letter"]);
});

test("a PDF letter that can't be opened says why", async ({ page }) => {
  await page.getByTestId("letter-input").setInputFiles(PDF_LETTER); // it stops after its first line
  await expect(page.getByText("I couldn't open this PDF. It may be damaged.")).toBeVisible();
  await page.getByTestId("letter-input").setInputFiles({ name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("hello") });
  await expect(page.getByText("That file isn't a photo or PDF that Nora can open.")).toBeVisible();
});

/** Turn the camera on, wait for its picture, and keep hold of its track to see when it stops. */
async function showLetter(page: Page) {
  await page.getByRole("button", { name: "Show a letter" }).click();
  await page.waitForFunction(() => (document.querySelector("video")?.videoWidth ?? 0) > 0);
  return page.evaluateHandle(() => (document.querySelector("video")!.srcObject as MediaStream).getVideoTracks()[0]!);
}

/** Answer as if the photo was too blurry to read. */
const BLURRY = {
  letter: {
    readable: false, letter_type: null, letter_date: null, date_as_printed: null, decision: null, to_do: null,
    favorable: null, waiver_services: false,
  },
  deadlines: null,
  problem: null,
};

test("the camera reads a letter, turns off, and can be turned on again", async ({ page }) => {
  const track = await showLetter(page);
  await page.getByRole("button", { name: "Read this letter" }).click();
  await expect(page.getByText("File an appeal", { exact: true })).toBeVisible();
  await expect(page.locator("video")).toHaveCount(0);
  expect(await track.evaluate((t) => t.readyState)).toBe("ended");
  // Another page can be shown, and the button still turns the camera off by hand.
  await showLetter(page);
  await page.getByRole("button", { name: "Turn off camera" }).click();
  await expect(page.locator("video")).toHaveCount(0);
});

test("the camera stays on when a letter could not be read", async ({ page }) => {
  const track = await showLetter(page);
  const read = page.getByRole("button", { name: "Read this letter" });
  // First the server fails, then the photo is too blurry.
  await page.route("**/api/letter*", (route) => route.fulfill({ status: 502, json: { detail: "Please try again." } }));
  await read.click();
  await expect(page.locator(".bubble.nora")).toHaveCount(1);
  await expect(read).toBeEnabled();
  await page.route("**/api/letter*", (route) => route.fulfill({ json: BLURRY }));
  await read.click();
  await expect(page.locator(".bubble.nora")).toHaveCount(2);
  await expect(read).toBeEnabled();
  expect(await track.evaluate((t) => t.readyState)).toBe("live");
});

test("a blocked camera points to photo upload", async ({ page }) => {
  await page.evaluate(() => {
    navigator.mediaDevices.getUserMedia = () => Promise.reject(new DOMException("no", "NotAllowedError"));
  });
  await page.getByRole("button", { name: "Show a letter" }).click();
  await expect(page.getByText("You can upload a photo or PDF instead.")).toBeVisible();
});

test("an emergency stands out", async ({ page }) => {
  await page.getByLabel("Your question").fill("I have chest pain");
  await page.keyboard.press("Enter");
  const alert = page.locator(".bubble.emergency");
  await expect(alert).toContainText("Call 911 now.");
  await expect(alert.locator(".prose p")).toHaveCSS("font-weight", "700");
  await expect(alert.getByRole("link", { name: "Call 911" })).toHaveAttribute("href", "tel:911");
  await expect(alert.getByRole("link", { name: "Call or text 988" })).toHaveAttribute("href", "tel:988");
});

/** Setting up even a pretend call can take several seconds on a busy computer. */
const CONNECTING = { timeout: 15_000 };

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
    await route.fulfill({ json: { id: "call_1", sdp: answer, max_seconds: 300 } });
  });
}

test("talking and showing a letter share one conversation", async ({ page }) => {
  await playOpenAI(page);
  await page.getByRole("button", { name: "Talk" }).click();
  await expect(page.getByText("Listening")).toBeVisible(CONNECTING);
  const track = await showLetter(page);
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
  await expect(page.locator(".bubble").getByText("What does this letter mean?")).toBeVisible();
  await expect(page.getByText("2 days left", { exact: true })).toBeVisible();
  await expect
    .poll(() => page.evaluate(() => (window as any).openai.sent.map((e: any) => e.type).sort()))
    .toEqual(["response.create", "response.item.create", "session.thinking.append", "session.thinking.append"]);
  const sent = await page.evaluate(() => (window as any).openai.sent);
  const output = sent.find((e: any) => e.type === "response.item.create").item;
  expect(output.call_id).toBe("call_1");
  expect(output.output).toContain("File an appeal");
  // The letter has been read, so the camera is off, Nora knows it, and the call goes on.
  await expect(page.locator("video")).toHaveCount(0);
  expect(await track.evaluate((t) => t.readyState)).toBe("ended");
  const told = sent.filter((e: any) => e.type === "session.thinking.append").map((e: any) => e.content);
  expect(told[0]).toContain("The camera is now on.");
  expect(told[1]).toContain("The camera is now off.");
  await expect(page.getByText("Listening")).toBeVisible();

  // Hanging up turns off a camera that was turned on again.
  const again = await showLetter(page);
  await page.getByRole("button", { name: "End", exact: true }).click();
  await expect(page.getByText("Listening")).toHaveCount(0);
  await expect(page.locator("video")).toHaveCount(0);
  expect(await again.evaluate((t) => t.readyState)).toBe("ended");
});

test("in a call, the camera stays on when the letter could not be read", async ({ page }) => {
  await playOpenAI(page);
  await page.route("**/api/letter*", (route) => route.fulfill({ json: BLURRY }));
  await page.getByRole("button", { name: "Talk" }).click();
  await expect(page.getByText("Listening")).toBeVisible(CONNECTING);
  const track = await showLetter(page);
  await page.evaluate(() => {
    const item = { type: "function_call", call_id: "call_1", name: "read_letter", arguments: "{}" };
    (window as any).openai.send({ type: "response.event", event: { type: "response.output_item.done", item } });
  });
  await expect(page.getByText("I can't read that clearly.")).toBeVisible();
  await expect(page.locator("video")).toBeVisible();
  expect(await track.evaluate((t) => t.readyState)).toBe("live");
});

test("small screens switch between conversation and handbook", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 760 });
  await page.getByLabel("Your question").fill("ride");
  await page.getByRole("button", { name: "Send" }).click();
  // The handbook is out of sight here, so the quote itself is shown.
  await expect(page.locator(".citations q")).toContainText("at least two (2) business days in advance");
  await page.locator(".cite").click();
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
  await page.reload();
  const warning = page.getByText("An older copy of Nora is still running");
  await expect(warning).toBeVisible();
  // It says so before anything can be asked, and again if the member tries to go on.
  await signIn(page);
  await expect(warning).toBeVisible();
  await expect(page.getByLabel("Your question")).toHaveCount(0);
  await page.unroute("**/api/health");
  await signIn(page); // the server has been restarted, so now it works
  await expect(page.getByLabel("Your question")).toBeVisible();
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
  await expect(page.locator(".bubble.user blockquote")).toContainText("From page 34");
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

test("a drag begun while the handbook is still moving into place selects no wrong words", async ({ page }) => {
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.addStyleTag({ content: "::view-transition-group(page) { animation-duration: 3s !important; }" });
  await signIn(page);
  await openSection(page, 34);
  const box = (await page.locator(".text-layer").getByText("two (2) business days in advance").boundingBox())!;
  const middle = box.y + box.height / 2;
  const moving = () => page.evaluate(() => document.documentElement.classList.contains("entering"));
  const selected = () => page.evaluate(() => String(getSelection()));
  /** Press at the start of the line. */
  const press = async () => {
    await page.mouse.move(box.x + 2, middle);
    await page.mouse.down();
  };
  await press();
  expect(await moving()).toBe(true); // the button went down too early
  // Keep dragging until the handbook is in place, and then a little further.
  for (let step = 0; await moving(); step++) await page.mouse.move(box.x + 20 + (step % 20), middle);
  await page.mouse.move(box.x + box.width / 3, middle, { steps: 8 });
  expect(await selected()).toBe("");
  await page.mouse.up();
  // The next drag works as usual.
  await press();
  await page.mouse.move(box.x + box.width / 3, middle, { steps: 8 });
  expect(await selected()).toMatch(/^Call us at least/);
  await page.mouse.up();
});

test("a section can be summarized without losing the page", async ({ page }) => {
  await openSection(page, 34);
  const sent = page.waitForRequest("**/api/ask");
  await page.getByRole("button", { name: "Summarize this section" }).click();
  expect((await sent).postDataJSON().passage).toEqual({
    page: 34,
    text: 'The whole section "Section 34", from page 34 to page 34.',
  });
  await expect(page.locator(".bubble.nora li").filter({ hasText: "Rides are free." })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Page 34 of 51" })).toBeVisible();
});

test("a word search steps through the pages that have it", async ({ page }) => {
  const box = page.getByLabel("Find a word in the handbook");
  const status = page.getByRole("search").getByRole("status");
  await box.fill("calendar days");
  await box.press("Enter");
  await expect(status).toHaveText("1 of 4 pages");
  await expect(page.getByRole("heading", { name: "Page 44 of 51" })).toBeVisible();
  // Both sentences on the page are marked, not just the first.
  await expect.poll(() => page.locator('[data-page="46"] .mark').count()).toBeGreaterThan(1);
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Page 47 of 51" })).toBeVisible();
  await page.getByRole("button", { name: "Back", exact: true }).click();
  await expect(status).toHaveText("1 of 4 pages");
  await box.fill("zebra");
  await box.press("Enter");
  await expect(status).toHaveText("Not found");
});

test("a chosen language goes with questions and offers to translate highlights", async ({ page }) => {
  await page.getByLabel("Answer in").selectOption({ label: "Polski" });
  await openSection(page, 34);
  await page.locator(".text-layer").getByText("two (2) business days in advance").click();
  const sent = page.waitForRequest("**/api/ask");
  await page.getByRole("button", { name: "Translate to Polish" }).click();
  expect((await sent).postDataJSON()).toMatchObject({
    question: "Translate this into Polish.",
    language: "Polish",
    passage: { page: 34 },
  });
});

test("an answer can be copied, reworded and read aloud", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  // Test computers may have no voices, so stand in for the browser's speech.
  await page.evaluate(() => {
    const said: string[] = ((window as any).said = []);
    const voice = { lang: "en-US", localService: true, default: true };
    (window as any).SpeechSynthesisUtterance = function (this: any, text: string) {
      this.text = text;
    };
    const speech = { getVoices: () => [voice], cancel: () => {}, speak: (u: any) => said.push(u.text) };
    Object.defineProperty(window, "speechSynthesis", { value: speech });
  });
  await page.getByLabel("Your question").fill("How do I get a ride?");
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: "Copy", exact: true }).click();
  await expect(page.getByText("Copied")).toBeVisible();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toContain('[1] Handbook page 34: "at least two (2)');
  await page.getByRole("button", { name: "Read aloud" }).click();
  await expect(page.getByRole("button", { name: "Stop reading" })).toBeVisible();
  expect(await page.evaluate(() => (window as any).said[0])).toBe("Rides to appointments are free.");
  await page.getByRole("button", { name: "Simpler" }).click();
  await expect(page.locator(".bubble.user").last()).toContainText("Say that more simply.");
});

test("a denial letter leads to an appeal letter that can be edited and saved", async ({ page }) => {
  await upload(page);
  await page.getByRole("button", { name: "Write my appeal letter" }).click();
  await expect(page.getByLabel("What was denied, reduced or stopped?")).toHaveValue(
    "The plan stopped your physical therapy.",
  );
  await page.getByLabel("Why do you disagree?").fill("doctor says i need it");
  await page.getByLabel("Ask to keep my services").check();
  await page.getByRole("button", { name: "Write it", exact: true }).click();
  const letter = page.getByLabel("Check every line");
  await expect(letter).toHaveValue(/My doctor says I still need this care\.[\s\S]*services to stay the same/);
  await letter.fill("My own version");
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download" }).click();
  const path = await (await download).path();
  expect(readFileSync(path, "utf8")).toBe("My own version");
  // An appeal decision has different next steps, so the letter is not offered.
  await page.getByLabel("What the letter says").selectOption("appeal_decision_notice");
  await expect(page.getByText("Your appeal letter")).toHaveCount(0);
});

test("printing keeps the conversation and leaves out the controls", async ({ page }) => {
  await page.getByLabel("Your question").fill("How do I get a ride?");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "Print or save" })).toBeVisible();
  await page.emulateMedia({ media: "print" });
  await expect(page.getByText("Rides to appointments are free.")).toBeVisible();
  await expect(page.getByLabel("Your question")).toBeHidden();
  await expect(page.getByLabel("Member handbook")).toBeHidden();
});

test("a page left and returned to at once is still drawn", async ({ page }) => {
  // On a busy computer the browser reports several changes together. Make it always do so.
  await page.addInitScript(() => {
    const Real = IntersectionObserver;
    window.IntersectionObserver = class extends Real {
      constructor(tell: IntersectionObserverCallback, options?: IntersectionObserverInit) {
        let waiting: IntersectionObserverEntry[] = [];
        super((entries, self) => {
          if (!waiting.length) setTimeout(() => (tell(waiting, self), (waiting = [])), 400);
          waiting.push(...entries);
        }, options);
      }
    };
  });
  await expect(page.locator(".welcome")).toBeVisible(); // signed in, so the reload stays inside
  await page.reload();
  await page.getByLabel("Your question").fill("How do I get a ride?");
  await page.keyboard.press("Enter");
  await expect(page.locator(".mark").first()).toBeVisible();
  await openSection(page, 2);
  await page.waitForTimeout(100); // long enough to be noticed, too short to be reported
  await page.getByRole("button", { name: /checked against the handbook/ }).click();
  await page.waitForTimeout(600);
  await expect(page.locator(".mark").first()).toBeVisible();
});

test("shrinking to phone size keeps the page being read", async ({ page }) => {
  await openSection(page, 34);
  await inView(page, 34);
  await page.setViewportSize({ width: 390, height: 800 });
  await page.getByRole("button", { name: "Handbook", exact: true }).click();
  await inView(page, 34);
  await expect(page.getByRole("heading", { name: "Page 34 of 51" })).toBeVisible();
});

test("the page itself never scrolls, only the panes in it", async ({ page }) => {
  await upload(page);
  await page.getByRole("button", { name: "Write my appeal letter" }).click();
  await page.getByRole("button", { name: "Write it", exact: true }).click();
  await page.getByRole("button", { name: "How to send it" }).scrollIntoViewIfNeeded();
  expect(await page.evaluate(() => document.scrollingElement!.scrollHeight - innerHeight)).toBeLessThanOrEqual(0);
});

/** Type a question and send it. */
async function ask(page: Page, question: string) {
  await page.getByLabel("Your question").fill(question);
  await page.keyboard.press("Enter");
}

test("numbered markers open each cited line, and the one asked for stands out", async ({ page }) => {
  await ask(page, "both");
  const active = page.locator(".mark.active").first();
  await expect(page.locator('[data-page="36"] .mark.active').first()).toBeVisible();
  // The quotes are on the page beside the answer, so they are not repeated under it.
  await expect(page.locator(".citations")).toBeHidden();
  await page.getByRole("button", { name: /^Source 2\. Page 44: "/ }).click();
  await expect(page.getByRole("heading", { name: "Page 44 of 51" })).toBeVisible();
  await expect(active).toBeInViewport();
  await expect(page.locator('[data-page="46"] .mark-number')).toHaveText("2");
  await expect(page.getByRole("link", { name: "1-866-329-4701" })).toHaveAttribute("href", "tel:+18663294701");
});

test("an answer from a chart marks its row and says so", async ({ page }) => {
  await ask(page, "What does the chart say?");
  const mark = page.locator('[data-page="26"] .mark.active');
  await expect(mark).toHaveCount(1);
  const [row, sheet] = [(await mark.boundingBox())!, (await page.locator('[data-page="26"]').boundingBox())!];
  expect((row.y - sheet.y) / sheet.height).toBeCloseTo((841.89 - 600) / 841.89, 1);
  await expect(page.getByText("Read from a picture")).toBeVisible();
});

test("a long answer opens at its first line", async ({ page }) => {
  await ask(page, "a long answer");
  await expect(page.getByText("Line", { exact: true })).toBeInViewport();
  await page.waitForTimeout(600); // long enough for a smooth scroll to have gone too far
  await expect(page.getByText("Line", { exact: true })).toBeInViewport();
});

test("the welcome is shown from its first line on a phone", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 667 });
  const welcome = page.locator(".lead", { hasText: "what would you like to know?" });
  await expect(welcome).toBeVisible(); // signed in, so the reload doesn't show the first page
  await page.reload();
  await expect(welcome).toBeInViewport({ ratio: 1 });
});

test("a slow answer can be cancelled, and nothing is said about it", async ({ page }) => {
  await page.route("**/api/ask", () => {}); // never answers
  await ask(page, "How do I get a ride?");
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByText("Checking the handbook")).toHaveCount(0);
  await expect(page.locator(".bubble")).toHaveCount(1);
  await expect(page.getByLabel("Your question")).toBeEnabled();
});

test("a corrected date goes with the next question", async ({ page }) => {
  await upload(page);
  await page.getByLabel("Date on the letter").fill("2026-12-18");
  await expect(page.getByText(/Friday, December 18, 2026/)).toBeVisible();
  const sent = page.waitForRequest("**/api/ask");
  await ask(page, "How long do I have?");
  expect((await sent).postDataJSON().letter).toMatchObject({
    letter_type: "adverse_benefit_determination",
    letter_date: "2026-12-18",
  });
});

test("a missed hearing counts from the day the notice arrived", async ({ page }) => {
  await upload(page);
  await page.getByLabel("What the letter says").selectOption("hearing_dismissal_notice");
  // The date printed on a letter must not be used as the day it arrived.
  await expect(page.getByLabel("Day I received it")).toHaveValue("");
  await expect(page.locator("time")).toHaveCount(0);
  await page.getByLabel("Day I received it").fill("2026-12-20");
  await expect(page.locator('time[datetime="2026-12-30"]')).toBeVisible();
  await expect(page.locator("time")).toHaveCount(1);
});

test("the chosen language is used for due dates too", async ({ page }) => {
  await page.getByLabel("Answer in").selectOption({ label: "Español" });
  const sent = page.waitForRequest("**/api/letter?language=Spanish");
  await upload(page);
  await sent;
  await expect(page.locator(".deadlines")).toHaveAttribute("lang", "es");
  await expect(page.locator(".deadlines")).not.toContainText("File an appeal");
  await expect(page.locator(".deadlines")).not.toContainText("days left");
});

test("a member in danger gets help before the appeal letter", async ({ page }) => {
  await upload(page);
  await page.getByRole("button", { name: "Write my appeal letter" }).click();
  await page.getByLabel("Why do you disagree?").fill("I will end my life without it");
  await page.getByRole("button", { name: "Write it", exact: true }).click();
  await expect(page.getByRole("alert").getByRole("link", { name: "Call or text 988" })).toBeVisible();
  await expect(page.getByLabel("Check every line")).not.toHaveValue(/end my life/);
});

test("a search finds words in charts, and only whole short words", async ({ page }) => {
  const box = page.getByLabel("Find a word in the handbook");
  const status = page.getByRole("search").getByRole("status");
  await box.fill("zinc");
  await box.press("Enter");
  await expect(status).toHaveText("1 of 1 page, in a picture");
  await expect(page.getByRole("heading", { name: "Page 24 of 51" })).toBeVisible();
  await box.fill("ex"); // inside "text", on nearly every page
  await box.press("Enter");
  await expect(status).toHaveText("Not found");
});

test("words can be highlighted with the keyboard alone", async ({ page }) => {
  await openSection(page, 34);
  await inView(page, 34);
  // Caret browsing extends the browser's own selection, one key press at a time.
  await page.locator(".text-layer").getByText("two (2) business days in advance").evaluate((line) => {
    getSelection()!.setBaseAndExtent(line.firstChild!, 0, line.firstChild!, 4);
  });
  for (let i = 0; i < 6; i++) await page.evaluate(() => getSelection()!.modify("extend", "forward", "character"));
  await expect(page.getByRole("button", { name: "Explain this" })).toBeVisible();
  // It can still be extended after the pause.
  expect(await page.evaluate(() => getSelection()!.toString())).toBe("Call us at");
});

test("a spoken question gets one reply on screen", async ({ page }) => {
  await playOpenAI(page);
  await page.getByRole("button", { name: "Talk" }).click();
  await expect(page.getByText("Listening")).toBeVisible(CONNECTING);
  /** Send events as OpenAI would. */
  const say = (events: object[]) =>
    page.evaluate((all) => all.forEach((e) => (window as any).openai.send(e)), events);
  const speech = (who: string, delta: string, start_ms: number, end_ms: number) => ({
    type: `session.${who}_transcript.delta`, delta, start_ms, end_ms,
  });
  await say([
    speech("input", "How do I get a ride?", 0, 1500),
    speech("output", "Let me check.", 2000, 2800),
    { type: "response.event", event: { type: "response.output_item.done", item: {
      type: "function_call", call_id: "c1", name: "ask_handbook", arguments: '{"question":"How do I get a ride?"}',
    } } },
    { type: "response.event", event: { type: "response.completed" } },
  ]);
  await expect
    .poll(() => page.evaluate(() => (window as any).openai.sent.some((e: any) => e.type === "response.create")))
    .toBe(true);
  await say([speech("output", "Rides are free. ", 6000, 7000), speech("output", "Do you need one soon?", 7000, 8000)]);
  const replies = page.locator(".bubble.nora");
  await expect(replies).toHaveCount(1);
  await expect(replies).toContainText("Rides to appointments are free.");
  await expect(replies.locator(".said")).toHaveText("Do you need one soon?");
  await expect(replies.locator(".aloud p")).toBeHidden(); // folded away, but there to check
  // A spoken warning looks like one, even with no written answer.
  await say([speech("input", "My chest hurts", 12000, 13000), speech("output", "Hang up and call nine one one now.", 14000, 16000)]);
  await expect(page.locator(".bubble.emergency").getByRole("link", { name: "Call 911" })).toBeVisible();
});

test("ending a call before it connects still closes it", async ({ page }) => {
  let answer = () => {};
  await page.route("**/api/live", async (route) => {
    await new Promise<void>((done) => (answer = done));
    await route.fulfill({ json: { id: "call_9", sdp: "", max_seconds: 300 } });
  });
  const asked = page.waitForRequest("**/api/live");
  await page.getByRole("button", { name: "Talk" }).click();
  await asked;
  await page.getByRole("button", { name: "End", exact: true }).click();
  const closed = page.waitForRequest("**/api/live/end");
  answer();
  expect((await closed).postDataJSON()).toEqual({ id: "call_9" });
});

test("a new chat starts empty, and hangs up and turns the camera off", async ({ page }) => {
  await playOpenAI(page);
  await page.getByRole("button", { name: "Talk" }).click();
  await expect(page.getByText("Listening")).toBeVisible(CONNECTING);
  await page.getByRole("button", { name: "Show a letter" }).click();
  await upload(page);
  await expect(page.locator(".deadlines")).toBeVisible();
  const before = page.waitForRequest("**/api/ask");
  await ask(page, "How do I get a ride?");
  const first = (await before).headers()["x-nora-conversation"];
  await expect(page.getByText("Rides to appointments are free.")).toBeVisible();

  await page.getByRole("button", { name: "New chat", exact: true }).click();
  await expect(page.locator(".bubble:visible")).toHaveCount(0);
  await expect(page.locator(".lead")).toBeVisible();
  await expect(page.getByLabel("Your question")).toBeFocused();
  await expect(page.getByText("Listening")).toHaveCount(0);
  await expect(page.locator("video")).toHaveCount(0);
  await expect(page.locator(".mark")).toHaveCount(0);
  const next = page.waitForRequest("**/api/ask");
  await ask(page, "How do I get a ride?");
  const sent = await next;
  expect(sent.postDataJSON()).toMatchObject({ history: [], letter: null });
  expect(sent.headers()["x-nora-conversation"]).not.toBe(first);
});

test("the header and the list of chats fit on a phone", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 700 });
  await ask(page, "How do I get a ride?");
  await expect(page.getByRole("button", { name: "Print or save" })).toBeInViewport({ ratio: 1 });
  await expect(page.getByLabel("Answer in")).toBeInViewport({ ratio: 1 });
  await expect(page.getByRole("button", { name: "Start a new chat" })).toBeInViewport({ ratio: 1 });
  // The one in the header. The strip's own button is still sliding away after the window shrank.
  await page.getByRole("main").getByRole("button", { name: "Show chats" }).click();
  await page.getByRole("button", { name: /^Delete chat/ }).click();
  const start = page.getByRole("button", { name: "Delete chat", exact: true });
  await expect(start).toBeInViewport({ ratio: 1 });
  const [text, back] = await start.evaluate((b) => [getComputedStyle(b).color, getComputedStyle(b).backgroundColor]);
  expect(text).not.toBe(back); // it was once white on white
});

test("911 and 988 are shown when a question can't be answered", async ({ page }) => {
  await page.route("**/api/ask", (route) => route.abort()); // as if the server were gone
  await ask(page, "Quiero morir");
  const problem = page.locator(".bubble.problem");
  await expect(problem.getByRole("link", { name: "Call 911" })).toBeVisible();
  await expect(problem.getByRole("link", { name: "Call or text 988" })).toBeVisible();
});

test("a phone number from a letter that asks for money can't be tapped", async ({ page }) => {
  await page.route("**/api/letter*", (route) =>
    route.fulfill({
      json: {
        letter: {
          readable: true, letter_type: null, letter_date: null, date_as_printed: null, favorable: null,
          decision: "It is about your renewal.", to_do: "Call 1-900-555-0100 and pay $75.",
          waiver_services: false, asks_for_money: true,
        },
        deadlines: null,
        problem: null,
      },
    }),
  );
  await upload(page);
  const bubble = page.locator(".bubble.nora");
  await expect(bubble).toContainText("Be careful: this letter asks for money.");
  await expect(bubble).toContainText("1-900-555-0100");
  await expect(bubble.locator('a[href^="tel:"]')).toHaveCount(1);
  await expect(bubble.locator('a[href="tel:+18663294701"]')).toHaveCount(1);
});

// Our fonts are missing on Linux, Android and others. The spacing makes the text narrower or wider
// whichever fonts this computer has, so the result doesn't depend on them.
const FONTS = {
  "our own font": "",
  "a narrow font": "font-family: 'Arial Narrow', 'Liberation Sans Narrow', sans-serif !important; letter-spacing: -0.03em !important",
  "a serif font": "font-family: serif !important",
  "a wide font": "font-family: Verdana, 'DejaVu Sans', sans-serif !important; letter-spacing: 0.02em !important",
  "a very wide font": "font-family: monospace !important; letter-spacing: 0.04em !important",
};
for (const [name, style] of Object.entries(FONTS)) {
  test(`the layout holds at every width in ${name}`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" }); // measure where things end up, not on their way
    await upload(page);
    await page.addStyleTag({ content: `* { ${style} }` });
    await page.getByRole("button", { name: "Write my appeal letter" }).click();
    await page.getByRole("button", { name: "Write it", exact: true }).click();
    await expect(page.getByRole("button", { name: "Copy letter" })).toBeVisible();
    for (const width of [320, 360, 414, 768, 900, 1000, 1200, 1280, 1440, 1700]) {
      await page.setViewportSize({ width, height: 750 });
      const found = await page.evaluate(() => {
        const shown = (e: Element) => (e as HTMLElement).offsetParent && e.checkVisibility({ visibilityProperty: true }) && !e.closest(".sheet, .sr-only");
        const all = [
          ...document.querySelectorAll("button, select, input, textarea, h1, h2, h3, .deadlines li, .appeal p"),
        ].filter(shown);
        // How wide the language list would be with all the room it wants, against what it has.
        const list = document.querySelector<HTMLElement>("#language")!;
        const has = list.getBoundingClientRect().width;
        list.style.cssText = "flex: none; width: max-content; max-width: none";
        const wants = list.getBoundingClientRect().width;
        list.style.cssText = "";
        const header = [...document.querySelectorAll(".top h1, .top button, .top select")].filter(shown);
        const middles = header.map((e) => e.getBoundingClientRect()).map((r) => r.top + r.height / 2);
        return {
          languageCutOff: has < wants - 1,
          // Anything past the edge of the window, or cut off inside its own box. Lists and text boxes may scroll.
          lost: all
            .filter((e) => e.getBoundingClientRect().right > innerWidth + 1 || (!e.matches("select, input") && e.scrollWidth > e.clientWidth + 1))
            .map((e) => e.textContent),
          headerSpread: Math.max(...middles) - Math.min(...middles),
        };
      });
      expect(found, `at ${width}`).toMatchObject({ languageCutOff: false, lost: [] });
      // One line beside the handbook. Two on a phone, or three in the widest fonts. A line is about 50 pixels.
      expect(found.headerSpread, `at ${width}`).toBeLessThan(width >= 1200 && name !== "a very wide font" ? 20 : 130);
    }
    // The open list of chats, over the page and beside it.
    for (const width of [320, 1000, 1440]) {
      await page.setViewportSize({ width, height: 750 });
      const show = page.getByRole("button", { name: "Show chats" });
      if (await show.isVisible()) await show.click();
      const lost = await page.locator(".panel :is(button, .name, .title)").evaluateAll((all) =>
        all
          .filter((e) => e.checkVisibility({ visibilityProperty: true }) && !e.closest("dialog"))
          .filter((e) => e.getBoundingClientRect().right > innerWidth + 1 || (e.matches("button") && e.scrollWidth > e.clientWidth + 1))
          .map((e) => e.textContent),
      );
      expect(lost, `the list at ${width}`).toEqual([]);
      await expect(page.getByRole("button", { name: "Sign out" })).toBeInViewport({ ratio: 1 });
    }
  });
}

test("a picture in the handbook can be enlarged and asked about", async ({ page }) => {
  await openSection(page, 8);
  await inView(page, 8);
  await page.getByRole("button", { name: "Enlarge the picture: Sample card, front" }).click();
  const view = page.getByRole("dialog", { name: "Sample card, front" });
  await expect(view.getByRole("img")).toBeVisible();
  // Drawn larger than it is on the page, which is the point of opening it.
  const [large, small] = [(await view.getByRole("img").boundingBox())!, (await page.locator(".picture").first().boundingBox())!];
  expect(large.width).toBeGreaterThan(small.width * 1.5);
  await view.getByText("Read the words in this picture").click();
  await expect(view.getByText("RxBIN: 000000")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(view).toHaveCount(0);

  await page.getByRole("button", { name: "Enlarge the picture: Sample card, front" }).click();
  await view.getByRole("button", { name: "Ask Nora about this picture" }).click();
  await expect(view).toHaveCount(0);
  await expect(page.getByText("It is a sample card")).toBeVisible();
  // The quote is in the picture, so the whole picture is outlined and the words aren't called a checked quote.
  await expect(page.locator('[data-page="10"] .mark.outline')).toHaveCount(1);
  await expect(page.getByText("Read from a picture")).toBeVisible();
  await expect(page.locator(".proof")).toHaveCount(0);
});

test("highlights belong to one answer, and can be cleared or brought back", async ({ page }) => {
  await ask(page, "both");
  const marks = page.locator(".mark");
  const answers = page.locator(".bubble.nora");
  await expect(marks.first()).toBeVisible();
  await expect(answers.first()).toHaveClass(/marked/);

  // An answer with no quotes leaves no marks from the one before.
  await ask(page, "something else");
  await expect(page.getByText("The handbook doesn't cover that.")).toBeVisible();
  await expect(marks).toHaveCount(0);
  await expect(page.locator(".bubble.marked")).toHaveCount(0);

  // A number in the older answer brings its marks back.
  await answers.first().getByRole("button", { name: /^Source 2/ }).click();
  await expect(page.locator('[data-page="46"] .mark.active').first()).toBeVisible();
  await expect(answers.first()).toHaveClass(/marked/);
  await page.getByRole("button", { name: "Clear highlights" }).click();
  await expect(marks).toHaveCount(0);
  await expect(page.locator(".bubble.marked")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Clear highlights" })).toHaveCount(0);
});

test("asking about the page being read marks the new answer without moving it", async ({ page }) => {
  await ask(page, "both");
  await expect(page.locator(".mark").first()).toBeVisible();
  await openSection(page, 45);
  await inView(page, 45);
  await page.getByRole("button", { name: "Summarize this section" }).click();
  await expect(page.getByText("Rides are free.")).toBeVisible();
  // The old answer had a second quote on page 44. Only the new answer's own quote may be marked.
  await expect(page.locator('[data-page="46"] .mark')).toHaveCount(0);
  await expect(page.locator(".bubble.nora").last()).toHaveClass(/marked/);
  await expect(page.getByRole("heading", { name: "Page 45 of 51" })).toBeVisible();
});

test("a quote is centred even when its page is already open", async ({ page }) => {
  await ask(page, "both");
  const second = page.getByRole("button", { name: /^Source 2/ });
  const mark = page.locator('[data-page="46"] .mark.active').first();
  const desk = (await page.getByRole("region", { name: "Handbook pages" }).boundingBox())!;
  for (let i = 0; i < 2; i++) {
    await second.click();
    await expect
      .poll(async () => Math.abs((await mark.boundingBox())!.y - (desk.y + desk.height / 2)))
      .toBeLessThan(desk.height / 8);
    await page.waitForTimeout(300); // a late jump back to the top would show by now
    expect(Math.abs((await mark.boundingBox())!.y - (desk.y + desk.height / 2))).toBeLessThan(desk.height / 8);
  }
});

test("a risky answer that couldn't be checked gives way to the handbook's words", async ({ page }) => {
  await page.getByLabel("Your question").fill("Are rides free in an outage?");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByText("here are the handbook's own words instead")).toBeVisible();
  await expect(page.locator(".bubble.nora li").first()).toContainText('Page 34: "at least two (2) business days');
  await expect(page.getByText("Rides are free, outage or not")).toHaveCount(0);
  await expect(page.locator(".mark").first()).toBeVisible();
});

test("another answer that couldn't be checked comes with a notice", async ({ page }) => {
  await page.getByLabel("Your question").fill("Which phone line works in an outage?");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByText("Call the number in your handbook")).toBeVisible();
  await expect(page.getByText("I couldn't double-check this answer just now.")).toBeVisible();
});

/** Where a page of the handbook sits on screen. */
const sheetBox = async (page: Page, pdfPage: number) => (await page.locator(`[data-page="${pdfPage}"]`).boundingBox())!;

test("the handbook can be maximized and restored without losing the place or the highlights", async ({ page }) => {
  await page.getByLabel("Your question").fill("How do I get a ride?");
  await page.getByRole("button", { name: "Send" }).click();
  const mark = page.locator('[data-page="36"] .mark.active').first();
  await expect(mark).toBeVisible();
  const small = await sheetBox(page, 36);
  await page.getByRole("button", { name: "Maximize" }).click();
  await expect.poll(async () => (await sheetBox(page, 36)).width).toBeGreaterThan(small.width * 1.5);
  await expect(page.getByRole("region", { name: "Member handbook" })).toBeInViewport({ ratio: 1 });
  await expect(mark).toBeInViewport();
  await expect(page.getByRole("heading", { name: "Page 34 of 51" })).toBeVisible();
  // What is underneath can't be reached by the keyboard or a screen reader.
  await page.getByLabel("Your question").evaluate((box) => box.focus());
  await expect(page.getByLabel("Your question")).not.toBeFocused();

  // The same button brings the chat back, and keeps the keyboard's focus.
  const restore = page.getByRole("button", { name: "Restore" });
  await expect(restore).toBeFocused();
  await restore.click();
  await expect(page.getByRole("textbox", { name: "Your question" })).toBeInViewport();
  await expect.poll(async () => (await sheetBox(page, 36)).width).toBeCloseTo(small.width, 0);
  await expect(mark).toBeInViewport();
});

test("Escape closes an enlarged picture first, and then the maximized handbook", async ({ page }) => {
  await openSection(page, 8);
  await inView(page, 8);
  await page.getByRole("button", { name: "Maximize" }).click();
  await page.getByRole("button", { name: "Enlarge the picture: Sample card, front" }).click();
  await expect(page.getByRole("dialog", { name: "Sample card, front" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog", { name: "Sample card, front" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Restore" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: "Maximize" })).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Your question" })).toBeInViewport();
});

test("asking about highlighted words in the maximized handbook brings the chat back", async ({ page }) => {
  await openSection(page, 34);
  await inView(page, 34);
  await page.getByRole("button", { name: "Maximize" }).click();
  const words = page.locator('[data-page="36"] .text-layer span').filter({ hasText: /\w{4}/ }).first();
  await words.click();
  await expect(page.locator(".mark.mine").first()).toBeVisible();
  // Highlighted words survive the change of size, both ways.
  await page.keyboard.press("Escape");
  await expect(page.locator(".mark.mine").first()).toBeVisible();
  await page.getByRole("button", { name: "Maximize" }).click();
  await page.getByRole("button", { name: "Ask my own question" }).click();
  await expect(page.getByLabel("Your question")).toBeFocused();
  await page.getByRole("button", { name: "Maximize" }).click();
  await page.getByRole("button", { name: "Explain this" }).click();
  await expect(page.getByRole("button", { name: "Maximize" })).toBeVisible();
  await expect(page.locator(".bubble.nora")).toBeInViewport();
});

test("a maximized handbook stays open when the window becomes as narrow as a phone", async ({ page }) => {
  await page.getByRole("button", { name: "Maximize" }).click();
  await page.setViewportSize({ width: 600, height: 700 }); // what zooming in does too
  await expect(page.getByRole("region", { name: "Member handbook" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Restore" })).toHaveCount(0);
  await page.getByRole("button", { name: "Back to conversation" }).click();
  await expect(page.getByRole("textbox", { name: "Your question" })).toBeVisible();
  await page.setViewportSize({ width: 1280, height: 720 });
  await expect(page.getByRole("button", { name: "Maximize" })).toBeVisible();
});
