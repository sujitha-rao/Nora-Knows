/** One full spoken conversation with the real GPT-Live, using a recorded voice and video. */

import { expect, test } from "@playwright/test";

test("GPT-Live hears a question, reads the letter on camera and speaks the dates", async ({ page }) => {
  // Keep a record of every event on the data channel, for debugging a failed run.
  await page.addInitScript(() => {
    const log: string[] = ((window as any).liveLog = []);
    const create = RTCPeerConnection.prototype.createDataChannel;
    RTCPeerConnection.prototype.createDataChannel = function (...args) {
      const channel = create.apply(this, args);
      const send = channel.send.bind(channel);
      channel.send = (data: any) => (log.push(`> ${data}`), send(data));
      channel.addEventListener("message", ({ data }) => log.push(`< ${data}`));
      return channel;
    };
  });
  const problems: string[] = [];
  page.on("console", (m) => m.type() !== "info" && problems.push(m.text()));
  await page.goto("/");
  await page.getByRole("button", { name: "Continue as demo member" }).click();
  await page.getByRole("button", { name: "Show a letter" }).click();
  await page.getByRole("button", { name: "Talk" }).click();
  try {
    await expect(page.getByText("Listening")).toBeVisible({ timeout: 20_000 });
    await expect(page.getByText("File an appeal", { exact: true })).toBeVisible({ timeout: 45_000 });
    await page.waitForTimeout(8000);
    await page.screenshot({ path: "../evals/results/live.png" });
    await expect(page.getByRole("button", { name: "Page 34" }).first()).toBeVisible({ timeout: 50_000 });
    await page.waitForTimeout(6000);
  } finally {
    console.log(await page.locator(".messages").innerText());
    const log: string[] = await page.evaluate(() => (window as any).liveLog);
    console.log(log.filter((l) => !l.includes("transcript.delta")).map((l) => l.slice(0, 500)).join("\n"));
    console.log("console:", problems);
    await page.getByRole("button", { name: "End", exact: true }).click().catch(() => {});
    await page.waitForTimeout(500);
  }
});
