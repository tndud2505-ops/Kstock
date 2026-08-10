from __future__ import annotations

import json
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_WEB = ROOT / "public-web"


def _membership_fingerprint(codes: list[str]) -> str:
    import hashlib

    return hashlib.sha256("\n".join(sorted(codes)).encode("ascii")).hexdigest()


def _sessions(count: int) -> list[str]:
    current = date(2025, 1, 2)
    result: list[str] = []
    while len(result) < count:
        if current.weekday() < 5:
            result.append(current.strftime("%Y%m%d"))
        current += timedelta(days=1)
    return result


def _row(*, session: str, code_index: int, session_index: int) -> dict[str, object]:
    base_price = 90.0 + code_index * 20.0 + session_index * (0.13 + code_index * 0.01)
    active = (
        session_index % (11 + code_index) in {4, 5, 6, 7}
        or session_index in {6, 7, 12, 13, 20, 21, 62, 63, 125, 126, 230, 231}
    )
    return {
        "date": session,
        "open": round(base_price, 4),
        "high": round(base_price + 2.5, 4),
        "low": round(base_price - 1.5, 4),
        "close": round(base_price + (0.8 if code_index != 1 else -0.25), 4),
        "trade_setup": "breakout" if active else "none",
        "trade_side": "long" if active else "",
        "total_score": 0.0,
        "pattern_score": 82.0 - code_index * 12.0,
        "rs_score": 76.0 - code_index * 8.0,
        "rs_gap": 84.0 - code_index * 28.0,
        "similarity": 0.18 + code_index * 0.31,
        "quality_score": 64.0 + code_index * 4.0,
        "gap20": 1.5 + code_index * 0.4,
        "gap60": 2.0 + code_index * 0.5,
        "atr": 0.9 + code_index * 0.35,
        "vol_ratio": 1.15 + code_index * 0.2,
        "stop_loss": round(base_price - 7.0, 4),
        "target_1": round(base_price + 9.0, 4),
    }


def _anomaly(*, session: str, code_index: int) -> dict[str, object]:
    return {
        "date": session,
        "short_trade_ratio": 7.0 + code_index * 11.0,
        "short_trade_ratio_5d": 6.0 + code_index * 9.0,
        "short_trade_ratio_20d": 5.0 + code_index * 7.0,
        "net_short_balance_ratio": None,
        "net_short_balance_change_5d_pct": None,
        "net_short_as_of_date": None,
        "loan_change_5d_pct": 4.0 + code_index * 13.0,
        "availability_status": "derived_unverified",
    }


def _base_fixture(session_count: int = 252) -> dict[str, object]:
    sessions = _sessions(session_count)
    codes = ["000001", "000002", "000003"]
    symbol_meta = [
        {
            "code": code,
            "name": f"symbol-{code}",
            "group_key": "group-a" if index < 2 else "group-b",
            "rs_score": 70.0 - index * 5.0,
        }
        for index, code in enumerate(codes)
    ]
    replays = [
        {
            "code": code,
            "name": f"symbol-{code}",
            "rows": [
                _row(session=session, code_index=code_index, session_index=session_index)
                for session_index, session in enumerate(sessions)
            ],
        }
        for code_index, code in enumerate(codes)
    ]
    anomaly_history = [
        {
            "code": code,
            "rows": [
                _anomaly(session=session, code_index=code_index)
                for session in sessions
            ],
        }
        for code_index, code in enumerate(codes)
    ]
    membership = _membership_fingerprint(codes)
    return {
        "schema_version": 5,
        "max_window": "1y",
        "base_id": "a" * 64,
        "symbol_meta": symbol_meta,
        "replays": replays,
        "anomaly_history": anomaly_history,
        "meta": {
            "base_id": "a" * 64,
            "simulation_logic_version": "shortterm-pit-next-open-v1",
            "rs_scoring_version": "group-laggard-follow-pit-v1",
            "universe_id": "public_scan_common_equity_v1",
            "universe_count": len(codes),
            "membership_fingerprint": membership,
            "membership_mode": "current_core_replayed",
            "selection_mode": "date_local_full_universe",
            "signal_price_cutoff": "close",
            "execution_price_basis": "next_session_open",
            "anomaly_history_mode": "derived_unverified_scored",
            "anomaly_scoring_version": "short-loan-composite-risk-v2",
            "anomaly_history_row_count": len(codes) * len(sessions),
            "replay_row_count": len(codes) * len(sessions),
            "rs_component_row_count": len(codes) * len(sessions),
            "rs_component_coverage_ratio": 1.0,
            "snapshot_scanned_at": "2026-08-07T15:30:00+09:00",
            "simulation_filter_version": 1,
        },
    }


