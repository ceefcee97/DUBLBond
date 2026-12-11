import { defineConfig } from "@playwright/test";

export const origin = "http://127.0.0.1:4317";

export default defineConfig({
  testDir: "./tests",
  use: {
    baseURL: origin,
    serviceWorkers: "block",
    viewport: { width: 1250, height: 1000 },
    launchOptions: {
      args: ["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"],
    },
  },
  webServer: {
    command:
      "node node_modules/vite/bin/vite.js preview --host 127.0.0.1 --port 4317 --strictPort",
    url: origin,
    reuseExistingServer: false,
  },
});
