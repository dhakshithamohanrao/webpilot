import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The built page is committed, so that starting WebPilot does not need Node.
export default defineConfig({
  plugins: [react()],
  build: {
    outDir: "../api/static",
    emptyOutDir: true,
    assetsInlineLimit: 0,
    rollupOptions: {
      output: { entryFileNames: "app.js", assetFileNames: "app[extname]" },
    },
  },
  server: {
    proxy: {
      "/options": "http://localhost:8800",
      "/runs": { target: "http://localhost:8800", ws: true },
    },
  },
});
