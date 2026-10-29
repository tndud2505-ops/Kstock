"""Private read-only ledger review / SQLite online backup; never submits orders."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.execution.entry_evidence import EntryEvidenceStore, build_evidence, evidence_path


def rows(path, field):
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    value = payload.get(field, []) if isinstance(payload, dict) else payload
    return list(value.values()) if isinstance(value, dict) else value


def restore_order_facts(store, orders):
    """Only fields actually retained by the historical BUY row are restored."""
    from domains.execution.entry_performance import canonical_fills, order_identity, strategy_owner
    normalized = [dict(row) for row in orders]
    for row in normalized:
        if row.get("action") != "BUY" or row.get("entry_evidence_id"):
            continue
        fills, _ = canonical_fills([row])
        if not fills:
            continue
        owner = strategy_owner(row)
        original = {**row, "source_session_date": str(row.get("ts") or "")[:10],
                    "evidence_provenance": "restored_order_only",
                    "calculation_id": order_identity(row), "policy_id": "unknown_historical_policy"}
        evidence = build_evidence(original, owner=owner, decision="historical_reconstruction",
            reason="only_original_order_fields; original decision scores and weights may be unknown",
            current_price=row.get("fill_price"), entry_kind="unknown",
            conditions={"historical_entry": {"state": "unknown", "reason": "no_pre_submit_entry_evidence_contract"}})
        # Restored facts are explicitly outside the new approved quantity policy.
        evidence.facts["policy_version"] = "unknown_historical_policy"
        from domains.execution.entry_evidence import EntryEvidenceV1, identity
        evidence = EntryEvidenceV1(evidence.candidate_id, identity("ee", evidence.facts), evidence.facts)
        refs = store.record(evidence, observed_at=row.get("filled_at") or row.get("ts"))
        store.event(refs, "historical_order_link", {"order_ref": order_identity(row),
            "restored_at_analysis": True, "original_intent_binding_unknown": True})
        row.update(refs)
    return normalized


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=ROOT)
    parser.add_argument("--as-of")
    parser.add_argument("--orders", type=Path)
    parser.add_argument("--positions", type=Path)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--restore-order-facts", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--backup", type=Path)
    parser.add_argument("--status", action="store_true", help="private database integrity and row counts only")
    args = parser.parse_args()
    store = EntryEvidenceStore(args.database or evidence_path(args.project_root))
    if args.status:
        import sqlite3
        if not store.path.is_file():
            print(json.dumps({"status":"absent","database":str(store.path)}))
            return 0
        with sqlite3.connect(store.path.resolve().as_uri()+"?mode=ro",uri=True) as connection:
            result = {"status":connection.execute("PRAGMA quick_check").fetchone()[0],"database":str(store.path)}
            for table in ("entry_evidence","entry_events","entry_intent_links"):
                result[table] = connection.execute("SELECT COUNT(*) FROM "+table).fetchone()[0]
            result["owners"] = [row[0] for row in connection.execute(
                "SELECT DISTINCT json_extract(payload,'$.strategy_owner') FROM entry_evidence ORDER BY 1")]
        print(json.dumps(result))
        return 0 if result["status"] == "ok" else 1
    if args.backup:
        if not store.path.is_file():
            print(json.dumps({"status":"absent","database":str(store.path),"existing_data_modified":False}))
            return 0
        store.backup(args.backup)
        print(json.dumps({"status":"backed_up","backup":str(args.backup),"source_preserved":True}))
        return 0
    if not args.as_of or not args.output:
        parser.error("--as-of and --output are required for a private report")
    from domains.execution.entry_performance import update_entry_outcomes
    orders = rows(args.orders or args.project_root/"cache/orders.json","orders")
    positions = rows(args.positions or args.project_root/"cache/positions.json","positions")
    if args.restore_order_facts:
        orders = restore_order_facts(store, orders)
    report = update_entry_outcomes(project_root=args.project_root, as_of=args.as_of,
                                  orders=orders, positions=positions, store=store)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    # Canonical content is rerunnable; no generated wall clock is part of result.
    args.output.write_text(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)+"\n",encoding="utf-8")
    print(json.dumps({"output":str(args.output),"candidate_samples":report["candidate_sample_count"],
        "fill_count":report["fill_count"], "groups":report["groups"],
        "reconciliation":{k:v for k,v in report["reconciliation"].items() if k!="per_sell"},
        "missing_buy_sells":len(report["missing_buy_sells"]),"excluded_fill_rows":len(report["excluded_fill_rows"])},ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
