from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from urllib.parse import urlencode
from urllib.request import urlopen


KST = timezone(timedelta(hours=9))
OPENDART_LIST_ENDPOINT = "https://opendart.fss.or.kr/api/list.json"
OPENDART_VIEWER_PREFIX = "https://dart.fss.or.kr/dsaf001/main.do"


@dataclass(frozen=True)
class LongTermCollectorRun:
    collector_id: str
    source_name: str
    status: str
    message: str = ""
    item_count: int = 0
    raw_item_count: int = 0
    evidence_items: list[dict[str, Any]] = field(default_factory=list)


def _safe_string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        text = value.strip()
        return [text] if text else []
    if isinstance(value, (list, tuple, set)):
        return [str(item).strip() for item in value if str(item).strip()]
    return []


def _coerce_iso_date(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    if len(text) == 8 and text.isdigit():
        try:
            parsed = datetime.strptime(text, "%Y%m%d").replace(tzinfo=KST)
        except ValueError:
            return None
        return parsed.isoformat(timespec="seconds")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=KST)
    return parsed.astimezone(KST).isoformat(timespec="seconds")


def _scoreable_theme_type(report_name: str) -> str:
    name = str(report_name or "").strip()
    if any(keyword in name for keyword in ("공급계약", "단일판매", "계약체결", "수주")):
        return "contract_order_theme"
    if any(keyword in name for keyword in ("잠정실적", "실적", "매출액", "영업이익")):
        return "earnings_revision_theme"
    if any(keyword in name for keyword in ("증설", "생산", "양산", "공장")):
        return "supply_chain_theme"
    return "data_insufficient"


def build_candidate_context_map(board: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    results: dict[str, dict[str, Any]] = {}
    candidates = board.get("candidates") if isinstance(board, dict) else []
    for candidate in candidates or []:
        if not isinstance(candidate, dict):
            continue
        code = str(candidate.get("code") or "").strip()
        if not code:
            continue
        theme_name_by_id: dict[str, str] = {}
        for item in candidate.get("theme_score_context") or []:
            if not isinstance(item, dict):
                continue
            theme_id = str(item.get("theme_id") or "").strip()
            theme_name = str(item.get("theme_name") or "").strip()
            if theme_id and theme_name:
                theme_name_by_id[theme_id] = theme_name
        results[code] = {
            "code": code,
            "name": str(candidate.get("name") or "").strip(),
            "industry": str(candidate.get("industry") or "").strip(),
            "sub_industry": str(candidate.get("sub_industry") or "").strip(),
            "value_chain": _safe_string_list(candidate.get("value_chain")),
            "linked_themes": _safe_string_list(candidate.get("linked_themes")),
            "theme_types": _safe_string_list(candidate.get("theme_types")),
            "theme_name_by_id": theme_name_by_id,
        }
    return results


def _default_open_dart_fetcher(
    *,
    api_key: str,
    bgn_de: str,
    end_de: str,
    page_count: int,
) -> list[dict[str, Any]]:
    query = urlencode(
        {
            "crtfc_key": api_key,
            "bgn_de": bgn_de,
            "end_de": end_de,
            "corp_cls": "Y",
            "page_count": page_count,
        }
    )
    with urlopen(f"{OPENDART_LIST_ENDPOINT}?{query}", timeout=20) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict):
        return []
    status = str(payload.get("status") or "")
    if status not in {"000", "013"}:
        message = str(payload.get("message") or "OpenDART list request failed.")
        raise RuntimeError(f"OpenDART list request failed: {status} {message}".strip())
    rows = payload.get("list")
    return [item for item in rows if isinstance(item, dict)] if isinstance(rows, list) else []


