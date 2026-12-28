/** Asking about a PDF of one's own, in a real browser with a scripted OpenAI. */

import { expect, test, type Page, type Route } from "@playwright/test";
import { arrive } from "./arrive";

/** A small PDF with some lines on each page, built by hand so no file has to be kept here. */
function pdf(...pages: string[][]): Buffer {
  const kids = pages.map((_, i) => `${4 + i * 2} 0 R`).join(" ");
  const objects = [
    "<</Type/Catalog/Pages 2 0 R>>",
    `<</Type/Pages/Kids[${kids}]/Count ${pages.length}>>`,
    "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
    ...pages.flatMap((lines, i) => {
      const words = lines.map((line, row) => `BT /F1 ${row ? 12 : 22} Tf 72 ${740 - row * 30} Td (${line}) Tj ET`).join("\n");
      return [
        `<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Resources<</Font<</F1 3 0 R>>>>/Contents ${5 + i * 2} 0 R>>`,
        `<</Length ${words.length}>>stream\n${words}\nendstream`,
      ];
    }),
  ];
  let text = "%PDF-1.4\n";
  const places = objects.map((object, i) => {
    const at = text.length;
    text += `${i + 1} 0 obj\n${object}\nendobj\n`;
    return at;
  });
  const table = text.length;
  text += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n${places.map((p) => `${String(p).padStart(10, "0")} 00000 n \n`).join("")}`;
  return Buffer.from(`${text}trailer<</Size ${objects.length + 1}/Root 1 0 R>>\nstartxref\n${table}\n%%EOF`, "latin1");
}
const LEASE = pdf(
  ["Your lease", "The rent is $950 a month. Call 312-555-0142.", "Pets need written approval."],
  ["Ending it", "Either side may end this lease with 60 days written notice."],
);

/** One page that is only a picture: a grey square, as large as the page. */
const SCAN = Buffer.from(
  ((): string => {
    const objects = [
      "<</Type/Catalog/Pages 2 0 R>>",
      "<</Type/Pages/Kids[3 0 R]/Count 1>>",
      "<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Resources<</XObject<</P 5 0 R>>>>/Contents 4 0 R>>",
      "<</Length 26>>stream\n612 0 0 792 0 0 cm /P Do  \nendstream",
      "<</Type/XObject/Subtype/Image/Width 1/Height 1/ColorSpace/DeviceGray/BitsPerComponent 8/Length 1>>stream\n\xee\nendstream",
    ];
    let text = "%PDF-1.4\n";
    const places = objects.map((object, i) => {
      const at = text.length;
      text += `${i + 1} 0 obj\n${object}\nendobj\n`;
      return at;
    });
    const table = text.length;
    text += `xref\n0 6\n0000000000 65535 f \n${places.map((p) => `${String(p).padStart(10, "0")} 00000 n \n`).join("")}`;
    return `${text}trailer<</Size 6/Root 1 0 R>>\nstartxref\n${table}\n%%EOF`;
  })(),
  "latin1",
);

/** Choose the second mode and upload a file. */
async function upload(page: Page, buffer = LEASE, name = "my-lease.pdf") {
  await page.getByRole("button", { name: "Upload your own PDF" }).click();
  await page.getByTestId("pdf-input").setInputFiles({ name, mimeType: "application/pdf", buffer });
}
/** Ask a typed question. */
async function ask(page: Page, question: string) {
  await page.getByLabel("Your question").fill(question);
  await page.getByRole("button", { name: "Send" }).click();
}

test.beforeEach(async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  await page.getByRole("button", { name: "Try the demo" }).click();
  await arrive(page);
  (page as any).errors = errors;
});
test.afterEach(({ page }) => expect((page as any).errors).toEqual([]));

test("a question about an uploaded PDF opens the page with its quote", async ({ page }) => {
  await upload(page);
  await expect(page.getByText("I've read your PDF.")).toBeVisible();
  const pane = page.getByRole("region", { name: "Your PDF", exact: true });
  await expect(pane.getByText("my-lease.pdf")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Page 1 of 2" })).toBeVisible();
  await ask(page, "How do I end the lease?");
  await expect(page.getByText("Give 60 days written notice")).toBeVisible();
  await expect(page.getByText("1 quote checked against your PDF")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Page 2 of 2" })).toBeVisible();
  await expect(pane.locator(".mark").first()).toBeVisible();
});

test("a phone number from a PDF can't be tapped, and only the handbook has voice and letters", async ({ page }) => {
  await expect(page.getByRole("button", { name: "Talk" })).toBeVisible();
  await upload(page);
  await ask(page, "What is the rent?");
  await expect(page.getByText("Call 312-555-0142").first()).toBeVisible();
  await expect(page.locator('a[href^="tel:"]')).toHaveCount(0);
  for (const name of ["Talk", "Show a letter", "Upload a letter"]) {
    await expect(page.getByRole("button", { name })).toHaveCount(0);
  }
});

test("a PDF without an answer never sends anyone to the health plan", async ({ page }) => {
  await upload(page);
  await ask(page, "Can I park?");
  await expect(page.getByText("If the PDF doesn't say, I won't guess.")).toBeVisible();
  await expect(page.getByText("Member Services")).toHaveCount(0);
});

test("the two kinds of chat keep to their own document", async ({ page }) => {
  const sent: { url: string; body: string }[] = [];
  page.on("request", (r) => r.method() === "POST" && /ask$/.test(r.url()) && sent.push({ url: r.url(), body: r.postData() ?? "" }));
  await upload(page);
  await ask(page, "What is the rent?");
  await expect(page.getByText("The rent is $950 a month.").first()).toBeVisible();
  await page.getByRole("button", { name: "New chat" }).click();
  await expect(page.getByRole("region", { name: "Member handbook" })).toBeVisible();
  await ask(page, "How do I get a ride?");
  await expect(page.getByText("Rides to appointments are free.")).toBeVisible();
  expect(sent).toHaveLength(2);
  expect(sent[0]!.url).toContain("/api/document/");
  expect(sent[1]!.url).toMatch(/\/api\/ask$/);
  expect(sent[1]!.body).not.toContain("950");
  expect(sent.map((s) => s.body).join()).not.toContain("my-lease"); // the name stays in the browser
  // Going back shows the PDF again.
  if (!(await page.locator(".sidebar.open").count())) await page.locator(".sidebar .toggle").click();
  await page.locator(".chat-list .chat", { hasText: "my-lease.pdf" }).click();
  await expect(page.getByRole("region", { name: "Your PDF", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Page 1 of 2" })).toBeVisible();
});

test("files that can't be used say why, and another can be tried", async ({ page }) => {
  await upload(page, Buffer.from("not a pdf"), "notes.pdf");
  await expect(page.getByRole("alert")).toHaveText("That file isn't a PDF. Please choose a PDF.");
  await page.getByTestId("pdf-input").setInputFiles({ name: "empty.pdf", mimeType: "application/pdf", buffer: pdf([]) });
  await expect(page.getByRole("alert")).toContainText("I couldn't find any words in this PDF.");
  await page.getByTestId("pdf-input").setInputFiles({ name: "long.pdf", mimeType: "application/pdf", buffer: pdf(...Array(501).fill(["Hi"])) });
  await expect(page.getByRole("alert")).toHaveText("This PDF has 501 pages. I can read up to 500.");
  await page.getByTestId("pdf-input").setInputFiles({ name: "lease.pdf", mimeType: "application/pdf", buffer: LEASE });
  await expect(page.getByText("I've read your PDF.")).toBeVisible();
});

test("a PDF the server has forgotten is read again without a fuss", async ({ page }) => {
  let id = "";
  // Fetched here and then passed on, because the browser may drop a reply before a test can read it.
  // Only the first upload counts, and the last line of its reply is the result.
  const first = async (route: Route) => {
    const response = await route.fetch();
    const body = await response.text();
    id = JSON.parse(body.trim().split("\n").at(-1)!).result.id;
    await route.fulfill({ response, body });
  };
  await page.route("**/api/document", first, { times: 1 });
  await upload(page);
  await expect(page.getByText("I've read your PDF.")).toBeVisible();
  await expect.poll(() => id).not.toBe("");
  expect((await page.request.delete(`/api/document/${id}`)).status()).toBe(204);
  await ask(page, "What is the rent?");
  await expect(page.getByText("The rent is $950 a month.").first()).toBeVisible();
  // The PDF itself has the same words, so this is what shows that Nora answered.
  await expect(page.getByText("quote checked against your PDF")).toBeVisible();
});

test("a scan is read, and its quote is marked where the words are in the picture", async ({ page }) => {
  await upload(page, SCAN, "scan.pdf");
  await expect(page.getByText("I read these pages from pictures, so check important numbers on the page: 1.")).toBeVisible();
  const pane = page.getByRole("region", { name: "Your PDF", exact: true });
  await expect(pane.getByRole("combobox", { name: "Sections" })).toContainText("Your lease");
  await expect(pane.getByRole("button", { name: "Explain this page" })).toBeVisible();
  await ask(page, "What is the rent?");
  await expect(page.getByText("The rent is $950 a month.").first()).toBeVisible();
  await expect(page.locator(".citations .chart")).toContainText("Read from a picture");
  await expect(page.getByText("quote checked against your PDF")).toHaveCount(0); // it is our reading, not the PDF's text
  const mark = (await pane.locator(".mark").first().boundingBox())!;
  const sheet = (await pane.locator('[data-page="1"]').boundingBox())!;
  expect((mark.x - sheet.x) / sheet.width).toBeCloseTo(0.1, 1);
  expect((mark.y - sheet.y) / sheet.height).toBeCloseTo(0.15, 1);
  await pane.getByLabel("Find a word in the PDF").fill("rent");
  await pane.getByRole("button", { name: "Find", exact: true }).click();
  await expect(pane.getByRole("status")).toHaveText("1 of 1 page, in a picture");
});

test("a very long PDF shows how far it is, and the answer says how much was read", async ({ page }) => {
  const notes = Array.from({ length: 28 }, (_, i) => `Week ${i + 1}: the harbor lights were checked, and the weather was fair again.`);
  const pages = Array.from({ length: 30 }, (_, i) => (i === 19 ? ["Your lease", "The rent is $950 a month. Call 312-555-0142.", ...notes.slice(0, 10)] : [`Notes ${i + 1}`, ...notes.slice(0, 22)]));
  await page.getByRole("button", { name: "Upload your own PDF" }).click();
  await page.getByTestId("pdf-input").setInputFiles({ name: "long.pdf", mimeType: "application/pdf", buffer: pdf(...pages) });
  await expect(page.getByRole("progressbar", { name: "Reading your PDF" })).toBeVisible();
  await expect(page.getByText("Getting a long PDF ready to search")).toBeVisible();
  await expect(page.getByText("I've read your PDF.")).toBeVisible();
  await ask(page, "What is the rent?");
  await expect(page.getByText("The rent is $950 a month.").first()).toBeVisible();
  await expect(page.getByText(/This PDF is long, so I read the pages that fit your question best: \d+ of 30\./)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Page 20 of 30" })).toBeVisible();
});

test("deleting the chat deletes the PDF on the server", async ({ page }) => {
  await upload(page);
  await expect(page.getByText("I've read your PDF.")).toBeVisible();
  if (!(await page.locator(".sidebar.open").count())) await page.locator(".sidebar .toggle").click();
  const gone = page.waitForRequest((r) => r.method() === "DELETE" && r.url().includes("/api/document/"));
  await page.getByRole("button", { name: "Delete chat: my-lease.pdf" }).click();
  await page.getByRole("button", { name: "Delete chat", exact: true }).click();
  await gone;
  await expect(page.getByRole("region", { name: "Member handbook" })).toBeVisible();
});

test("the upload choice fits on a phone", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 740 });
  await upload(page);
  await ask(page, "What is the rent?");
  await expect(page.getByText("The rent is $950 a month.").first()).toBeVisible();
  await page.getByRole("button", { name: "PDF", exact: true }).click();
  await expect(page.getByRole("region", { name: "Your PDF", exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
});

test("an uploaded PDF can be maximized, and Escape brings its chat back", async ({ page }) => {
  await upload(page);
  await ask(page, "How do I end the lease?");
  await expect(page.getByText("1 quote checked against your PDF")).toBeVisible();
  const sheet = page.locator('[data-page="2"]');
  const before = (await sheet.boundingBox())!.width;
  await page.getByRole("button", { name: "Maximize" }).click();
  await expect.poll(async () => (await sheet.boundingBox())!.width).toBeGreaterThan(before * 1.5);
  await expect(page.locator(".mark").first()).toBeInViewport();
  await page.keyboard.press("Escape");
  await expect(page.getByLabel("Your question")).toBeInViewport();
  await expect(page.locator(".mark").first()).toBeInViewport();
});
