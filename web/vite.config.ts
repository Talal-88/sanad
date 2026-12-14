import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// In development the Python API runs separately (`sanad serve`); Vite forwards /api to it.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
  test: {
    environment: "jsdom",
  },
});
