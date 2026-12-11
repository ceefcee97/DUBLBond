import { defineConfig } from "@playwright/test";
import { resolve } from "node:path";

export const origin = "http://127.0.0.1:4318";

export default defineConfig({
  testDir: "./gui-tests",
  workers: 1,
  outputDir: "./test-results/gui",
  expect: { timeout: 8000 },
  timeout: 90_000,
  use: {
    baseURL: origin,
    actionTimeout: 12000,
    serviceWorkers: "block",
    viewport: { width: 1250, height: 1000 },
    launchOptions: {
      args: ["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"],
    },
  },
  webServer: {
    cwd: resolve(".."),
    command:
      process.env.DUBLBOND_GUI_COMMAND ??
      "uv run --locked --extra gui dublbond gui --no-browser --port 4318",
    url: origin + "/api/v1/health",
    env: {
      DUBLBOND_GUI_DATA:
        process.env.DUBLBOND_GUI_DATA ?? resolve("test-results", "local-data"),
      DUBLBOND_DEV_ASSETS:
        process.env.DUBLBOND_TEST_PACKAGED === "1" ? "" : resolve("dist"),
    },
    reuseExistingServer: false,
  },
});
