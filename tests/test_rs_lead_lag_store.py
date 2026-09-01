from __future__ import annotations

import copy
import hashlib

import pytest

from domains.rs.rs_lead_lag_store import (
    RSLeadLagPayloadError,
    load_rs_lead_lag_payload,
    rs_lead_lag_industry_detail,
    rs_lead_lag_manifest,
    write_rs_lead_lag_payload,
)


def _payload() -> dict:
    digest = hashlib.sha256(b"fixture").hexdigest()
    return {
        "schema_version": 1,
        "analysis_model_version": "industry_lead_lag_v1",
        "status": "ready",
        "as_of_date": "2026-08-31",
        "source_snapshot_scanned_at": "2026-08-31T16:00:00+09:00",
        "universe_fingerprint": digest,
        "formula_fingerprint": digest,
        "default_weights": {},
        "industries": [{"industry_key": "semiconductor", "industry_label": "반도체"}],
        "score_inputs": {"leaders": [], "pairs": []},
        "industry_details": {
            "semiconductor": {"industry_key": "semiconductor", "leaders": [], "followers": []}
        },
    }


def test_store_round_trip_and_manifest_split(tmp_path):
    path = tmp_path / "analysis.json"
    write_rs_lead_lag_payload(path, _payload())
    loaded = load_rs_lead_lag_payload(path)

    assert "industry_details" not in rs_lead_lag_manifest(loaded)
    assert rs_lead_lag_industry_detail(loaded, "semiconductor")["industry_key"] == "semiconductor"


def test_store_rejects_summary_detail_mismatch_and_unsafe_key():
    mismatch = copy.deepcopy(_payload())
    mismatch["industry_details"] = {}
    with pytest.raises(RSLeadLagPayloadError, match="summary/detail"):
        rs_lead_lag_manifest(mismatch)

    with pytest.raises(KeyError):
        rs_lead_lag_industry_detail(_payload(), "../semiconductor")
