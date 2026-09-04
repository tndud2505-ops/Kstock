from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any

from domains.strategy_parameters.promotion_policy import canonical_fingerprint
from domains.risk.premarket_parameter_policy import (
    load_premarket_parameter_config,
)
from domains.strategy_parameters.runtime_profile import (
    RECENT_WINDOW_SELECTION_MODE,
    recent_window_report_evidence_valid,
    recent_window_selection_contract_valid,
)


def read_json_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON object required: {path}")
    return value


def file_fingerprint(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    try:
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        return f"unreadable:{type(exc).__name__}"
    return digest.hexdigest()


def harness_input_semantic_fingerprint(payload: Any) -> str | None:
    if not isinstance(payload, dict):
        return None
    stable = deepcopy(payload)
    stable.pop("generated_at", None)
    return canonical_fingerprint(stable)


def current_scheduler_inputs(
    *,
    harness_input_path: Path,
    shortterm_base_path: Path,
) -> dict[str, Any]:
    harness_file_fingerprint = file_fingerprint(harness_input_path)
    try:
        harness_payload = read_json_object(harness_input_path)
    except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError):
        harness_payload = None
    harness_fingerprint = harness_input_semantic_fingerprint(harness_payload)
    shortterm_fingerprint = file_fingerprint(shortterm_base_path)
    return {
        "harness_input_used": harness_fingerprint is not None,
        "shortterm_base_used": shortterm_fingerprint is not None,
        "harness_input_fingerprint": harness_fingerprint,
        "harness_input_file_fingerprint": harness_file_fingerprint,
        "shortterm_base_fingerprint": shortterm_fingerprint,
        "evidence_fingerprint": canonical_fingerprint(
            {
                "harness_input": harness_fingerprint,
                "shortterm_base": shortterm_fingerprint,
            }
        ),
    }


def weekly_report_is_fresh(
    report: Any,
    *,
    now: datetime,
    max_age_days: int = 7,
) -> bool:
    """Return whether weekly evidence is dated within the bounded reuse window."""
    if max_age_days <= 0:
        raise ValueError("max_age_days must be positive")
    if not isinstance(report, dict):
        return False
    try:
        weekly_search_date = datetime.fromisoformat(
            str(
                report.get("scheduler_weekly_search_date")
                or report.get("scheduler_session_date")
                or ""
            )
        ).date()
    except (TypeError, ValueError):
        return False
    age_days = (now.date() - weekly_search_date).days
    return 0 <= age_days < max_age_days


def load_reusable_weekly_report(
    *,
    now: datetime,
    harness_report_path: Path,
    promotion_artifact_path: Path,
    harness_input_path: Path,
    shortterm_base_path: Path,
    max_age_days: int = 7,
) -> dict[str, Any] | None:
    if max_age_days <= 0:
        raise ValueError("max_age_days must be positive")
    if not harness_report_path.is_file() or not promotion_artifact_path.is_file():
        return None
    try:
        report = read_json_object(harness_report_path)
        promotion = read_json_object(promotion_artifact_path)
        if report.get("promotion_artifact") != promotion:
            return None
        scheduler_inputs = current_scheduler_inputs(
            harness_input_path=harness_input_path,
            shortterm_base_path=shortterm_base_path,
        )
        prior_inputs = report.get("scheduler_inputs")
        same_evidence = bool(
            isinstance(prior_inputs, dict)
            and str(prior_inputs.get("evidence_fingerprint") or "")
            == str(scheduler_inputs.get("evidence_fingerprint") or "")
        )
        automatic = report.get("automatic_promotion")
        contract = report.get("selection_contract")
        recent_live_contract_valid = True
        if (
            isinstance(automatic, dict)
            and isinstance(contract, dict)
            and contract.get("mode") == RECENT_WINDOW_SELECTION_MODE
        ):
            config = load_premarket_parameter_config()
            expected_config_fingerprint = canonical_fingerprint(config)
            shortterm = report.get("shortterm")
            window = (
                shortterm.get("window")
                if isinstance(shortterm, dict)
                and isinstance(shortterm.get("window"), dict)
                else {}
            )
            recent_live_contract_valid = bool(
                report.get("config_fingerprint")
                == expected_config_fingerprint
                and automatic.get("config_fingerprint")
                == expected_config_fingerprint
                and promotion.get("config_fingerprint")
                == expected_config_fingerprint
                and automatic.get("selection_contract") == contract
                and promotion.get("selection_contract") == contract
                and recent_window_selection_contract_valid(
                    contract,
                    config=config,
                )
                and recent_window_report_evidence_valid(
                    report,
                    automatic,
                    config=config,
                )
                and isinstance(report.get("profile_counts"), dict)
                and int(report["profile_counts"].get("shortterm") or 0)
                == int(contract.get("expected_profile_count") or 0)
                and isinstance(shortterm, dict)
                and int(shortterm.get("evaluated_candidate_count") or 0)
                == int(contract.get("evaluated_profile_count") or 0)
                and int(window.get("required_session_count") or 0) == 63
                and len(list(window.get("sessions") or [])) == 63
            )
        if (
            not weekly_report_is_fresh(
                report,
                now=now,
                max_age_days=max_age_days,
            )
            or not same_evidence
            or not isinstance(report.get("promotion_artifact"), dict)
            or not recent_live_contract_valid
        ):
            return None
    except (
        OSError,
        UnicodeError,
        json.JSONDecodeError,
        TypeError,
        ValueError,
    ):
        return None
    return report
