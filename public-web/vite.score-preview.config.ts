import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Dedicated entry and output: this preview never enters the site's release build.
export default defineConfig({
  plugins: [react()],
  appType: "mpa",
  cacheDir: ".vite-score-preview",
  resolve: {
    alias: { "@shared": fileURLToPath(new URL("../ui-shared/", import.meta.url)) },
    preserveSymlinks: true,
  },
  server: { host: "127.0.0.1", port: 4286, strictPort: true },
  preview: { host: "127.0.0.1", port: 4286, strictPort: true },
  build: {
    outDir: "dist-score-preview",
    copyPublicDir: false,
    rollupOptions: { input: fileURLToPath(new URL("./score-studio-preview.html", import.meta.url)) },
  },
});
