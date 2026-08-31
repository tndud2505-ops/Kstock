from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path

import pytest

from scripts import public_r2_release


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _fixture(tmp_path: Path, schema_version: int = 5) -> tuple[Path, dict[str, object]]:
    codes = ["000001", "000002", "000003"]
    sessions = [f"2026{month:02d}{day:02d}" for month in (1, 2) for day in range(1, 26)]
    membership = _sha256("\n".join(codes).encode("ascii"))
    payload = {
        "schema_version": schema_version,
        "max_window": "1y",
        "base_id": "a" * 64,
        "symbol_meta": [
            {"code": code, "name": code, "group_key": "테스트"}
            for code in codes
        ],
        "replays": [
            {
                "code": code,
                "name": code,
                "rows": [
                    {
                        "date": session,
                        "open": 100 + index,
                        "high": 102 + index,
                        "low": 99 + index,
                        "close": 101 + index,
                        "trade_setup": "breakout",
                        "trade_side": "long",
                        "pattern_score": 50,
                        "rs_score": 50,
                        "rs_gap": 50,
                        "similarity": 0.5,
                        "quality_score": 50,
                        "atr": 1,
                        "gap20": 1.5,
                        "gap60": 2,
                        "vol_ratio": 1.2,
                        "stop_loss": 95,
                        "target_1": 110,
                    }
                    for index, session in enumerate(sessions)
                ],
            }
            for code in codes
        ],
        "anomaly_history": [
            {
                "code": code,
                "rows": [
                    {
                        "date": session,
                        "short_trade_ratio": 5,
                        "short_trade_ratio_5d": 5,
                        "short_trade_ratio_20d": 5,
                        "short_trade_value_ratio": 2,
                        "short_trade_value_40d_multiple": 1,
                        "loan_change_5d_pct": 0,
                    }
                    for session in sessions
                ],
            }
            for code in codes
        ],
        "meta": {
            "base_id": "a" * 64,
            "membership_fingerprint": membership,
            "universe_count": len(codes),
            "snapshot_scanned_at": "2026-02-25T15:30:00+09:00",
            "simulation_filter_version": 1,
        },
    }
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    stored = gzip.compress(raw, compresslevel=6, mtime=0)
    data_root = tmp_path / "data"
    source = data_root / "simulation" / "shortterm-replay-aaaaaaaaaaaaaaaa.json.gz"
    source.parent.mkdir(parents=True)
    source.write_bytes(stored)
    descriptor: dict[str, object] = {
        "path": "data/simulation/shortterm-replay-aaaaaaaaaaaaaaaa.json.gz",
        "bytes": len(stored),
        "sha256": _sha256(stored),
        "encoding": "gzip",
        "uncompressed_bytes": len(raw),
        "schema_version": schema_version,
        "base_id": "a" * 64,
        "membership_fingerprint": membership,
        "universe_count": len(codes),
        "replay_count": len(codes),
        "snapshot_scanned_at": "2026-02-25T15:30:00+09:00",
    }
    return data_root, descriptor


def _decode(content: bytes) -> dict:
    return json.loads(gzip.decompress(content).decode("utf-8"))


def _rewrite_source(
    data_root: Path,
    descriptor: dict[str, object],
    payload: dict,
) -> None:
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    stored = gzip.compress(raw, compresslevel=6, mtime=0)
    relative = str(descriptor["path"]).removeprefix("data/")
    data_root.joinpath(*relative.split("/")).write_bytes(stored)
    descriptor["bytes"] = len(stored)
    descriptor["sha256"] = _sha256(stored)
    descriptor["uncompressed_bytes"] = len(raw)


@pytest.mark.parametrize("schema_version", [5, 6])
def test_session_release_uses_all_symbols_in_21_session_blocks(
    tmp_path: Path,
    schema_version: int,
) -> None:
    data_root, descriptor = _fixture(tmp_path, schema_version)

    prepared = public_r2_release.prepare_session_block_release(
        data_root=data_root,
        descriptor=descriptor,
        session_block_size=21,
    )

    assert prepared.receipt["version"] == "public-r2-release-v2"
    assert prepared.receipt["delivery"] == "r2-session-blocks-v2"
    assert prepared.receipt["session_block_size"] == 21
    assert [row["session_count"] for row in prepared.receipt["blocks"]] == [8, 21, 21]
    assert len(prepared.objects) == 4
    metadata = _decode(prepared.objects[0].content)
    assert metadata["codes"] == ["000001", "000002", "000003"]
    assert len(metadata["available_sessions"]) == 50
    for item, descriptor_row in zip(prepared.objects[1:], prepared.receipt["blocks"]):
        block = _decode(item.content)
        assert block["sessions"][0] == descriptor_row["start_date"]
        assert block["sessions"][-1] == descriptor_row["end_date"]
        assert [row["code"] for row in block["replays"]] == metadata["codes"]
        assert all(
            row["date"] in block["sessions"]
            for replay in block["replays"]
            for row in replay["rows"]
        )


@pytest.mark.parametrize("schema_version", [5, 6])
def test_session_release_materializes_and_verifies_exact_contract(
    tmp_path: Path,
    schema_version: int,
) -> None:
    data_root, descriptor = _fixture(tmp_path, schema_version)
    prepared = public_r2_release.prepare_session_block_release(
        data_root=data_root,
        descriptor=descriptor,
    )
    release_root = tmp_path / "r2"

    receipt_path = public_r2_release.materialize_release(prepared, release_root)

    assert public_r2_release.verify_local_release(
        release_root=release_root,
        receipt_path=receipt_path,
    ) == prepared.receipt


def test_session_release_rejects_unknown_future_schema(tmp_path: Path) -> None:
    data_root, descriptor = _fixture(tmp_path, 7)

    with pytest.raises(RuntimeError, match="schema/window is unsupported"):
        public_r2_release.prepare_session_block_release(
            data_root=data_root,
            descriptor=descriptor,
        )


@pytest.mark.parametrize("mutation", ["duplicate", "out_of_order"])
def test_session_release_rejects_duplicate_or_unordered_source_dates(
    tmp_path: Path,
    mutation: str,
) -> None:
    data_root, descriptor = _fixture(tmp_path)
    source = data_root / "simulation" / "shortterm-replay-aaaaaaaaaaaaaaaa.json.gz"
    payload = _decode(source.read_bytes())
    rows = payload["replays"][0]["rows"]
    if mutation == "duplicate":
        rows.insert(1, dict(rows[0]))
    else:
        rows[0], rows[1] = rows[1], rows[0]
    _rewrite_source(data_root, descriptor, payload)

    with pytest.raises(RuntimeError, match="dates must be unique and ordered"):
        public_r2_release.prepare_session_block_release(
            data_root=data_root,
            descriptor=descriptor,
        )
