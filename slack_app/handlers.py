"""
Slack 이벤트 / 액션 / 모달 핸들러.
뷰 빌더(views.py)와 데이터(mock_data.py)를 조합한다.
"""
from __future__ import annotations

import logging
import re
from typing import Any

from slack_bolt import Ack, App, Say

from slack_app import mock_data, views

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════
# 핸들러 등록 — app.py 에서 register_handlers(app) 호출
# ═══════════════════════════════════════════════════════════════

def register_handlers(app: App) -> None:
    """모든 이벤트/액션/뷰 핸들러를 app 에 등록한다."""

    # ── App Home ──────────────────────────────────────────────
    @app.event("app_home_opened")
    def handle_app_home_opened(event: dict, client: Any) -> None:
        user_id = event["user"]
        _publish_home(client, user_id)

    # ── 빠른 작업 버튼 ───────────────────────────────────────
    @app.action("open_search_modal")
    def handle_open_search(ack: Ack, body: dict, client: Any) -> None:
        ack()
        client.views_open(
            trigger_id=body["trigger_id"],
            view=views.build_search_modal(),
        )

    @app.action("open_recommend_modal")
    def handle_open_recommend(ack: Ack, body: dict, client: Any) -> None:
        ack()
        client.views_open(
            trigger_id=body["trigger_id"],
            view=views.build_recommend_modal(),
        )

    @app.action("open_filter_desc_modal")
    def handle_open_filter_desc(ack: Ack, body: dict, client: Any) -> None:
        ack()
        client.views_open(
            trigger_id=body["trigger_id"],
            view=views.build_filter_desc_modal(),
        )

    @app.action("open_my_alerts")
    def handle_my_alerts(ack: Ack, body: dict, client: Any) -> None:
        ack()
        # 1차: placeholder
        client.views_open(
            trigger_id=body["trigger_id"],
            view={
                "type": "modal",
                "title": views._plain("내 알림"),
                "close": views._plain("닫기"),
                "blocks": [
                    {
                        "type": "section",
                        "text": views._mrkdwn(
                            ":bell: 알림 기능은 다음 버전에서 제공됩니다."
                        ),
                    },
                ],
            },
        )

    # ── 빠른 프리셋 버튼 ─────────────────────────────────────
    @app.action(re.compile(r"^preset_"))
    def handle_preset(ack: Ack, body: dict, client: Any, say: Say) -> None:
        ack()
        action = body["actions"][0]
        preset_name = action["action_id"].replace("preset_", "")
        results = mock_data.search_recommendations()  # 전체
        blocks = views.build_recommendation_results(
            results[:10],
            title=f"프리셋: {preset_name}",
        )
        user_id = body["user"]["id"]
        client.chat_postMessage(channel=user_id, blocks=blocks, text=f"프리셋: {preset_name}")

    # ── 상세 보기 버튼 ───────────────────────────────────────
    @app.action(re.compile(r"^detail_"))
    def handle_detail(ack: Ack, body: dict, client: Any) -> None:
        ack()
        code = body["actions"][0].get("value", "")
        stock = mock_data.get_stock_detail(code)
        if stock is None:
            logger.warning("stock not found: %s", code)
            return
        client.views_open(
            trigger_id=body["trigger_id"],
            view=views.build_detail_modal(stock),
        )

    # ── 차트 보기 (placeholder) ──────────────────────────────
    @app.action(re.compile(r"^chart_"))
    def handle_chart(ack: Ack, body: dict, client: Any) -> None:
        ack()
        code = body["actions"][0]["action_id"].replace("chart_", "")
        user_id = body["user"]["id"]
        client.chat_postMessage(
            channel=user_id,
            text=f":chart_with_upwards_trend: `{code}` 차트 기능은 다음 버전에서 제공됩니다.",
        )

    # ── 알림 등록 (placeholder) ──────────────────────────────
    @app.action(re.compile(r"^alert_"))
    def handle_alert(ack: Ack, body: dict, client: Any) -> None:
        ack()
        code = body["actions"][0]["action_id"].replace("alert_", "")
        user_id = body["user"]["id"]
        client.chat_postMessage(
            channel=user_id,
            text=f":bell: `{code}` 알림 등록 기능은 다음 버전에서 제공됩니다.",
        )

    # ── 검색 모달 제출 ───────────────────────────────────────
    @app.view("search_submit")
    def handle_search_submit(ack: Ack, body: dict, client: Any) -> None:
        ack()
        vals = body["view"]["state"]["values"]
        params = _extract_search_params(vals)
        results = mock_data.search_recommendations(**params)
        blocks = views.build_recommendation_results(results, title="검색 결과")
        user_id = body["user"]["id"]
        client.chat_postMessage(channel=user_id, blocks=blocks, text="검색 결과")

    # ── 추천 보기 모달 제출 ──────────────────────────────────
    @app.view("recommend_submit")
    def handle_recommend_submit(ack: Ack, body: dict, client: Any) -> None:
        ack()
        vals = body["view"]["state"]["values"]
        grade = vals["blk_grade"]["sel_grade"]["selected_option"]["value"]
        results = mock_data.get_top_recommendations(n=10, grade_filter=grade)
        blocks = views.build_recommendation_results(results, title="추천 결과")
        user_id = body["user"]["id"]
        client.chat_postMessage(channel=user_id, blocks=blocks, text="추천 결과")


# ═══════════════════════════════════════════════════════════════
# 내부 헬퍼
# ═══════════════════════════════════════════════════════════════

def _publish_home(client: Any, user_id: str) -> None:
    """App Home 을 최신 데이터로 갱신."""
    top5 = mock_data.get_top_recommendations(n=5)
    meta = mock_data.get_snapshot_meta()
    home_view = views.build_app_home(top5, meta)
    client.views_publish(user_id=user_id, view=home_view)


def _safe_float(raw: str | None) -> float | None:
    if not raw:
        return None
    try:
        return float(raw.strip())
    except (ValueError, TypeError):
        return None


def _extract_search_params(vals: dict) -> dict[str, Any]:
    """모달 state values → search_recommendations kwargs."""
    pattern_sel = vals.get("blk_pattern", {}).get("sel_pattern", {})
    pattern = (pattern_sel.get("selected_option") or {}).get("value")

    group_sel = vals.get("blk_group", {}).get("sel_group", {})
    group = (group_sel.get("selected_option") or {}).get("value")

    def _val(block: str, action: str) -> str | None:
        return (vals.get(block, {}).get(action, {}).get("value") or "").strip() or None

    return {
        "pattern": pattern,
        "min_pattern_score": _safe_float(_val("blk_min_pattern_score", "inp_min_pattern_score")) or 0,
        "min_rs": _safe_float(_val("blk_min_rs", "inp_min_rs")) or 0,
        "min_similarity": _safe_float(_val("blk_min_sim", "inp_min_sim")) or 0,
        "group": group,
        "gap20_min": _safe_float(_val("blk_gap20_min", "inp_gap20_min")),
        "gap20_max": _safe_float(_val("blk_gap20_max", "inp_gap20_max")),
        "atr_max": _safe_float(_val("blk_atr_max", "inp_atr_max")),
    }
