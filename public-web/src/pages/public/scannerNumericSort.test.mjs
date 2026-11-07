import test from "node:test";
import assert from "node:assert/strict";
import { buildSync } from "esbuild";
import { fileURLToPath } from "node:url";

const compiled = buildSync({ entryPoints: [fileURLToPath(new URL("./scannerNumericSort.ts", import.meta.url))], bundle: true, write: false, platform: "node", format: "esm" });
const { compareScannerNumbers } = await import(`data:text/javascript;base64,${Buffer.from(compiled.outputFiles[0].text).toString("base64")}`);

test("scanner numeric sort keeps missing readings behind finite scores in both directions with stable ties", () => {
  const rows = [
    { code: "001", value: null }, { code: "002", value: -Infinity },
    { code: "003", value: NaN }, { code: "004", value: Infinity },
    { code: "005", value: undefined }, { code: "009", value: 99 },
    { code: "008", value: 50 }, { code: "007", value: 0 },
    { code: "006", value: -9 }, { code: "010", value: 99 },
  ];
  for (const direction of ["asc", "desc"]) {
    const compare = (a, b) => compareScannerNumbers(a.value, b.value, direction) || a.code.localeCompare(b.code);
    const sorted = [...rows].sort(compare);
    assert.deepEqual(sorted.slice(0, 5).map(row => row.code), direction === "asc"
      ? ["006", "007", "008", "009", "010"] : ["009", "010", "008", "007", "006"]);
    assert.deepEqual(sorted.slice(5).map(row => row.code), ["001", "002", "003", "004", "005"]);
    for (let i = 0; i < sorted.length; i++) {
      assert.equal(compare(sorted[i], sorted[i]), 0);
      for (let j = i + 1; j < sorted.length; j++) {
        assert.ok(compare(sorted[i], sorted[j]) < 0);
        assert.ok(compare(sorted[j], sorted[i]) > 0);
      }
    }
  }
});
