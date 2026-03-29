"""
Block Kit 뷰 빌더.
모든 Slack UI 블록을 여기서 조립한다.
app.py / handlers.py 는 이 함수를 호출만 한다.
"""
from __future__ import annotations
from typing import Any

from slack_app.mock_data import (
    FILTER_DESCRIPTIONS,
    FILTER_PRESETS,
    GROUPS,
    PATTERNS,
    WEIGHT_PRESETS,
)


# ═══════════════════════════════════════════════════════════════
# 1) App Home
# ═══════════════════════════════════════════════════════════════

def build_app_home(top5: list[dict[str, Any]], meta: dict[str, Any]) -> dict:
    """App Home 탭 전체 블록."""
    blocks: list[dict] = []

    # ── 헤더 ──
    blocks.append({
        "type": "header",
        "text": {"type": "plain_text", "text": ":chart_with_upwards_trend: Kiwoom Screener"},
    })
    blocks.append({
        "type": "section",
        "text": {
            "type": "mrkdwn",
            "text": (
                "스캔 결과를 검색하고 추천 종목을 확인하세요.\n"
                f"_마지막 스캔: {meta.get('scanned_at', '-')}"
                f" · 총 {meta.get('total_items', 0)}종목_"
            ),
        },
    })
    blocks.append({"type": "divider"})

    # ── 빠른 작업 버튼 ──
    blocks.append({
        "type": "actions",
        "block_id": "home_quick_actions",
        "elements": [
            _button("검색", "open_search_modal", style="primary"),
            _button("추천 보기", "open_recommend_modal"),
            _button("필터 설명", "open_filter_desc_modal"),
            _button("내 알림", "open_my_alerts"),
        ],
    })
    blocks.append({"type": "divider"})

    # ── 오늘의 추천 Top 5 ──
    blocks.append({
        "type": "header",
        "text": {"type": "plain_text", "text": ":trophy: 오늘의 추천 Top 5"},
    })
    for item in top5:
        blocks.append(_recommendation_card_block(item))
        blocks.append({"type": "divider"})

    # ── 빠른 프리셋 ──
    blocks.append({
        "type": "header",
        "text": {"type": "plain_text", "text": ":zap: 빠른 프리셋"},
    })
    preset_buttons = [
        _button(name, f"preset_{name}", style=None)
        for name in FILTER_PRESETS
    ]
    blocks.append({
        "type": "actions",
        "block_id": "home_presets",
        "elements": preset_buttons,
    })

    return {
        "type": "home",
        "blocks": blocks,
    }


# ═══════════════════════════════════════════════════════════════
# 2) 검색 모달
# ═══════════════════════════════════════════════════════════════

def build_search_modal() -> dict:
    """검색 조건 입력 모달."""
    return {
        "type": "modal",
        "callback_id": "search_submit",
        "title": _plain("종목 검색"),
        "submit": _plain("검색"),
        "close": _plain("취소"),
        "blocks": [
            # Pattern 선택
            {
                "type": "input",
                "block_id": "blk_pattern",
                "optional": True,
                "element": {
                    "type": "static_select",
                    "action_id": "sel_pattern",
                    "placeholder": _plain("패턴 선택"),
                    "options": [_option(p, p) for p in PATTERNS],
                },
                "label": _plain("Pattern"),
            },
            # 최소 PatternScore
            {
                "type": "input",
                "block_id": "blk_min_pattern_score",
                "optional": True,
                "element": {
                    "type": "plain_text_input",
                    "action_id": "inp_min_pattern_score",
                    "placeholder": _plain("예: 55"),
                },
                "label": _plain("최소 PatternScore"),
            },
            # 최소 RS
            {
                "type": "input",
                "block_id": "blk_min_rs",
                "optional": True,
                "element": {
                    "type": "plain_text_input",
                    "action_id": "inp_min_rs",
                    "placeholder": _plain("예: 40"),
                },
                "label": _plain("최소 RS"),
            },
            # 최소 Similarity
            {
                "type": "input",
                "block_id": "blk_min_sim",
                "optional": True,
                "element": {
                    "type": "plain_text_input",
                    "action_id": "inp_min_sim",
                    "placeholder": _plain("예: 0.5"),
                },
                "label": _plain("최소 Similarity"),
            },
            # Group 선택
            {
                "type": "input",
                "block_id": "blk_group",
                "optional": True,
                "element": {
                    "type": "static_select",
                    "action_id": "sel_group",
                    "placeholder": _plain("그룹 선택"),
                    "options": [_option(g, g) for g in GROUPS],
                },
                "label": _plain("Group"),
            },
            # gap20 최소
            {
                "type": "input",
                "block_id": "blk_gap20_min",
                "optional": True,
                "element": {
                    "type": "plain_text_input",
                    "action_id": "inp_gap20_min",
                    "placeholder": _plain("예: -2"),
                },
                "label": _plain("gap20 최소 (%)"),
            },
            # gap20 최대
            {
                "type": "input",
                "block_id": "blk_gap20_max",
                "optional": True,
                "element": {
                    "type": "plain_text_input",
                    "action_id": "inp_gap20_max",
                    "placeholder": _plain("예: 6"),
                },
                "label": _plain("gap20 최대 (%)"),
            },
            # ATR 최대
            {
                "type": "input",
                "block_id": "blk_atr_max",
                "optional": True,
                "element": {
                    "type": "plain_text_input",
                    "action_id": "inp_atr_max",
                    "placeholder": _plain("예: 3"),
                },
                "label": _plain("ATR 최대 (%)"),
            },
        ],
    }


