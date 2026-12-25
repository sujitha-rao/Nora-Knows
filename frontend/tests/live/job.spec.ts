/** A spoken request for an appeal, with the real GPT-Live and the real agent. */

import { expect, test } from "@playwright/test";

test("asking aloud for an appeal stops for a yes on screen, and then shows a draft", async ({ page }) => {
  const started: string[] = [];
  page.on("request", (r) => void (r.url().endsWith("/api/job") && r.method() === "POST" && started.push(r.postData()!)));
  await page.goto("/");
  await page.getByRole("button", { name: "Try the demo" }).click();
  await page.getByRole("button", { name: "Show a letter" }).click();
  await page.getByRole("button", { name: "Talk" }).click();
  try {
    const card = page.locator(".confirm");
    await expect(card).toBeVisible({ timeout: 80_000 });
    await expect(page.locator(".appeal textarea")).toHaveCount(0); // nothing is drafted before the yes
    await card.getByRole("button", { name: "Yes, draft it" }).click();
    await expect(page.locator(".appeal textarea").last()).toHaveValue(/physical therapy/i, { timeout: 40_000 });
    expect(started.length).toBeGreaterThan(0);
    await page.waitForTimeout(5000); // hear what she says about it
  } finally {
    console.log(await page.locator(".messages").innerText());
    await page.getByRole("button", { name: "End", exact: true }).click().catch(() => {});
    await page.waitForTimeout(500);
  }
});
