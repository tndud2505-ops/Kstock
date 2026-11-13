import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

const requirePublic = createRequire(new URL("../../../package.json", import.meta.url));
const ts = requirePublic("typescript");
const source = readFileSync(new URL("./browserResearchStorage.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
});
class ChangeEvent extends Event {}
const load = browser => {
  const exported = {};
  new Function("exports", "window", "CustomEvent", outputText)(exported, browser, ChangeEvent);
  return exported;
};
const { BROWSER_RESEARCH_STORAGE_KEY: KEY, BROWSER_RESEARCH_CHANGE_EVENT: CHANGE } = load(undefined);
const data = (watchlist = [], searches = []) => ({ version: 1, watchlist, searches });
const search = (id = "saved_1", name = "추세", query = "q=sample") => ({ id, name, query });

function browserWith(initial) {
  const values = new Map(initial === undefined ? [] : [[KEY, initial]]);
  const browser = new EventTarget();
  browser.values = values;
  browser.writeCount = 0;
  browser.blockRead = false;
  browser.blockWrite = false;
  browser.localStorage = {
    getItem(key) { if (browser.blockRead) throw new Error("denied"); return values.get(key) ?? null; },
    setItem(key, value) { if (browser.blockWrite) throw new Error("quota"); browser.writeCount++; values.set(key, value); },
  };
  browser.storageEvent = (key, storageArea = browser.localStorage) => browser.dispatchEvent(Object.assign(new Event("storage"), { key, storageArea }));
  return browser;
}

test("server and first read never write; unavailable storage rejects mutation", () => {
  const server = load(undefined);
  assert.deepEqual(server.readBrowserResearch(), { watchlist: [], searches: [], error: null });
  assert.equal(server.saveBrowserSearch("검색", "q=test").success, false);
  assert.doesNotThrow(server.subscribeBrowserResearch(() => {}));
  const browser = browserWith();
  assert.deepEqual(load(browser).readBrowserResearch(), { watchlist: [], searches: [], error: null });
  assert.equal(browser.writeCount, 0);
  browser.blockRead = true;
  const result = load(browser).toggleBrowserWatchlist("005930");
  assert.equal(result.success, false);
  assert.ok(result.error);
  assert.equal(browser.writeCount, 0);
});

test("malformed and future storage remains byte-for-byte intact while safe entries stay readable", () => {
  const samples = ["", "{broken", "null", "[]", JSON.stringify(data(["005930", "999999", 5930, "12345"], [search(), { id: "bad", name: "", query: "q=x" }])),
    JSON.stringify({ ...data(["999999"], [search()]), version: 2 }),
    JSON.stringify({ ...data(["999999"]), prices: { "999999": 123 } }),
    JSON.stringify(data(["999999"], [{ ...search(), score: 90 }])),
    JSON.stringify(data(["999999"], [search(), search("other", "추세")])),
    JSON.stringify(data(["999999", "999999"], [search(), search()])),
  ];
  for (const raw of samples) {
    const browser = browserWith(raw), storage = load(browser);
    const before = storage.readBrowserResearch();
    assert.ok(before.error, raw);
    assert.equal(browser.writeCount, 0);
    assert.equal(storage.toggleBrowserWatchlist("000001").success, false);
    assert.equal(storage.saveBrowserSearch("새 검색", "q=new").success, false);
    assert.equal(storage.renameBrowserSearch("saved_1", "수정").success, false);
    assert.equal(storage.removeBrowserSearch("saved_1").success, false);
    assert.equal(browser.values.get(KEY), raw);
    assert.equal(browser.writeCount, 0);
  }
  const partial = load(browserWith(samples[4])).readBrowserResearch();
  assert.deepEqual(partial.watchlist, ["005930", "999999"]);
  assert.deepEqual(partial.searches, [search()]);
});

