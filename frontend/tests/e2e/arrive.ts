/** Waiting for the app to be in place after signing in. */

import { expect, type Page } from "@playwright/test";

/**
 * Wait until the first page's picture has grown into the handbook. Until then the handbook can't feel
 * the mouse, and Playwright scrolls it while it tries to click there, so nothing should be measured yet.
 */
export async function arrive(page: Page) {
  await page.getByLabel("Your question").waitFor(); // signing in can be slow on a busy computer
  await expect(page.locator("html")).not.toHaveClass(/entering/);
}
