import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

const requirePublic = createRequire(new URL("../../../package.json", import.meta.url));
const ts = requirePublic("typescript");
const { outputText } = ts.transpileModule(readFileSync(new URL("./watchlistWindow.ts", import.meta.url), "utf8"), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
});
function load(browser) {
  const exports = {};
  new Function("exports", "window", outputText)(exports, browser);
  return exports.openWatchlistWindow;
}

test("watchlist opens separately, reuses its window and never rewrites the scanner location", () => {
  const calls = [], popup = { closed: false, opener: {}, focused: 0, focus() { this.focused++; } };
  const browser = { screen: { availWidth: 1440, availHeight: 900 }, location: { href: "https://example.test/?q=삼성&rule=test" },
    open(...args) { calls.push(args); return popup; } };
  const open = load(browser), before = browser.location.href;
  assert.equal(open(), true);
  assert.equal(open(), true);
  assert.equal(calls.length, 1);
  assert.equal(calls[0][0], "/watchlist");
  assert.equal(popup.opener, null);
  assert.equal(browser.location.href, before);
  popup.closed = true;
  assert.equal(open(), true);
  assert.equal(calls.length, 2);
});

test("blocked or unavailable popup keeps ordinary link fallback available", () => {
  assert.equal(load(undefined)(), false);
  assert.equal(load({ open() { return null; } })(), false);
  assert.equal(load({ open() { throw new Error("blocked"); } })(), false);
});
