import { cpSync, existsSync, readdirSync } from "node:fs";
import { resolve } from "node:path";
import { defineConfig, type Plugin, type ResolvedConfig } from "vite";
import react from "@vitejs/plugin-react";

const sharedUiRoot = new URL("../ui-shared/", import.meta.url).pathname;

function publicFilesWithoutExportRecovery(): Plugin {
  let config: ResolvedConfig;
  return {
    name: "public-files-without-export-recovery",
    apply: "build",
    configResolved(resolved) { config = resolved; },
    generateBundle(output, _bundle, isWrite) {
      if (!isWrite || !config.publicDir || !existsSync(config.publicDir)) return;
      const outDir = resolve(config.root, output.dir || config.build.outDir);
      // Vite has emptied outDir; copy public assets before emitted bundles.
      // Retained exporter checkpoints/backups stay available at their source.
      for (const entry of readdirSync(config.publicDir, { withFileTypes: true })) {
        if (entry.isDirectory() && /^\.data-(staging|backup|failed)-/.test(entry.name)) continue;
        cpSync(resolve(config.publicDir, entry.name), resolve(outDir, entry.name), {
          recursive: true,
          dereference: true,
        });
      }
    },
  };
}

export default defineConfig(({ isPreview }) => ({
  appType: isPreview ? "mpa" : "spa",
  plugins: [react(), publicFilesWithoutExportRecovery()],
  build: { copyPublicDir: false },
  resolve: {
    alias: {
      "@shared": sharedUiRoot,
    },
    preserveSymlinks: true,
  },
  server: {
    host: "0.0.0.0",
    port: 5174,
    proxy: {
      "/api": "http://127.0.0.1:8100",
      "/health": "http://127.0.0.1:8100",
    },
  },
  preview: {
    host: "0.0.0.0",
    port: 4174,
  },
}));
