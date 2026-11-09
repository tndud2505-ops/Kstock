from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CODE_RE = re.compile(r"\d{6}")


def _load_object(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"JSON object required: {path}")
    return payload


def quarantine_dist(dist_root: Path, report_path: Path) -> dict[str, Any]:
    dist_root = dist_root.resolve()
    report = _load_object(report_path.resolve())
    if report.get("ok") is not True:
        raise ValueError("quality report is not successful")
    partial = report.get("partial_release")
    if not isinstance(partial, dict) or int(partial.get("accepted_count") or 0) <= 0:
        raise ValueError("quality report has no publishable stocks")
    accepted_rows = partial.get("accepted_codes")
    if not isinstance(accepted_rows, list) or not accepted_rows:
        raise ValueError("quality report partial_release.accepted_codes is missing")
    accepted_codes = {
        str(code)
        for code in accepted_rows
        if CODE_RE.fullmatch(str(code))
    }
    if len(accepted_codes) != len(accepted_rows):
        raise ValueError("quality report contains invalid or duplicate accepted codes")

    data_root = dist_root / "data"
    manifest_path = data_root / "manifest.json"
    manifest = _load_object(manifest_path)
    exports = manifest.get("stock_exports")
    if not isinstance(exports, list):
        raise ValueError("dist manifest stock_exports must be a list")
    if not exports:
        raise ValueError("dist manifest has zero stock exports")
    export_codes = {
        str(item.get("code") or "")
        for item in exports
        if isinstance(item, dict) and CODE_RE.fullmatch(str(item.get("code") or ""))
    }
    if not accepted_codes.issubset(export_codes):
        raise ValueError("quality report accepted codes are missing from dist manifest")
    rejected_codes = export_codes - accepted_codes
    from scripts.export_public_stock_disclosures import DISCLOSURE_INDEX_PATH, inspect_disclosure_artifacts, write_disclosure_index
    disclosures = inspect_disclosure_artifacts(data_root, manifest, sorted(accepted_codes))
    if not rejected_codes and not disclosures["quarantined"]:
        return {
            "ok": True,
            "accepted_count": len(exports),
            "quarantined_count": 0,
            "quarantined_codes": [],
            "removed_files": [],
        }
    filtered_exports = [
        item
        for item in exports
        if isinstance(item, dict) and str(item.get("code") or "") in accepted_codes
    ]
    if not filtered_exports:
        raise ValueError("quarantine would leave zero stock exports")

    removed_files: list[str] = []
    for item in disclosures["quarantined"]:
        public_path = item["artifact"]
        # inspect_disclosure_artifacts verified the exact safe path and hashes.
        (dist_root / public_path).unlink(missing_ok=True)
        (manifest.get("artifact_hashes") or {}).pop(public_path, None)
        removed_files.append(public_path)
    if disclosures["quarantined"] and DISCLOSURE_INDEX_PATH in (manifest.get("artifact_hashes") or {}):
        index = _load_object(data_root / "disclosures/index.json")
        manifest["artifact_hashes"][DISCLOSURE_INDEX_PATH] = write_disclosure_index(
            data_root, disclosures["accepted"], generated_at=index["generated_at"],
        )
    company_descriptor = (manifest.get("artifact_hashes") or {}).get("data/company-fundamentals.json")
    if company_descriptor is not None:
        from scripts.verify_public_data_quality import _validate_artifact_descriptor
        _validate_artifact_descriptor(data_root, company_descriptor, expected_public_path="data/company-fundamentals.json")
        company_path = data_root / "company-fundamentals.json"
        company_payload = _load_object(company_path)
        from domains.market_data.public_company_fundamentals import validate_public_company_fundamentals
        validate_public_company_fundamentals(company_payload, export_codes)
        company_payload["stocks"] = {code: row for code, row in company_payload["stocks"].items() if code in accepted_codes}
        company_raw = (json.dumps(company_payload, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
        company_path.write_bytes(company_raw)
        manifest["artifact_hashes"]["data/company-fundamentals.json"] = {
            "path": "data/company-fundamentals.json", "bytes": len(company_raw),
            "sha256": hashlib.sha256(company_raw).hexdigest(),
        }
    company_descriptor = (manifest.get("artifact_hashes") or {}).get("data/company-financials.json")
    if company_descriptor is not None:
        from scripts.verify_public_data_quality import _validate_artifact_descriptor
        _validate_artifact_descriptor(data_root, company_descriptor, expected_public_path="data/company-financials.json")
        company_path = data_root / "company-financials.json"
        company_payload = _load_object(company_path)
        from domains.market_data.public_company_financials import validate_public_company_financials
        validate_public_company_financials(company_payload, export_codes)
        company_payload["stocks"] = {code: row for code, row in company_payload["stocks"].items() if code in accepted_codes}
        company_raw = (json.dumps(company_payload, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
        company_path.write_bytes(company_raw)
        manifest["artifact_hashes"]["data/company-financials.json"] = {
            "path": "data/company-financials.json", "bytes": len(company_raw),
            "sha256": hashlib.sha256(company_raw).hexdigest(),
        }
    history = manifest.get("chart_history")
    if history is not None:
        for code in sorted(rejected_codes):
            descriptor = history.get("stocks", {}).pop(code, None)
            if descriptor is None:
                continue
            digest = descriptor.get("sha256", "")
            expected = f"data/chart-history/{code}-{digest}.json"
            if not re.fullmatch(r"[a-f0-9]{64}", digest) or descriptor.get("path") != expected:
                raise ValueError("invalid quarantined history path")
            path = dist_root / expected
            if path.is_symlink():
                raise ValueError("quarantined history must not be a symlink")
            path.unlink(missing_ok=True)
            removed_files.append(expected)
            history.setdefault("warnings", []).append({"code": code, "reason": "recent_chart_quarantined"})
    for code in sorted(rejected_codes):
        for suffix in (".json", "-chart.json"):
            path = data_root / "stocks" / f"{code}{suffix}"
            if path.is_file():
                path.unlink()
                removed_files.append(path.relative_to(dist_root).as_posix())
        route_root = dist_root / "stocks" / code
        if route_root.is_dir():
            shutil.rmtree(route_root)
            removed_files.append(route_root.relative_to(dist_root).as_posix() + "/")

    accepted_count = len(filtered_exports)
    manifest["stock_exports"] = filtered_exports
    manifest["partial_release"] = partial
    manifest["total_stock_count"] = accepted_count
    manifest["successful_detail_count"] = accepted_count
    manifest["chart_count"] = accepted_count
    manifest["warning_count"] = int(manifest.get("warning_count") or 0) + len(rejected_codes) + len(disclosures["quarantined"])
    contract = manifest.get("deployment_contract")
    if isinstance(contract, dict):
        contract.update({
            "accepted_stock_count": accepted_count,
            "rejected_stock_count": len(rejected_codes),
            "total_stock_count": accepted_count,
            "successful_detail_count": accepted_count,
            "chart_count": accepted_count,
            "warning_count": manifest["warning_count"],
        })
    manifest_warnings = manifest.get("warnings")
    if not isinstance(manifest_warnings, list):
        manifest_warnings = []
    manifest_warnings.extend(
        {"code": code, "reason": "quarantined_before_dist_seal"}
        for code in sorted(rejected_codes)
    )
    manifest_warnings.extend(disclosures["quarantined"])
    manifest["warnings"] = manifest_warnings
    if rejected_codes and manifest.get("chart_analysis") is not None:
        # A detail rejected by the existing quality pass must not remain a
        # searchable saved observation whose input chart was just quarantined.
        # Re-project only its missing-input facts; never run geometry here.
        from scripts.precompute_public_chart_analysis import project_chart_facts
        index_path = data_root / "chart-analysis.json"
        index = _load_object(index_path)
        scan = _load_object(data_root / "scan-snapshot.json")
        scan_rows = {row["code"]: row for row in scan["rows"]}
        from scripts.public_search_artifact import read_search_histories, write_search_histories
        histories = read_search_histories(data_root, index)
        if histories is not None:
            for code in rejected_codes:
                histories.pop(code, None)
            previous_history = index.get("search_history_artifact")
            history_descriptor = write_search_histories(data_root, index, histories)
            manifest["chart_analysis"]["search_history"] = history_descriptor
            manifest["artifact_hashes"][history_descriptor["path"]] = history_descriptor
            if previous_history and previous_history["path"] != history_descriptor["path"]:
                # The reader already checked path, hash and containment above.
                (data_root / previous_history["path"].removeprefix("data/")).unlink()
                manifest["artifact_hashes"].pop(previous_history["path"], None)
                removed_files.append(previous_history["path"])
        for code in rejected_codes:
            detail = index["rows"].get(code, {}).get("detail")
            if detail is not None:
                public_path = detail.get("path", "")
                if not re.fullmatch(rf"data/chart-analysis/{code}-[a-f0-9]{{64}}\.json", public_path):
                    raise ValueError("invalid quarantined analysis path")
                path = dist_root / public_path
                if path.is_symlink() or not path.resolve().is_relative_to(data_root.resolve()):
                    raise ValueError("quarantined analysis must stay inside the data tree")
                # Removing the reference alone leaves an undeclared artifact
                # in the sealed tree that manifest-based downloads cannot copy.
                path.unlink(missing_ok=True)
                removed_files.append(public_path)
            index["rows"][code] = {
                "code": code, "facts": project_chart_facts(scan_rows[code]), "detail": None,
                "windows": {str(period): {
                    "status": "invalid", "reason": "공개 차트 격리 · 자료 갱신 필요",
                    "bars": 0, "asOf": None, "matches": [],
                } for period in (60, 120, 240)},
            }
        raw = json.dumps(index, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
        index_path.write_bytes(raw)
        descriptor = {"path": "data/chart-analysis.json", "bytes": len(raw),
                      "sha256": hashlib.sha256(raw).hexdigest()}
        manifest["artifact_hashes"][descriptor["path"]] = descriptor
        manifest["chart_analysis"]["descriptor"] = descriptor
        manifest["chart_analysis"]["details"] = [
            row["detail"] for row in index["rows"].values() if row.get("detail")
        ]
        manifest["chart_analysis"]["quarantined_after_quality"] = sorted(rejected_codes)
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return {
        "ok": True,
        "accepted_count": len(filtered_exports),
        "quarantined_count": len(rejected_codes),
        "quarantined_codes": sorted(rejected_codes),
        "removed_files": removed_files,
        "quarantined_disclosures": disclosures["quarantined"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Remove quarantined stocks from a built public dist.")
    parser.add_argument("--dist-root", type=Path, required=True)
    parser.add_argument("--quality-report", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = quarantine_dist(args.dist_root, args.quality_report)
    except Exception as exc:  # noqa: BLE001 - one release-gate error is intentional.
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
