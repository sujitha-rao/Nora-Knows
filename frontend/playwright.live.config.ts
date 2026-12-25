/** The voice and camera check with the real GPT-Live. Run: npm run live-check */

import { defineConfig, devices } from "@playwright/test";
import path from "node:path";

/** Talks to the real GPT-Live, so it costs a few cents a run. Needs a key in .env, and macOS. */
const media = path.resolve("../evals/results/live-media");
/** Set NORA_LIVE_PORT when your own copy of Nora is using the usual one. */
const site = `http://127.0.0.1:${process.env.NORA_LIVE_PORT ?? 8000}`;

export default defineConfig({
  testDir: "tests/live",
  timeout: 120_000,
  reporter: "list",
  use: {
    ...devices["Desktop Chrome"],
    baseURL: site,
    channel: "chrome",
    permissions: ["camera", "microphone"],
  },
  // Each test hears its own recording, and both see the same letter.
  projects: ["questions", "job"].map((name) => ({
    name,
    testMatch: `${name}.spec.ts`,
    use: {
      launchOptions: {
        args: [
          "--use-fake-device-for-media-stream",
          "--use-fake-ui-for-media-stream",
          `--use-file-for-fake-video-capture=${media}/camera.mjpeg`,
          `--use-file-for-fake-audio-capture=${media}/${name}.wav%noloop`,
        ],
      },
    },
  })),
  webServer: {
    command: `.venv/bin/python evals/live_media.py ${media} && .venv/bin/python -m uvicorn nora.main:app --port ${new URL(site).port}`,
    cwd: "..",
    url: `${site}/api/health`,
    env: { NORA_ALLOWED_ORIGINS: JSON.stringify([site]) },
  },
});
