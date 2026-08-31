from __future__ import annotations

import hashlib
import gzip
import json
from pathlib import Path

import pytest

from domains.recommendation.shortterm_feature_tape import iter_feature_tape_rows
from domains.recommendation.simulation_service import (
    validate_shortterm_simulation_base_identity,
)
from scripts.build_shortterm_feature_tape import (
    _read_json,
    build_shortterm_feature_tape,
    main,
    reconstruct_shortterm_public_base,
    verify_shortterm_feature_tape_build,
)


def _base() -> dict:
    codes = ["000001", "000002"]
    sessions = ["20260102", "20260105", "20260106", "20260107"]
    symbols = [
        {
            "code": code,
            "name": f"stock-{code}",
            "group_key": "semiconductor",
            "rs_score": 61.234567890123 + index,
        }
        for index, code in enumerate(codes)
    ]
    replays = []
    for code_index, code in enumerate(codes):
        rows = []
        for session_index, session in enumerate(sessions):
            open_price = 100.0 + code_index * 3 + session_index
            close = open_price + (1.25 if session_index % 2 == 0 else -0.5)
            rows.append(
                {
                    "date": session,
                    "close": close,
                    "open": open_price,
                    "high": max(open_price, close) + 1.0,
                    "low": min(open_price, close) - 1.0,
                    "trade_setup": "pullback" if session_index in {0, 2} else "none",
                    "trade_side": "long" if session_index in {0, 2} else "",
                    "total_score": 67.125,
                    "pattern_score": 63.25 - code_index,
                    "rs_score": 70.512345678901 - code_index,
                    "rs_gap": (
                        None
                        if code_index == 0 and session_index == 2
                        else 4.123456789012 + code_index
                    ),
                    "similarity": (
                        None
                        if code_index == 0 and session_index == 2
                        else 81.234567890123 - session_index
                    ),
                    "quality_score": 58.75123456789,
                    "gap20": None if code_index == 1 else 3.125678901234,
                    "gap60": 7.512345678901,
                    "atr": 2.25123456789,
                    "vol_ratio": None if session_index == 2 else 1.75123456789,
                    "stop_loss": open_price * 0.95,
                    "target_1": open_price * 1.08,
                }
            )
        replays.append({"code": code, "name": f"stock-{code}", "rows": rows})
    anomaly = [
        {
            "code": "000001",
            "rows": [
                {
                    "date": "20260102",
                    "short_trade_ratio": 28.512345678901,
                    "short_trade_ratio_5d": None,
                    "short_trade_ratio_20d": None,
                    "short_trade_value_ratio": 4.512345678901,
                    "short_trade_value_40d_multiple": 1.25123456789,
                    "loan_change_5d_pct": None,
                    "availability_status": "derived_unverified",
                }
            ],
        },
        {
            "code": "000002",
            "rows": [
                {
                    "date": "20260106",
                    "short_trade_ratio": 11.123456789,
                    "short_trade_ratio_5d": 12.123456789,
                    "short_trade_ratio_20d": 13.123456789,
                    "short_trade_value_ratio": None,
                    "short_trade_value_40d_multiple": None,
                    "loan_change_5d_pct": 14.123456789,
                    "availability_status": "point_in_time_verified",
                }
            ],
        },
    ]
    base_id = "a" * 64
    row_count = len(codes) * len(sessions)
    return {
        "schema_version": 5,
        "base_id": base_id,
        "max_window": "1y",
        "symbol_meta": symbols,
        "replays": replays,
        "anomaly_history": anomaly,
        "meta": {
            "base_id": base_id,
            "simulation_logic_version": "shortterm-pit-next-open-v2",
            "rs_scoring_version": "official-industry-laggard-follow-pit-v2",
            "universe_id": "public_scan_common_equity_v1",
            "universe_count": len(codes),
            "membership_fingerprint": hashlib.sha256(
                "\n".join(codes).encode("ascii")
            ).hexdigest(),
            "membership_mode": "current_core_replayed",
            "selection_mode": "date_local_full_universe",
            "signal_price_cutoff": "close",
            "execution_price_basis": "next_session_open",
            "anomaly_history_mode": "derived_unverified_scored",
            "simulation_filter_version": 5,
            "raw_row_count": len(codes),
            "raw_bullish_count": len(codes),
            "included_row_count": len(codes),
            "included_bullish_count": len(codes),
            "excluded_row_count": 0,
            "excluded_bullish_count": 0,
            "anomaly_history_row_count": 2,
            "replay_row_count": row_count,
            "rs_component_row_count": row_count - 1,
            "rs_component_coverage_ratio": round((row_count - 1) / row_count, 6),
            "snapshot_scanned_at": "2026-01-07T16:00:00+09:00",
        },
    }


