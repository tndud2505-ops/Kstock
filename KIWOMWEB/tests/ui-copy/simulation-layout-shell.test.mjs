import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";

const rootDir = path.resolve(import.meta.dirname, "..", "..");
const simulationPagePath = path.join(rootDir, "src/pages/public-safe/SimulationPage.tsx");

test("simulation page stays inside the shared public-safe panel shell", () => {
  const contents = fs.readFileSync(simulationPagePath, "utf8");

  assert.equal(
    contents.includes('import { Panel } from "../../components/common/Panel";'),
    true,
    "SimulationPage should import the shared Panel shell",
  );
  assert.match(
    contents,
    /<Panel[\s\S]*className="page-main page-main-wide/,
    "SimulationPage should render inside the shared page-main panel shell",
  );
  assert.match(
    contents,
    /<Panel[\s\S]*hideHeader/,
    "SimulationPage should hide the standalone panel header to keep the content compact",
  );
  assert.equal(
    contents.includes("simulation-v2-route-summary"),
    false,
    "SimulationPage should not keep the extra route summary copy",
  );
});