# ═══════════════════════════════════════════════════════════════
# 3) 추천 보기 모달
# ═══════════════════════════════════════════════════════════════

def build_recommend_modal() -> dict:
    """추천 조건 설정 모달."""
    preset_options = [_option(k, k) for k in WEIGHT_PRESETS]
    grade_options = [
        _option("전체", "all"),
        _option("1등급만", "1"),
        _option("1등급 + 2등급", "1+2"),
    ]
    return {
        "type": "modal",
        "callback_id": "recommend_submit",
        "title": _plain("추천 보기"),
        "submit": _plain("추천 실행"),
        "close": _plain("취소"),
        "blocks": [
            # 프리셋
            {
                "type": "input",
                "block_id": "blk_preset",
                "element": {
                    "type": "static_select",
                    "action_id": "sel_preset",
                    "placeholder": _plain("프리셋 선택"),
                    "options": preset_options,
                    "initial_option": preset_options[0],
                },
                "label": _plain("추천 프리셋"),
            },
            # RS 가중치
            {
                "type": "input",
                "block_id": "blk_w_rs",
                "element": {
                    "type": "plain_text_input",
                    "action_id": "inp_w_rs",
                    "initial_value": "50",
                },
                "label": _plain("RS 가중치"),
            },
            # Pattern 가중치
            {
                "type": "input",
                "block_id": "blk_w_pattern",
                "element": {
                    "type": "plain_text_input",
                    "action_id": "inp_w_pattern",
                    "initial_value": "35",
                },
                "label": _plain("Pattern 가중치"),
            },
            # Quality 가중치
            {
                "type": "input",
                "block_id": "blk_w_quality",
                "element": {
                    "type": "plain_text_input",
                    "action_id": "inp_w_quality",
                    "initial_value": "15",
                },
                "label": _plain("Quality 가중치"),
            },
            # 등급 필터
            {
                "type": "input",
                "block_id": "blk_grade",
                "element": {
                    "type": "static_select",
                    "action_id": "sel_grade",
                    "options": grade_options,
                    "initial_option": grade_options[0],
                },
                "label": _plain("등급 필터"),
            },
        ],
    }


# ═══════════════════════════════════════════════════════════════
# 4) 필터 설명 모달
# ═══════════════════════════════════════════════════════════════

def build_filter_desc_modal() -> dict:
    """필터 항목 설명 모달."""
    blocks: list[dict] = [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": ":books: 필터 항목 설명"},
        },
    ]
    for item in FILTER_DESCRIPTIONS:
        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*{item['title']}*\n{item['text']}",
            },
        })
        blocks.append({"type": "divider"})

    return {
        "type": "modal",
        "title": _plain("필터 설명"),
        "close": _plain("닫기"),
        "blocks": blocks,
    }


# ═══════════════════════════════════════════════════════════════
# 5) 추천 결과 카드 (메시지 블록)
# ═══════════════════════════════════════════════════════════════

