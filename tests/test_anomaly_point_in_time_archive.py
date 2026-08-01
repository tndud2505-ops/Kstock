from __future__ import annotations

import hashlib
import json
import errno
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from domains.anomaly.point_in_time_archive import archive_anomaly_snapshot
from domains.anomaly.point_in_time_archive import _fsync_directory


KST = timezone(timedelta(hours=9))


def _pair() -> tuple[dict, dict]:
    codes = ["000001", "000002"]
    snapshot = {
        "as_of_date": "2026-08-03",
        "collected_at": "2026-08-03T06:40:00+09:00",
        "snapshot_id": "a" * 64,
        "universe_fingerprint": hashlib.sha256(
            "\n".join(codes).encode("ascii")
        ).hexdigest(),
        "universe_count": 2,
    }
    public = {
        "snapshot": deepcopy(snapshot),
        "loan_pressure": [],
        "short_pressure": [],
        "risk_pressure": [{"code": code} for code in codes],
    }
    scoring = {
        "snapshot": {**deepcopy(snapshot), "scoring_row_count": 2},
        "rows": [{"code": code, "history": []} for code in codes],
    }
    return public, scoring


def test_archive_writes_immutable_paired_snapshot(tmp_path) -> None:
    public, scoring = _pair()
    result = archive_anomaly_snapshot(
        public_payload=public,
        scoring_payload=scoring,
        archive_root=tmp_path,
        publication_available_at=datetime(2026, 8, 3, 6, 41, tzinfo=KST),
    )

    archive_dir = tmp_path / "2026-08-03" / ("a" * 64)
    manifest = json.loads((archive_dir / "manifest.json").read_text(encoding="utf-8"))
    assert result["archive_dir"] == str(archive_dir)
    assert manifest["point_in_time_observed"] is True
    assert manifest["provider_history_point_in_time_verified"] is False
    assert manifest["publication_available_at"] == "2026-08-03T06:41:00+09:00"
    assert len(manifest["public_sha256"]) == 64
    assert len(manifest["scoring_sha256"]) == 64
    assert json.loads(
        (archive_dir / "anomaly_scoring_snapshot.json").read_text(encoding="utf-8")
    ) == scoring


def test_archive_is_idempotent_for_the_same_pair(tmp_path) -> None:
    public, scoring = _pair()
    kwargs = {
        "public_payload": public,
        "scoring_payload": scoring,
        "archive_root": tmp_path,
        "publication_available_at": "2026-08-03T06:41:00+09:00",
    }
    first = archive_anomaly_snapshot(**kwargs)
    second = archive_anomaly_snapshot(**kwargs)
    assert second == first


def test_archive_rejects_same_identity_with_different_content(tmp_path) -> None:
    public, scoring = _pair()
    archive_anomaly_snapshot(
        public_payload=public,
        scoring_payload=scoring,
        archive_root=tmp_path,
        publication_available_at="2026-08-03T06:41:00+09:00",
    )
    changed = deepcopy(scoring)
    changed["rows"][0]["anomaly_risk_score"] = 55.0
    with pytest.raises(RuntimeError, match="immutable"):
        archive_anomaly_snapshot(
            public_payload=public,
            scoring_payload=changed,
            archive_root=tmp_path,
            publication_available_at="2026-08-03T06:41:00+09:00",
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("snapshot_id", "c" * 64),
        ("universe_fingerprint", "d" * 64),
        ("universe_count", 3),
        ("as_of_date", "2026-08-04"),
    ],
)
def test_archive_rejects_mismatched_pair(tmp_path, field, value) -> None:
    public, scoring = _pair()
    scoring["snapshot"][field] = value
    with pytest.raises(ValueError, match=f"differs on {field}"):
        archive_anomaly_snapshot(
            public_payload=public,
            scoring_payload=scoring,
            archive_root=tmp_path,
        )


def test_archive_requires_full_dynamic_row_coverage(tmp_path) -> None:
    public, scoring = _pair()
    scoring["rows"].pop()
    with pytest.raises(ValueError, match="full universe"):
        archive_anomaly_snapshot(
            public_payload=public,
            scoring_payload=scoring,
            archive_root=tmp_path,
        )


@pytest.mark.parametrize("payload_name", ["public", "scoring"])
def test_archive_rejects_duplicate_codes_before_creating_archive(
    tmp_path,
    payload_name,
) -> None:
    public, scoring = _pair()
    rows = public["risk_pressure"] if payload_name == "public" else scoring["rows"]
    rows[1]["code"] = rows[0]["code"]

    with pytest.raises(ValueError, match="duplicate stock codes"):
        archive_anomaly_snapshot(
            public_payload=public,
            scoring_payload=scoring,
            archive_root=tmp_path,
        )

    assert not (tmp_path / "2026-08-03" / ("a" * 64)).exists()


def test_archive_rejects_same_count_different_membership_before_write(tmp_path) -> None:
    public, scoring = _pair()
    scoring["rows"][1]["code"] = "000003"

    with pytest.raises(ValueError, match="different universe membership"):
        archive_anomaly_snapshot(
            public_payload=public,
            scoring_payload=scoring,
            archive_root=tmp_path,
        )

    assert not (tmp_path / "2026-08-03" / ("a" * 64)).exists()