def test_simulation_base_identity_dual_reads_legacy_and_current_schema() -> None:
    legacy = _base()
    assert validate_shortterm_simulation_base_identity(legacy)["schema_version"] == 5

    current = _base()
    current["schema_version"] = 6
    assert validate_shortterm_simulation_base_identity(current)["schema_version"] == 6

    missing_value_evidence = _base()
    missing_value_evidence["schema_version"] = 6
    del missing_value_evidence["anomaly_history"][0]["rows"][0]["short_trade_value_ratio"]
    with pytest.raises(ValueError, match="schema 6 value evidence"):
        validate_shortterm_simulation_base_identity(missing_value_evidence)

    unsupported = _base()
    unsupported["schema_version"] = 7
    with pytest.raises(ValueError, match="schema/window"):
        validate_shortterm_simulation_base_identity(unsupported)


def _profile() -> dict:
    return {
        "profile_id": "selected-shadow-profile",
        "outer_weights": {"rs": 45.0, "pattern": 30.0, "quality": 25.0},
        "rs_parameters": {
            "gap_weight": 60.0,
            "similarity_weight": 40.0,
            "score_max": 100.0,
        },
        "quality_parameters": {
            "atr_weight": 20.0,
            "gap20_weight": 30.0,
            "gap60_weight": 30.0,
            "volume_weight": 20.0,
        },
        "anomaly_parameters": {
            "short_window_weights": {
                "short_today": 60.0,
                "short_5d": 25.0,
                "short_20d": 15.0,
            },
            "composite_weights": {"short_flow": 85.0, "loan_balance": 15.0},
            "short_ratio_risk_start_pct": 8.0,
            "short_ratio_risk_full_pct": 32.0,
            "loan_change_risk_start_pct": 8.0,
            "loan_change_risk_full_pct": 40.0,
            "loan_requires_short_confirmation": True,
            "net_short_balance_enabled": False,
        },
        "max_penalty": 10.0,
        "minimum_total_score": 50.0,
        "top_k": 2,
        "round_trip_cost_bps": 40.0,
        "maximum_drawdown_penalty": 1.0,
        "inactivity_penalty": 0.5,
    }


def test_pipeline_seals_rows_anomaly_and_profile_parity(tmp_path: Path) -> None:
    base = _base()
    identity = validate_shortterm_simulation_base_identity(base)
    destination = tmp_path / "tape"

    receipt = build_shortterm_feature_tape(
        base_payload=base,
        expected_base_identity=identity,
        selected_profile=_profile(),
        destination=destination,
        profile_window_sessions=21,
        block_session_count=2,
    )

    assert receipt["parity"]["row_projection_match"] is True
    assert receipt["parity"]["selected_profile_match"] is True
    assert receipt["parity"]["row_count"] == 8
    assert receipt["research_only"] is True
    assert receipt["runtime_connected"] is False
    assert verify_shortterm_feature_tape_build(
        destination,
        base_payload=base,
        expected_base_identity=identity,
        expected_tape_id=receipt["tape_id"],
        selected_profile=_profile(),
        profile_window_sessions=21,
    ) == receipt
    reconstructed = reconstruct_shortterm_public_base(
        destination,
        expected_base_identity=identity,
        expected_simulation_meta=base["meta"],
        expected_tape_id=receipt["tape_id"],
    )
    assert reconstructed["replays"] == base["replays"]
    assert reconstructed["meta"] == base["meta"]
    assert [row["availability_status"] for group in reconstructed["anomaly_history"] for row in group["rows"]] == [
        "derived_unverified",
        "point_in_time_verified",
    ]
    anomaly_rows = [
        row
        for group in reconstructed["anomaly_history"]
        for row in group["rows"]
    ]
    assert anomaly_rows[0]["short_trade_value_ratio"] == 4.512345678901
    assert anomaly_rows[0]["short_trade_value_40d_multiple"] == 1.25123456789
    assert anomaly_rows[1]["short_trade_value_ratio"] is None
    assert anomaly_rows[1]["short_trade_value_40d_multiple"] is None