test("toggle, save, rename and delete persist only codes and named query strings", () => {
  const browser = browserWith(JSON.stringify(data(["999999"]))), storage = load(browser);
  assert.equal(storage.toggleBrowserWatchlist("005930").success, true);
  assert.deepEqual(storage.readBrowserResearch().watchlist, ["999999", "005930"]);
  assert.equal(storage.saveBrowserSearch("  관심 추세  ", "?watch=1&rule=first&page=8&rule=second&page=2").success, true);
  let saved = storage.readBrowserResearch().searches[0];
  assert.equal(saved.name, "관심 추세");
  assert.equal(saved.query, "watch=1&rule=first&rule=second");
  assert.ok(saved.id);
  assert.deepEqual(Object.keys(saved).sort(), ["id", "name", "query"]);
  assert.equal(storage.renameBrowserSearch(saved.id, "이름 변경").success, true);
  assert.equal(storage.readBrowserResearch().searches[0].name, "이름 변경");
  assert.equal(storage.toggleBrowserWatchlist("005930").success, true);
  assert.deepEqual(storage.readBrowserResearch().watchlist, ["999999"]);
  saved = storage.readBrowserResearch().searches[0];
  assert.equal(storage.removeBrowserSearch(saved.id).success, true);
  assert.deepEqual(storage.readBrowserResearch().searches, []);
  // The menu's one-step undo uses the public save API, with a fresh identity.
  assert.equal(storage.saveBrowserSearch(saved.name, saved.query).success, true);
  assert.equal(storage.readBrowserResearch().searches[0].query, saved.query);
  assert.deepEqual(Object.keys(JSON.parse(browser.values.get(KEY))).sort(), ["searches", "version", "watchlist"]);
  assert.deepEqual([...browser.values.keys()], [KEY]);
});

test("explicit watchlist add and remove preserve intent after changes from another window", () => {
  const browser = browserWith(JSON.stringify(data(["005930"], [search()]))), storage = load(browser);
  assert.equal(storage.addBrowserWatchlist("005930").success, true);
  assert.deepEqual(storage.readBrowserResearch().watchlist, ["005930"]);
  // Another window has already added the stock before this window's Add action.
  browser.values.set(KEY, JSON.stringify(data(["005930", "000660"], [search()])));
  assert.equal(storage.addBrowserWatchlist("000660").success, true);
  assert.deepEqual(storage.readBrowserResearch().watchlist, ["005930", "000660"]);
  assert.equal(storage.removeBrowserWatchlist("005930").success, true);
  assert.equal(storage.removeBrowserWatchlist("005930").success, true);
  assert.deepEqual(storage.readBrowserResearch(), { watchlist: ["000660"], searches: [search()], error: null });
  const before = browser.values.get(KEY);
  assert.equal(storage.addBrowserWatchlist("5930").success, false);
  assert.equal(storage.removeBrowserWatchlist("5930").success, false);
  assert.equal(browser.values.get(KEY), before);
});

test("invalid codes, blank names, duplicate names and missing identities never overwrite data", () => {
  const browser = browserWith(JSON.stringify(data(["000001"], [search()]))), storage = load(browser);
  const initial = browser.values.get(KEY);
  for (const code of ["5930", " 005930", "1234567", "ABCDEF", "00593A"]) assert.equal(storage.toggleBrowserWatchlist(code).success, false);
  for (const name of ["", "  ", "line\nbreak", "a".repeat(121)]) assert.equal(storage.saveBrowserSearch(name, "q=x").success, false);
  assert.equal(storage.saveBrowserSearch(" 추세 ", "q=changed").success, false);
  assert.equal(storage.renameBrowserSearch("missing", "유효").success, false);
  assert.equal(storage.removeBrowserSearch("missing").success, false);
  assert.equal(browser.values.get(KEY), initial);
  assert.equal(browser.writeCount, 0);
  assert.equal(storage.saveBrowserSearch("Another", "q=y").success, true);
  const other = storage.readBrowserResearch().searches[1];
  assert.equal(storage.renameBrowserSearch(other.id, "추세").success, false);
  assert.equal(storage.saveBrowserSearch("another", "q=z").success, false);
  assert.equal(storage.renameBrowserSearch(other.id, "Another").success, true);
});