def test_archive_rejects_recomputed_fingerprint_mismatch_before_write(tmp_path) -> None:
    public, scoring = _pair()
    public["snapshot"]["universe_fingerprint"] = "b" * 64
    scoring["snapshot"]["universe_fingerprint"] = "b" * 64

    with pytest.raises(ValueError, match="universe fingerprint is invalid"):
        archive_anomaly_snapshot(
            public_payload=public,
            scoring_payload=scoring,
            archive_root=tmp_path,
        )

    assert not (tmp_path / "2026-08-03" / ("a" * 64)).exists()


def test_archive_interruption_leaves_no_partial_final_or_owned_temp(
    tmp_path,
    monkeypatch,
) -> None:
    public, scoring = _pair()

    def interrupted_rename(_source, _destination):
        raise OSError("simulated interruption")

    monkeypatch.setattr(
        "domains.anomaly.point_in_time_archive.os.rename",
        interrupted_rename,
    )
    with pytest.raises(OSError, match="simulated interruption"):
        archive_anomaly_snapshot(
            public_payload=public,
            scoring_payload=scoring,
            archive_root=tmp_path,
        )

    parent = tmp_path / "2026-08-03"
    assert not (parent / ("a" * 64)).exists()
    assert list(parent.glob(f".{('a' * 64)}.archive-tmp-*")) == []


def test_archive_ignores_preexisting_orphan_and_publishes_complete_directory(
    tmp_path,
) -> None:
    public, scoring = _pair()
    parent = tmp_path / "2026-08-03"
    parent.mkdir(parents=True)
    orphan = parent / f".{('a' * 64)}.archive-tmp-{('c' * 32)}"
    orphan.mkdir()
    (orphan / "partial.json").write_text("{}", encoding="utf-8")

    archive_anomaly_snapshot(
        public_payload=public,
        scoring_payload=scoring,
        archive_root=tmp_path,
        publication_available_at="2026-08-03T06:41:00+09:00",
    )

    archive_dir = parent / ("a" * 64)
    assert {item.name for item in archive_dir.iterdir()} == {
        "public_anomaly_summary.json",
        "anomaly_scoring_snapshot.json",
        "manifest.json",
    }
    assert orphan.exists()


def test_archive_requires_timezone_aware_publication_time(tmp_path) -> None:
    public, scoring = _pair()
    with pytest.raises(ValueError, match="timezone"):
        archive_anomaly_snapshot(
            public_payload=public,
            scoring_payload=scoring,
            archive_root=tmp_path,
            publication_available_at="2026-08-03T06:41:00",
        )


@pytest.mark.parametrize(
    "invalid_date",
    [
        "../2026-08-03",
        "2026-08-03/..",
        "2026-08-03\\child",
        "20260803",
        "2026-8-3",
        "2026-02-30",
    ],
)
def test_archive_rejects_traversal_and_noncanonical_dates_before_write(
    tmp_path,
    invalid_date,
) -> None:
    public, scoring = _pair()
    public["snapshot"]["as_of_date"] = invalid_date
    scoring["snapshot"]["as_of_date"] = invalid_date
    archive_root = tmp_path / "archive"

    with pytest.raises(ValueError, match="as_of_date must be YYYY-MM-DD"):
        archive_anomaly_snapshot(
            public_payload=public,
            scoring_payload=scoring,
            archive_root=archive_root,
        )

    assert not archive_root.exists()
    assert list(tmp_path.iterdir()) == []


def test_atomic_publish_fsyncs_parent_directory_after_rename(
    tmp_path,
    monkeypatch,
) -> None:
    public, scoring = _pair()
    fsynced: list[Path] = []
    monkeypatch.setattr(
        "domains.anomaly.point_in_time_archive._fsync_directory",
        lambda path: fsynced.append(Path(path)) or True,
    )

    archive_anomaly_snapshot(
        public_payload=public,
        scoring_payload=scoring,
        archive_root=tmp_path,
        publication_available_at="2026-08-03T06:41:00+09:00",
    )

    assert fsynced == [tmp_path / "2026-08-03"]
    assert (tmp_path / "2026-08-03" / ("a" * 64) / "manifest.json").is_file()


def test_directory_fsync_treats_explicitly_unsupported_host_as_safe(
    tmp_path,
    monkeypatch,
) -> None:
    def unsupported_open(_path, _flags):
        raise OSError(errno.EACCES, "directory open unsupported")

    monkeypatch.setattr(
        "domains.anomaly.point_in_time_archive.os.open",
        unsupported_open,
    )

    assert _fsync_directory(tmp_path) is False


def test_production_refresh_archives_pair_before_latest_publish() -> None:
    source = (
        Path(__file__).resolve().parents[1]
        / "scripts"
        / "refresh_public_anomaly_via_rest.py"
    ).read_text(encoding="utf-8")
    archive_index = source.index("archive_result = archive_anomaly_snapshot(")
    public_publish_index = source.index(
        "output_path = write_anomaly_summary_atomic(output_path, summary)"
    )
    scoring_publish_index = source.index(
        "scoring_output_path = write_anomaly_scoring_snapshot_atomic("
    )
    assert archive_index < public_publish_index < scoring_publish_index
    assert "--point-in-time-archive-dir" in source
