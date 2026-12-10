import test from "node:test";
import assert from "node:assert/strict";
import { buildSync } from "esbuild";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
const here = dirname(fileURLToPath(import.meta.url));
const compiled = buildSync({ entryPoints: [resolve(here, "../../../../ui-shared/utils/leadLagEvidence.ts")], bundle: true, write: false, platform: "node", format: "esm" });
const { leadLagEvidenceFor, leadLagDirectionAgreement, buildLeadLagPriceComparison } = await import(`data:text/javascript;base64,${Buffer.from(compiled.outputFiles[0].text).toString("base64")}`);

test("pair evidence and price history preserve target identity, common dates and snapshot cutoff", () => {
  const row = { code: "F", leader_code: "L", lead_lag_days: 2, lead_lag_status: "waiting", lead_lag_evidence: { leader_code: "L", follower_code: "F", optimal_lag: 2, lag_correlation: 0.3 } };
  assert.equal(leadLagEvidenceFor(row), row.lead_lag_evidence);
  assert.equal(leadLagEvidenceFor({ ...row, lead_lag_evidence: null }), null);
  assert.equal(leadLagEvidenceFor({ ...row, leader_code: "other" }), null);
  assert.equal(leadLagEvidenceFor({ ...row, lead_lag_days: 1 }), null);
  assert.equal(leadLagEvidenceFor({ ...row, lead_lag_status: "leader" }), null);
  assert.equal(leadLagDirectionAgreement(row.lead_lag_evidence), null); // Correlation cannot supply counts.
  const observed = { ...row.lead_lag_evidence, direction_observation_count: 10, direction_match_count: 6, sample_count: 10 };
  assert.deepEqual(leadLagDirectionAgreement(observed), { total: 10, matched: 6, opposite: 4, percent: 60 });
  assert.equal(leadLagDirectionAgreement({ ...observed, direction_match_count: 11 }), null);
  const points = buildLeadLagPriceComparison({ candles: [{ date: "20261110", close: 200 }, { date: "20261111", close: 210 }, { date: "20261112", close: 220 }, { date: "20261113", close: 230 }] },
    { candles: [{ date: "2026-11-10", close: 100 }, { date: "2026-11-12", close: 105 }, { date: "2026-11-13", close: 110 }] }, "2026-11-12");
  assert.deepEqual(points.map(point => point.date), ["2026-11-10", "2026-11-12"]);
  assert.equal(points[0].stock, 100);
  assert.equal(points[1].stockClose, 220);
  assert.equal(points[1].leaderClose, 105);
  assert.ok(Math.abs(points[1].stock - 110) < 1e-10);
  assert.equal(points[1].leader, 105);
  assert.throws(() => buildLeadLagPriceComparison({ candles: [{ date: "20261110", close: 100 }, { date: "20261110", close: 101 }] }, { candles: [] }), /서로 다른 종가/);
});