def _stream_fixture(base: dict[str, object], partition_size: int) -> dict[str, object]:
    replay_by_code = {
        str(replay["code"]): {str(row["date"]): row for row in replay["rows"]}
        for replay in base["replays"]
    }
    anomaly_by_code = {
        str(history["code"]): {str(row["date"]): row for row in history["rows"]}
        for history in base["anomaly_history"]
    }
    sessions = sorted(
        {
            str(row["date"])
            for replay in base["replays"]
            for row in replay["rows"]
        }
    )
    blocks: list[dict[str, object]] = []
    descriptors: list[dict[str, object]] = []
    for index, offset in enumerate(range(0, len(sessions), partition_size)):
        block_sessions = sessions[offset : offset + partition_size]
        rows: list[dict[str, object]] = []
        for session in block_sessions:
            for meta in base["symbol_meta"]:
                code = str(meta["code"])
                replay = replay_by_code.get(code, {}).get(session)
                if replay is None:
                    continue
                rows.append(
                    {
                        "code": code,
                        "row": replay,
                        "anomaly": anomaly_by_code.get(code, {}).get(session),
                    }
                )
        descriptors.append({"index": index, "sessions": block_sessions})
        blocks.append({"index": index, "sessions": block_sessions, "rows": rows})
    return {
        "metadata": {
            "schema_version": base["schema_version"],
            "max_window": base["max_window"],
            "base_id": base["base_id"],
            "symbol_meta": base["symbol_meta"],
            "sessions": sessions,
            "blocks": descriptors,
            "meta": base["meta"],
        },
        "blocks": blocks,
    }