test("query validation rejects routes and external URLs without restricting ordinary filter values", () => {
  const browser = browserWith(), storage = load(browser);
  for (const query of ["https://example.test/?q=x", "//example.test?q=x", "/anomaly?q=x", "javascript:alert(1)",
    "?https://example.test?q=x", "example.test", "q=x#fragment", "q=%ZZ", "q=%FF", "q=x\n", "q=x&=value", "q=x&&sort=name"]) {
    assert.equal(storage.normalizeSavedSearchQuery(query), null, query);
    assert.equal(storage.saveBrowserSearch("검색", query).success, false, query);
  }
  assert.equal(browser.writeCount, 0);
  assert.equal(storage.normalizeSavedSearchQuery(""), "");
  assert.equal(storage.normalizeSavedSearchQuery("?page=1&page=20"), "");
  assert.equal(storage.normalizeSavedSearchQuery("q=https%3A%2F%2Fexample.test%2Fa%23b&rule=x&rule=y"), "q=https%3A%2F%2Fexample.test%2Fa%23b&rule=x&rule=y");
  assert.equal(storage.saveBrowserSearch("검색 이름 ".repeat(10), `q=${"long".repeat(2000)}`).success, true);
});

test("blocked writes return failure, preserve persisted state and emit no success notification", () => {
  const browser = browserWith(JSON.stringify(data(["999999"], [search()]))), storage = load(browser);
  const initial = browser.values.get(KEY);
  let notifications = 0;
  const unsubscribe = storage.subscribeBrowserResearch(() => notifications++);
  browser.blockWrite = true;
  for (const result of [storage.toggleBrowserWatchlist("005930"), storage.saveBrowserSearch("새 검색", "q=new"),
    storage.renameBrowserSearch("saved_1", "변경"), storage.removeBrowserSearch("saved_1")]) {
    assert.equal(result.success, false);
    assert.ok(result.error);
    assert.deepEqual(result.watchlist, ["999999"]);
    assert.deepEqual(result.searches, [search()]);
  }
  assert.equal(notifications, 0);
  assert.equal(browser.values.get(KEY), initial);
  browser.blockWrite = false;
  assert.equal(storage.toggleBrowserWatchlist("005930").success, true);
  assert.equal(notifications, 1);
  unsubscribe();
});

test("each mutation reads the latest persisted state and preserves symbols absent from current results", () => {
  const browser = browserWith(JSON.stringify(data(["999999"], [search()]))), storage = load(browser);
  const stale = storage.readBrowserResearch();
  // Another component/tab writes before the original component's next action.
  browser.values.set(KEY, JSON.stringify(data(["999999", "005930"], [search(), search("external", "다른 탭", "rule=x")])));
  assert.equal(storage.renameBrowserSearch(stale.searches[0].id, "이름").success, true);
  assert.deepEqual(storage.readBrowserResearch().watchlist, ["999999", "005930"]);
  assert.deepEqual(storage.readBrowserResearch().searches.map(item => item.name), ["이름", "다른 탭"]);
  assert.equal(storage.toggleBrowserWatchlist("000001").success, true);
  assert.equal(storage.saveBrowserSearch("새 검색", "q=new").success, true);
  assert.equal(storage.removeBrowserSearch("saved_1").success, true);
  assert.deepEqual(storage.readBrowserResearch().watchlist, ["999999", "005930", "000001"]);
  assert.deepEqual(storage.readBrowserResearch().searches.map(item => item.name), ["다른 탭", "새 검색"]);
});

test("same-tab custom events and cross-tab storage/clear events refresh subscribers and clean up", () => {
  const browser = browserWith(), storage = load(browser);
  const received = [];
  const unsubscribe = storage.subscribeBrowserResearch(() => received.push(storage.readBrowserResearch()));
  storage.toggleBrowserWatchlist("005930");
  assert.deepEqual(received[0].watchlist, ["005930"]);
  browser.values.set(KEY, JSON.stringify(data(["999999"])));
  browser.storageEvent("other-key");
  browser.storageEvent(KEY, {}); // Session storage or a different storage area.
  assert.equal(received.length, 1);
  browser.storageEvent(KEY);
  assert.deepEqual(received[1].watchlist, ["999999"]);
  browser.values.clear();
  browser.storageEvent(null);
  assert.deepEqual(received[2].watchlist, []);
  unsubscribe();
  browser.dispatchEvent(new ChangeEvent(CHANGE));
  browser.storageEvent(KEY);
  assert.equal(received.length, 3);
});
