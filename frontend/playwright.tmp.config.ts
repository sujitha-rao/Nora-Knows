import { defineConfig, devices } from "@playwright/test";
import path from "node:path";

/** Talks to the real GPT-Live, so it costs a few cents a run. Needs a key in .env, and macOS. */
const media = path.resolve("../evals/results/live-media");

export default defineConfig({
  testDir: "tests/live",
  timeout: 120_000,
  reporter: "list",
  use: {
    ...devices["Desktop Chrome"],
    baseURL: "http://127.0.0.1:8011",
    channel: "chrome",
    permissions: ["camera", "microphone"],
    launchOptions: {
      args: [
        "--use-fake-device-for-media-stream",
        "--use-fake-ui-for-media-stream",
        `--use-file-for-fake-video-capture=${media}/camera.mjpeg`,
        `--use-file-for-fake-audio-capture=${media}/voice.wav%noloop`,
      ],
    },
  },
  webServer: {
    command: `.venv/bin/python evals/live_media.py ${media} && .venv/bin/python -m uvicorn nora.main:app --port 8011`,
    cwd: "..",
    url: "http://127.0.0.1:8011/api/health",
  },
});