@pytest.fixture(scope="module")
def compiled_engines(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    if not shutil.which("node"):
        pytest.skip("node is unavailable")
    output = tmp_path_factory.mktemp("streaming-engine-ts")
    subprocess.run(
        [
            "node",
            str(PUBLIC_WEB / "node_modules" / "typescript" / "bin" / "tsc"),
            "-p",
            str(PUBLIC_WEB / "tsconfig.json"),
            "--noEmit",
            "false",
            "--outDir",
            str(output),
        ],
        cwd=PUBLIC_WEB,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return (
        next(output.rglob("shorttermSimulationEngine.js")),
        next(output.rglob("shorttermSimulationStreamingEngine.js")),
    )


def _run_node(
    compiled_engines: tuple[Path, Path],
    *,
    base: dict[str, object],
    streams: list[dict[str, object]],
    queries: list[dict[str, object]],
    cancel_after: int | None = None,
) -> dict[str, object]:
    legacy_path, streaming_path = compiled_engines
    script = r"""
import fs from 'node:fs';
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const legacy = await import(process.argv[1]);
const streaming = await import(process.argv[2]);
const oracle = input.queries.map((query) => legacy.summarizeShorttermSimulationBase(input.base, query));
const observed = [];
const reads = [];
for (const stream of input.streams) {
  const byIndex = new Map(stream.blocks.map((block) => [block.index, block]));
  let readCount = 0;
  const provider = {
    metadata: stream.metadata,
    readBlock: async (index) => {
      readCount += 1;
      const block = byIndex.get(index);
      if (!block) throw new Error(`missing test block ${index}`);
      return structuredClone(block);
    },
  };
  const summaries = [];
  for (const query of input.queries) {
    summaries.push(await streaming.summarizeShorttermSimulationStream(provider, query));
  }
  observed.push(summaries);
  reads.push(readCount);
}
let cancellation = null;
if (input.cancelAfter !== null) {
  const stream = input.streams[0];
  const byIndex = new Map(stream.blocks.map((block) => [block.index, block]));
  let checkpoints = 0;
  const provider = {
    metadata: stream.metadata,
    readBlock: async (index) => structuredClone(byIndex.get(index)),
  };
  try {
    await streaming.summarizeShorttermSimulationStream(provider, input.queries[0], {
      yieldControl: async () => { checkpoints += 1; },
      isCancelled: () => checkpoints >= input.cancelAfter,
    });
    cancellation = { cancelled: false, checkpoints };
  } catch (error) {
    cancellation = {
      cancelled: error instanceof streaming.StreamingSimulationCancelledError,
      name: error?.name,
      checkpoints,
    };
  }
}
process.stdout.write(JSON.stringify({ oracle, observed, reads, cancellation }));
"""
    completed = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            script,
            legacy_path.as_uri(),
            streaming_path.as_uri(),
        ],
        input=json.dumps(
            {
                "base": base,
                "streams": streams,
                "queries": queries,
                "cancelAfter": cancel_after,
            },
            ensure_ascii=False,
        ),
        cwd=PUBLIC_WEB,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return json.loads(completed.stdout)


def _first_differences(left: object, right: object, path: str = "$") -> list[str]:
    if type(left) is not type(right):
        return [f"{path}: {type(left).__name__} != {type(right).__name__}"]
    if isinstance(left, dict):
        differences: list[str] = []
        for key in sorted(set(left) | set(right)):
            if key not in left or key not in right:
                differences.append(f"{path}.{key}: missing key")
            else:
                differences.extend(_first_differences(left[key], right[key], f"{path}.{key}"))
            if len(differences) >= 12:
                break
        return differences
    if isinstance(left, list):
        if len(left) != len(right):
            return [f"{path}: length {len(left)} != {len(right)}"]
        differences = []
        for index, (left_item, right_item) in enumerate(zip(left, right)):
            differences.extend(_first_differences(left_item, right_item, f"{path}[{index}]"))
            if len(differences) >= 12:
                break
        return differences
    return [] if left == right else [f"{path}: {left!r} != {right!r}"]


def test_streaming_summary_matches_oracle_for_every_window_and_partition(
    compiled_engines: tuple[Path, Path],
) -> None:
    base = _base_fixture()
    queries = [
        {
            "window": window,
            "top_n": 2,
            "min_total_score": 50,
            "score_preset": "custom",
            "score_weights": {"rs": 45, "chart": 35, "quality": 20},
            "quality_weights": {"atr": 20, "gap20": 30, "gap60": 30, "vol_ratio": 20},
            "rs_score_parameters": {"gap_weight": 65, "similarity_weight": 35, "score_max": 100},
            "anomaly_risk_weights": {"max_penalty": 8},
        }
        for window in ("1m", "3m", "6m", "1y")
    ]
    streams = [_stream_fixture(base, size) for size in (1, 7, 13, 21)]

    result = _run_node(compiled_engines, base=base, streams=streams, queries=queries)

    for partition_result in result["observed"]:
        assert partition_result == result["oracle"], "\n".join(
            _first_differences(partition_result, result["oracle"])
        )
    assert all(partition_result == result["observed"][0] for partition_result in result["observed"])
    assert all(read_count > 0 for read_count in result["reads"])


def test_streaming_preserves_block_boundary_trade_and_missing_final_row(
    compiled_engines: tuple[Path, Path],
) -> None:
    base = _base_fixture(30)
    sessions = [row["date"] for row in base["replays"][0]["rows"]]
    first_rows = base["replays"][0]["rows"]
    for index, row in enumerate(first_rows):
        active = index in {6, 7, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28}
        row["trade_setup"] = "breakout" if active else "none"
        row["trade_side"] = "long" if active else ""
    first_rows.pop()
    base["anomaly_history"][0]["rows"] = [
        row for row in base["anomaly_history"][0]["rows"] if row["date"] != sessions[-1]
    ]
    base["meta"]["replay_row_count"] -= 1
    base["meta"]["anomaly_history_row_count"] -= 1
    base["meta"]["rs_component_row_count"] -= 1
    queries = [{"window": "1y", "top_n": 1, "min_total_score": 50}]
    streams = [_stream_fixture(base, size) for size in (1, 7, 13, 21)]

    result = _run_node(compiled_engines, base=base, streams=streams, queries=queries)

    for partition_result in result["observed"]:
        assert partition_result == result["oracle"]
    trades = result["oracle"][0]["trade_rows"]
    assert any(row["signal_date"] == sessions[6] and row["entry_date"] == sessions[7] for row in trades)
    assert not any(row["signal_date"] == sessions[15] for row in trades)


def test_streaming_has_cooperative_cancellation_hook(
    compiled_engines: tuple[Path, Path],
) -> None:
    base = _base_fixture(63)
    result = _run_node(
        compiled_engines,
        base=base,
        streams=[_stream_fixture(base, 7)],
        queries=[{"window": "3m"}],
        cancel_after=3,
    )

    assert result["cancellation"] == {
        "cancelled": True,
        "name": "StreamingSimulationCancelledError",
        "checkpoints": 3,
    }


def test_streaming_engine_is_connected_only_to_the_preview_worker_surface() -> None:
    engine_path = PUBLIC_WEB / "src" / "simulation" / "shorttermSimulationStreamingEngine.ts"
    source = engine_path.read_text(encoding="utf-8")
    worker_source = (
        PUBLIC_WEB / "src" / "simulation" / "shorttermSimulation.worker.ts"
    ).read_text(encoding="utf-8")
    client_source = (
        PUBLIC_WEB / "src" / "simulation" / "shorttermSimulationWorkerClient.ts"
    ).read_text(encoding="utf-8")
    static_source = (
        PUBLIC_WEB / "src" / "api" / "staticSimulationBase.ts"
    ).read_text(encoding="utf-8")
    page_source = (
        PUBLIC_WEB / "src" / "pages" / "public" / "SimulationPage.tsx"
    ).read_text(encoding="utf-8")

    assert 'SHORTTERM_STREAMING_ENGINE_AUTHORITY = "runtime_disconnected"' in source
    assert "activeBase" not in source
    assert "rowsByCode" not in source
    assert "shorttermSimulationStreamingEngine" in worker_source
    assert 'type: "summarize-preview"' in worker_source
    assert "shorttermSimulationStreamingEngine" in client_source
    assert "summarizePreviewShorttermSimulation" in client_source
    assert "shorttermSimulationStreamingEngine" not in static_source
    assert "summarizePreviewShorttermSimulation" not in page_source