def test_pipeline_preserves_raw_float64_without_rounding(tmp_path: Path) -> None:
    base = _base()
    identity = validate_shortterm_simulation_base_identity(base)
    destination = tmp_path / "tape"
    receipt = build_shortterm_feature_tape(
        base_payload=base,
        expected_base_identity=identity,
        selected_profile=_profile(),
        destination=destination,
        profile_window_sessions=21,
    )

    rows = list(
        iter_feature_tape_rows(
            destination,
            expected_base_identity=identity,
            expected_tape_id=receipt["tape_id"],
        )
    )
    first = rows[0]
    assert first["rs_gap"] == 4.123456789012
    assert first["similarity"] == 81.234567890123
    assert first["quality_score"] == 58.75123456789
    assert first["short_trade_ratio"] == 28.512345678901
    assert first["short_trade_value_ratio"] == 4.512345678901
    assert first["short_trade_value_40d_multiple"] == 1.25123456789
    manifest = json.loads((destination / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["column_contract"]["float_rounding"] == "none_raw_float64"


def test_pipeline_requires_external_base_and_tape_identity(tmp_path: Path) -> None:
    base = _base()
    identity = validate_shortterm_simulation_base_identity(base)
    wrong = dict(identity)
    wrong["canonical_payload_sha256"] = "f" * 64
    with pytest.raises(ValueError, match="trusted base identity mismatch"):
        build_shortterm_feature_tape(
            base_payload=base,
            expected_base_identity=wrong,
            selected_profile=_profile(),
            destination=tmp_path / "wrong",
            profile_window_sessions=21,
        )

    receipt = build_shortterm_feature_tape(
        base_payload=base,
        expected_base_identity=identity,
        selected_profile=_profile(),
        destination=tmp_path / "valid",
        profile_window_sessions=21,
    )
    with pytest.raises(ValueError, match="expected tape identity mismatch"):
        verify_shortterm_feature_tape_build(
            tmp_path / "valid",
            base_payload=base,
            expected_base_identity=identity,
            expected_tape_id="e" * 64,
            selected_profile=_profile(),
            profile_window_sessions=21,
        )
    assert receipt["tape_id"] != "e" * 64


def test_pipeline_is_create_only_and_receipt_is_self_sealed(tmp_path: Path) -> None:
    base = _base()
    identity = validate_shortterm_simulation_base_identity(base)
    destination = tmp_path / "tape"
    receipt = build_shortterm_feature_tape(
        base_payload=base,
        expected_base_identity=identity,
        selected_profile=_profile(),
        destination=destination,
        profile_window_sessions=21,
    )
    original = (destination / "build-receipt.json").read_bytes()
    with pytest.raises(ValueError, match="must not already exist"):
        build_shortterm_feature_tape(
            base_payload=base,
            expected_base_identity=identity,
            selected_profile=_profile(),
            destination=destination,
            profile_window_sessions=21,
        )
    assert (destination / "build-receipt.json").read_bytes() == original

    tampered = json.loads(original)
    tampered["parity"]["row_count"] += 1
    (destination / "build-receipt.json").write_text(
        json.dumps(tampered, sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="receipt identity mismatch"):
        verify_shortterm_feature_tape_build(
            destination,
            base_payload=base,
            expected_base_identity=identity,
            expected_tape_id=receipt["tape_id"],
            selected_profile=_profile(),
            profile_window_sessions=21,
        )


def test_verifier_consumes_blocks_and_recomputes_external_parity(tmp_path: Path) -> None:
    base = _base()
    profile = _profile()
    identity = validate_shortterm_simulation_base_identity(base)
    destination = tmp_path / "tape"
    receipt = build_shortterm_feature_tape(
        base_payload=base,
        expected_base_identity=identity,
        selected_profile=profile,
        destination=destination,
        profile_window_sessions=21,
    )
    receipt_path = destination / "build-receipt.json"
    forged = json.loads(receipt_path.read_text(encoding="utf-8"))
    forged["parity"]["selected_profile_result_sha256"] = "f" * 64
    body = {key: value for key, value in forged.items() if key != "receipt_id"}
    forged["receipt_id"] = hashlib.sha256(
        json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
    ).hexdigest()
    receipt_path.write_text(
        json.dumps(forged, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        + "\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="parity evidence mismatch"):
        verify_shortterm_feature_tape_build(
            destination,
            base_payload=base,
            expected_base_identity=identity,
            expected_tape_id=receipt["tape_id"],
            selected_profile=profile,
            profile_window_sessions=21,
        )

    receipt_path.write_bytes(
        json.dumps(receipt, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
        + b"\n"
    )
    manifest = json.loads((destination / "manifest.json").read_text(encoding="utf-8"))
    block_path = destination / manifest["blocks"][0]["path"]
    block = bytearray(block_path.read_bytes())
    block[-1] ^= 1
    block_path.write_bytes(block)
    with pytest.raises(ValueError, match="compressed block mismatch"):
        verify_shortterm_feature_tape_build(
            destination,
            base_payload=base,
            expected_base_identity=identity,
            expected_tape_id=receipt["tape_id"],
            selected_profile=profile,
            profile_window_sessions=21,
        )


def test_pipeline_create_lock_is_fail_closed(tmp_path: Path) -> None:
    base = _base()
    identity = validate_shortterm_simulation_base_identity(base)
    destination = tmp_path / "tape"
    lock_path = tmp_path / ".tape.create.lock"
    lock_path.write_text("reserved", encoding="ascii")

    with pytest.raises(ValueError, match="build lock already exists"):
        build_shortterm_feature_tape(
            base_payload=base,
            expected_base_identity=identity,
            selected_profile=_profile(),
            destination=destination,
            profile_window_sessions=21,
        )
    assert not destination.exists()


def test_real_converter_rejects_more_than_one_thousand_symbols(
    tmp_path: Path,
) -> None:
    base = _base()
    codes = [f"{index:06d}" for index in range(1, 1_002)]
    base["symbol_meta"] = [
        {"code": code, "name": code, "group_key": "other", "rs_score": 60.0}
        for code in codes
    ]
    template = dict(base["replays"][0]["rows"][0])
    base["replays"] = [
        {"code": code, "name": code, "rows": [dict(template)]}
        for code in codes
    ]
    base["anomaly_history"] = []
    base["meta"].update(
        {
            "universe_count": len(codes),
            "membership_fingerprint": hashlib.sha256(
                "\n".join(codes).encode("ascii")
            ).hexdigest(),
            "anomaly_history_mode": "unavailable_not_scored",
            "anomaly_history_row_count": 0,
            "replay_row_count": len(codes),
            "rs_component_row_count": len(codes),
            "rs_component_coverage_ratio": 1.0,
        }
    )
    identity = validate_shortterm_simulation_base_identity(base)
    with pytest.raises(ValueError, match="at most 1000 symbols"):
        build_shortterm_feature_tape(
            base_payload=base,
            expected_base_identity=identity,
            selected_profile=_profile(),
            destination=tmp_path / "too-large",
            profile_window_sessions=21,
        )


def test_manifest_rejects_the_retired_rounding_contract(tmp_path: Path) -> None:
    base = _base()
    identity = validate_shortterm_simulation_base_identity(base)
    destination = tmp_path / "tape"
    receipt = build_shortterm_feature_tape(
        base_payload=base,
        expected_base_identity=identity,
        selected_profile=_profile(),
        destination=destination,
        profile_window_sessions=21,
    )
    manifest_path = destination / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["column_contract"]["float_rounding"] = (
        "four_decimal_places_before_binary_encoding"
    )
    body = {
        key: value
        for key, value in manifest.items()
        if key not in {"tape_id", "manifest_identity_payload"}
    }
    identity_payload = json.dumps(
        body,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    manifest["manifest_identity_payload"] = identity_payload
    manifest["tape_id"] = hashlib.sha256(identity_payload.encode("utf-8")).hexdigest()
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="column contract mismatch"):
        list(
            iter_feature_tape_rows(
                destination,
                expected_base_identity=identity,
                expected_tape_id=manifest["tape_id"],
            )
        )
    assert receipt["tape_id"] != manifest["tape_id"]


def test_gzip_source_reader_caps_decompressed_bytes(tmp_path: Path) -> None:
    source = tmp_path / "base.json.gz"
    with gzip.open(source, "wb") as target:
        target.write(json.dumps({"payload": "x" * 2_000}).encode("utf-8"))

    with pytest.raises(ValueError, match="decompressed byte contract"):
        _read_json(source, byte_cap=256)

    small = tmp_path / "identity.json.gz"
    expected = {"base_id": "a" * 64}
    with gzip.open(small, "wb") as target:
        target.write(json.dumps(expected).encode("utf-8"))
    assert _read_json(small, byte_cap=1_024) == expected


def test_cli_build_accepts_a_gzip_canonical_base(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    base = _base()
    identity = validate_shortterm_simulation_base_identity(base)
    base_path = tmp_path / "base.json.gz"
    identity_path = tmp_path / "identity.json"
    profile_path = tmp_path / "profile.json"
    destination = tmp_path / "tape"
    with gzip.open(base_path, "wb") as target:
        target.write(json.dumps(base, ensure_ascii=False).encode("utf-8"))
    identity_path.write_text(json.dumps(identity), encoding="utf-8")
    profile_path.write_text(json.dumps(_profile()), encoding="utf-8")

    assert main(
        [
            "build",
            "--base",
            str(base_path),
            "--expected-base-identity",
            str(identity_path),
            "--selected-profile",
            str(profile_path),
            "--destination",
            str(destination),
            "--profile-window-sessions",
            "21",
        ]
    ) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["ok"] is True
    assert output["receipt"]["parity"]["selected_profile_match"] is True
