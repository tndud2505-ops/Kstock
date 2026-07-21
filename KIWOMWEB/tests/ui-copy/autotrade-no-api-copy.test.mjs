import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";

const rootDir = path.resolve(import.meta.dirname, "..", "..");

const targets = [
  "src/components/layout/TopStatusBar.tsx",
  "src/pages/operator/AutoTradePage.tsx",
  "src/utils/autotradeOperatorSummary.ts",
];

test("autotrade user-facing fallback copy uses 키움 instead of API", () => {
  for (const relativePath of targets) {
    const absolutePath = path.join(rootDir, relativePath);
    const contents = fs.readFileSync(absolutePath, "utf8");

    assert.equal(
      contents.includes("API 연결 확인"),
      false,
      `${relativePath} still exposes API 연결 확인`,
    );
    assert.equal(
      contents.includes("키움 연결 확인"),
      true,
      `${relativePath} should expose 키움 연결 확인`,
    );
  }
});