def build_recommendation_results(
    items: list[dict[str, Any]],
    title: str = "추천 결과",
) -> list[dict]:
    """추천 결과 리스트를 메시지 블록 배열로 변환."""
    blocks: list[dict] = [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": f":bar_chart: {title}"},
        },
        {
            "type": "context",
            "elements": [
                {"type": "mrkdwn", "text": f"총 {len(items)}개 종목"},
            ],
        },
        {"type": "divider"},
    ]
    for item in items:
        blocks.append(_recommendation_card_block(item))
        blocks.append({"type": "divider"})

    if not items:
        blocks.append({
            "type": "section",
            "text": {"type": "mrkdwn", "text": "_조건에 맞는 종목이 없습니다._"},
        })
    return blocks


# ═══════════════════════════════════════════════════════════════
# 6) 상세 보기
# ═══════════════════════════════════════════════════════════════

def build_detail_blocks(stock: dict[str, Any]) -> list[dict]:
    """단일 종목 상세 블록 배열."""
    s = stock
    return [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": f":mag: {s['name']} ({s['code']})",
            },
        },
        {"type": "divider"},
        {
            "type": "section",
            "fields": [
                _mrkdwn(f"*Group*\n{s['group']}"),
                _mrkdwn(f"*Grade*\n{s['grade']}"),
                _mrkdwn(f"*Pattern*\n{s['pattern']}"),
                _mrkdwn(f"*PatternScore*\n{s['pattern_score']}"),
                _mrkdwn(f"*RS*\n{s['rs_score']}"),
                _mrkdwn(f"*QualityScore*\n{s['quality_score']}"),
                _mrkdwn(f"*TotalScore*\n{s['total_score']}"),
                _mrkdwn(f"*Similarity*\n{s['similarity']}"),
            ],
        },
        {"type": "divider"},
        {
            "type": "section",
            "fields": [
                _mrkdwn(f"*gap20*\n{s['gap20']}%"),
                _mrkdwn(f"*gap60*\n{s['gap60']}%"),
                _mrkdwn(f"*pullback20*\n{s['pullback20']}%"),
                _mrkdwn(f"*rebound20*\n{s['rebound20']}%"),
                _mrkdwn(f"*vol_ratio*\n{s['vol_ratio']}"),
                _mrkdwn(f"*ATR*\n{s['atr']}%"),
            ],
        },
        {"type": "divider"},
        {
            "type": "section",
            "text": _mrkdwn(f"*Reason*\n{s['reason']}"),
        },
        {
            "type": "actions",
            "block_id": f"detail_actions_{s['code']}",
            "elements": [
                _button("차트 보기", f"chart_{s['code']}"),
                _button("알림 등록", f"alert_{s['code']}"),
            ],
        },
    ]


def build_detail_modal(stock: dict[str, Any]) -> dict:
    """상세 보기를 모달로 표시."""
    return {
        "type": "modal",
        "title": _plain(f"{stock['name']} 상세"),
        "close": _plain("닫기"),
        "blocks": build_detail_blocks(stock),
    }


# ═══════════════════════════════════════════════════════════════
# 내부 헬퍼
# ═══════════════════════════════════════════════════════════════

def _plain(text: str) -> dict:
    return {"type": "plain_text", "text": text, "emoji": True}


def _mrkdwn(text: str) -> dict:
    return {"type": "mrkdwn", "text": text}


def _option(text: str, value: str) -> dict:
    return {"text": _plain(text), "value": value}


def _button(
    text: str,
    action_id: str,
    *,
    value: str | None = None,
    style: str | None = None,
) -> dict:
    btn: dict[str, Any] = {
        "type": "button",
        "text": _plain(text),
        "action_id": action_id,
    }
    if value is not None:
        btn["value"] = value
    if style in ("primary", "danger"):
        btn["style"] = style
    return btn


def _grade_emoji(grade: str) -> str:
    if grade == "1등급":
        return ":first_place_medal:"
    if grade == "2등급":
        return ":second_place_medal:"
    return ":white_circle:"


def _recommendation_card_block(item: dict[str, Any]) -> dict:
    """추천 카드 한 장 (section + actions)."""
    code = item["code"]
    return {
        "type": "section",
        "block_id": f"card_{code}",
        "text": _mrkdwn(
            f"{_grade_emoji(item['grade'])} *#{item['rank']} {item['name']}* (`{code}`)\n"
            f"Group: `{item['group']}` · Pattern: `{item['pattern']}`\n"
            f"TotalScore *{item['total_score']}* · RS {item['rs_score']}\n"
            f"_{item['reason']}_"
        ),
        "accessory": {
            "type": "button",
            "text": _plain("상세 보기"),
            "action_id": f"detail_{code}",
            "value": code,
        },
    }
