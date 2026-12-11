import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  base: "./",
  resolve: { alias: [{ find: /^events$/, replacement: "events/" }] },
  build: {
    license: { fileName: "BUNDLED_LICENSES.md" },
    rolldownOptions: { input: ["index.html", "spike.html"] },
  },
  plugins: [react()],
});