def _build_dart_evidence_item(raw: dict[str, Any], context: dict[str, Any]) -> dict[str, Any] | None:
    receipt_no = str(raw.get("rcept_no") or "").strip()
    stock_code = str(raw.get("stock_code") or "").strip()
    report_name = str(raw.get("report_nm") or "").strip()
    corp_name = str(raw.get("corp_name") or context.get("name") or "").strip()
    published_at = _coerce_iso_date(raw.get("rcept_dt"))
    if not receipt_no or not stock_code or not report_name or not published_at:
        return None
    linked_themes = list(context.get("linked_themes") or [])
    theme_id = linked_themes[0] if linked_themes else ""
    theme_name_by_id = context.get("theme_name_by_id") if isinstance(context.get("theme_name_by_id"), dict) else {}
    theme_name = str(theme_name_by_id.get(theme_id) or "").strip()
    theme_type = _scoreable_theme_type(report_name)
    score_eligible = theme_type != "data_insufficient"
    affected_industries = [context["industry"]] if str(context.get("industry") or "").strip() else []
    affected_sub_industries = [context["sub_industry"]] if str(context.get("sub_industry") or "").strip() else []
    return {
        "evidence_id": f"opendart:{receipt_no}",
        "claim": " ".join(part for part in [corp_name, report_name] if part).strip(),
        "source_name": "OpenDART",
        "source_url": f"{OPENDART_VIEWER_PREFIX}?rcpNo={receipt_no}",
        "source_domain": "dart.fss.or.kr",
        "source_tier": "disclosure",
        "published_at": published_at,
        "title": report_name,
        "summary": report_name,
        "affected_sector": context.get("industry") or None,
        "affected_industries": affected_industries,
        "affected_sub_industries": affected_sub_industries,
        "affected_themes": linked_themes,
        "affected_codes": [stock_code],
        "confidence": 0.78 if score_eligible else 0.55,
        "score_eligible": score_eligible,
        "source_eligible": True,
        "theme_id": theme_id,
        "theme_name": theme_name,
        "theme_type": theme_type,
        "watch_reason": "manual_review_required" if not score_eligible else "",
        "research_note": "phase1_open_dart_collector",
        "collector_id": "opendart_official_disclosures",
        "collector_source": "official_disclosure",
        "manual_review_required": not score_eligible,
    }


def collect_open_dart_official_evidence(
    *,
    candidate_context_by_code: dict[str, dict[str, Any]],
    api_key: str,
    fetcher: Callable[..., list[dict[str, Any]]] | None = None,
    now_provider: Callable[[], datetime] | None = None,
    days_back: int = 14,
    page_count: int = 100,
) -> LongTermCollectorRun:
    if not str(api_key or "").strip():
        return LongTermCollectorRun(
            collector_id="opendart_official_disclosures",
            source_name="OpenDART",
            status="skipped_missing_api_key",
            message="OPENDART_API_KEY is not configured.",
        )
    if not candidate_context_by_code:
        return LongTermCollectorRun(
            collector_id="opendart_official_disclosures",
            source_name="OpenDART",
            status="skipped_no_candidate_context",
            message="No candidate context is available for disclosure mapping.",
        )

    fetch = fetcher or _default_open_dart_fetcher
    now = (now_provider or (lambda: datetime.now(KST)))().astimezone(KST)
    start = (now - timedelta(days=max(1, int(days_back)))).strftime("%Y%m%d")
    end = now.strftime("%Y%m%d")
    try:
        rows = fetch(api_key=api_key, bgn_de=start, end_de=end, page_count=max(1, int(page_count)))
    except Exception as exc:  # pragma: no cover - defensive error surface
        return LongTermCollectorRun(
            collector_id="opendart_official_disclosures",
            source_name="OpenDART",
            status="error",
            message=str(exc),
        )

    evidence_items: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for raw in rows:
        if not isinstance(raw, dict):
            continue
        code = str(raw.get("stock_code") or "").strip()
        context = candidate_context_by_code.get(code)
        if context is None:
            continue
        item = _build_dart_evidence_item(raw, context)
        if item is None:
            continue
        evidence_id = str(item.get("evidence_id") or "").strip()
        if evidence_id in seen_ids:
            continue
        seen_ids.add(evidence_id)
        evidence_items.append(item)

    return LongTermCollectorRun(
        collector_id="opendart_official_disclosures",
        source_name="OpenDART",
        status="ok",
        item_count=len(evidence_items),
        raw_item_count=len([item for item in rows if isinstance(item, dict)]),
        evidence_items=evidence_items,
    )


def build_official_evidence_collection_payload(
    runs: list[LongTermCollectorRun],
    *,
    generated_at: str,
) -> dict[str, Any]:
    evidence_items: list[dict[str, Any]] = []
    collectors: list[dict[str, Any]] = []
    for run in runs:
        evidence_items.extend([item for item in run.evidence_items if isinstance(item, dict)])
        collectors.append(
            {
                "collector_id": run.collector_id,
                "source_name": run.source_name,
                "status": run.status,
                "message": run.message,
                "item_count": run.item_count,
                "raw_item_count": run.raw_item_count,
            }
        )
    return {
        "schema_version": 1,
        "generated_at": generated_at,
        "purpose": "read_only_official_evidence_collection",
        "research_only": True,
        "paper_only": True,
        "order_enabled": False,
        "autotrade_eligible": False,
        "live_trading_approved": False,
        "collectors": collectors,
        "evidence_items": evidence_items,
    }
