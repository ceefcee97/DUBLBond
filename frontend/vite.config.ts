import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  base: "./",
  resolve: { alias: [{ find: /^events$/, replacement: "events/" }] },
  plugins: [react()],
});
