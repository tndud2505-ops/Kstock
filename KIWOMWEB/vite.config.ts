import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const sharedUiRoot = new URL("../ui-shared/", import.meta.url).pathname;

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@shared": sharedUiRoot,
    },
    preserveSymlinks: true,
  },
  server: {
    host: "0.0.0.0",
    port: 5173,
    proxy: {
      "/api": "http://127.0.0.1:8000",
      "/health": "http://127.0.0.1:8000",
    },
  },
  preview: {
    host: "0.0.0.0",
    port: 4173,
  },
});
