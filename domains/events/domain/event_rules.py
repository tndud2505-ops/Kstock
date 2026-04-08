from __future__ import annotations

from typing import Any

EVENT_RULES: list[dict[str, Any]] = [
    {"pattern": r"유상증자|제3자배정", "event_type": "dilution", "direction": "negative", "severity": 90, "tag": "희석우려"},
    {"pattern": r"전환사채|CB|신주인수권부사채|BW", "event_type": "convertible", "direction": "negative", "severity": 80, "tag": "잠재희석"},
    {"pattern": r"자기주식\s*취득|자사주\s*매입|자사주\s*소각", "event_type": "buyback", "direction": "positive", "severity": 45, "tag": "자사주"},
    {"pattern": r"실적\s*하향|가이던스\s*하향|영업이익\s*하향|목표가\s*하향|적자", "event_type": "earnings_cut", "direction": "negative", "severity": 78, "tag": "실적우려"},
    {"pattern": r"리콜|화재|생산중단|영업정지|사고", "event_type": "operations_issue", "direction": "negative", "severity": 88, "tag": "생산차질"},
    {"pattern": r"소송|피소|가처분|조사|제재|검찰", "event_type": "legal_issue", "direction": "negative", "severity": 76, "tag": "법적리스크"},
    {"pattern": r"단일판매|공급계약|수주|계약체결|승인|허가|파트너십", "event_type": "contract_or_approval", "direction": "positive", "severity": 58, "tag": "수주/승인"},
    {"pattern": r"증설|신공장|양산|출시", "event_type": "capacity_or_launch", "direction": "positive", "severity": 50, "tag": "증설/출시"},
]

MACRO_KEYWORDS: tuple[str, ...] = ("금리", "환율", "관세", "정책", "지수", "물가", "고용", "연준")

DEFAULT_SECTOR_KEYWORDS: dict[str, tuple[str, ...]] = {
    "semiconductor": ("반도체", "메모리", "DRAM", "낸드", "HBM", "파운드리"),
    "battery": ("배터리", "양극재", "전해액", "리튬", "IRA"),
    "bio": ("바이오", "임상", "FDA", "허가", "신약"),
    "auto": ("자동차", "완성차", "EV", "전기차", "차량용"),
}

EVENT_TEMPLATES: dict[str, str] = {
    "dilution": "희석 가능성 이벤트 확인. 단기 수급 부담 가능성.",
    "convertible": "잠재 희석 이벤트 확인. 오버행 가능성 점검 필요.",
    "buyback": "자사주 관련 이벤트 확인. 주주환원 측면은 긍정적.",
    "earnings_cut": "실적/가이던스 약화 이슈 확인. 단기 센티먼트 악화 가능성.",
    "operations_issue": "생산·영업 차질 이슈 확인. 변동성 확대 주의.",
    "legal_issue": "법적/규제 리스크 이슈 확인. 불확실성 확대 가능성.",
    "contract_or_approval": "수주·승인 성격 이벤트 확인. 단기 모멘텀에는 우호적일 수 있음.",
    "capacity_or_launch": "증설·출시 성격 이벤트 확인. 중기 기대감은 긍정적일 수 있음.",
    "other": "관련 이벤트 확인. 추가 확인 필요.",
}
