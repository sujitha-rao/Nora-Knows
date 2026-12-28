/** Unit and browser tests. They run the real server with a scripted stand-in for OpenAI. */

import { defineConfig, devices } from "@playwright/test";

const python = process.env.NORA_PYTHON ?? "../.venv/bin/python";

export default defineConfig({
  testDir: "tests",
  forbidOnly: !!process.env.CI,
  reporter: "list",
  // GitHub's computers can be slow, so wait longer for something to appear. What must appear is the same.
  timeout: 60_000,
  expect: { timeout: 15_000 },
  use: { baseURL: "http://127.0.0.1:8123" },
  projects: [
    { name: "unit", testDir: "tests/unit" },
    {
      name: "e2e",
      testDir: "tests/e2e",
      use: {
        ...devices["Desktop Chrome"],
        channel: "chrome",
        // Chrome supplies a made-up camera and microphone.
        permissions: ["camera", "microphone"],
        launchOptions: { args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"] },
      },
    },
  ],
  // The second copy has an access code, for the sign-in tests.
  webServer: [
    { port: "8123", code: "" },
    { port: "8124", code: "made-up-code" },
  ].map(({ port, code }) => ({
    command: `${python} -m tests.fake_server`,
    cwd: "../backend",
    url: `http://127.0.0.1:${port}/api/health`,
    env: { NORA_E2E_PORT: port, NORA_E2E_CODE: code },
    reuseExistingServer: false,
  })),
});
