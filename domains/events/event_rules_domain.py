from __future__ import annotations

from typing import Any

EVENT_RULES: list[dict[str, Any]] = [
    {"pattern": r"주식선물ㆍ주식옵션\s*\d+단계 가격제한폭 확대요건 도달|가격제한폭 확대요건 도달", "event_type": "market_notice", "direction": "neutral", "severity": 5, "tag": "시장안내"},
    {"pattern": r"임원ㆍ주요주주특정증권등소유상황보고서", "event_type": "ownership_report", "direction": "neutral", "severity": 8, "tag": "지분공시"},
    {"pattern": r"지속가능경영보고서|ESG\s*공시", "event_type": "sustainability_report", "direction": "neutral", "severity": 6, "tag": "ESG공시"},
    {"pattern": r"유상증자|제3자배정", "event_type": "dilution", "direction": "negative", "severity": 90, "tag": "희석우려"},
    {"pattern": r"전환사채|\bCB\b|신주인수권부사채|\bBW\b", "event_type": "convertible", "direction": "negative", "severity": 80, "tag": "잠재희석"},
    {"pattern": r"자기주식\s*취득|자사주\s*매입|자사주\s*소각", "event_type": "buyback", "direction": "positive", "severity": 45, "tag": "자사주"},
    {"pattern": r"지분\s*매입|지분\s*확대|지분\s*취득", "event_type": "insider_buying", "direction": "positive", "severity": 34, "tag": "지분확대"},
    {"pattern": r"실적\s*하향|가이던스\s*하향|영업이익\s*하향|목표가\s*하향|적자", "event_type": "earnings_cut", "direction": "negative", "severity": 78, "tag": "실적우려"},
    {"pattern": r"실적에\s*쏠린\s*눈|실적\s*발표|실적\s*전망", "event_type": "earnings_watch", "direction": "neutral", "severity": 34, "tag": "실적대기"},
    {"pattern": r"(?:\[[^\]]+\].*(실적\s*반등|목표가|투자의견|판가\s*인상|본업\s*회복|턴어라운드|저평가|주주환원|Preview|마진)|투자분석\s*\d{4}\.\s*\d{2}\.\s*\d{2})", "event_type": "analyst_note", "direction": "neutral", "severity": 34, "tag": "리포트관심"},
    {"pattern": r"리콜|화재|생산중단|영업정지|사고", "event_type": "operations_issue", "direction": "negative", "severity": 88, "tag": "생산차질"},
    {"pattern": r"소송|피소|가처분|조사|제재|검찰|벌금등의부과|행정처분", "event_type": "legal_issue", "direction": "negative", "severity": 76, "tag": "법적리스크"},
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
    "market_notice": "시장 안내 성격 공시 확인. 직접 매매 판단 신호로는 약함.",
    "ownership_report": "정기 지분 공시 확인. 단독 신호로 해석하기는 약함.",
    "sustainability_report": "지속가능경영·ESG 성격 공시 확인. 직접 매매 판단 신호로는 약함.",
    "dilution": "희석 가능성 이벤트 확인. 단기 수급 부담 가능성.",
    "convertible": "잠재 희석 이벤트 확인. 오버행 가능성 점검 필요.",
    "buyback": "자사주 관련 이벤트 확인. 주주환원 측면은 긍정적.",
    "insider_buying": "지분 매입 성격 이벤트 확인. 이해관계자 자신감 신호로 볼 여지는 있음.",
    "earnings_cut": "실적/가이던스 약화 이슈 확인. 단기 센티먼트 악화 가능성.",
    "earnings_watch": "실적 발표 전후 관심 이벤트 확인. 단기 변동성 확대 가능성.",
    "analyst_note": "리포트·실적 해석 성격 이벤트 확인. 투자 판단 보조 문맥으로 참고할 만함.",
    "operations_issue": "생산·영업 차질 이슈 확인. 변동성 확대 주의.",
    "legal_issue": "법적/규제 리스크 이슈 확인. 불확실성 확대 가능성.",
    "contract_or_approval": "수주·승인 성격 이벤트 확인. 단기 모멘텀에는 우호적일 수 있음.",
    "capacity_or_launch": "증설·출시 성격 이벤트 확인. 중기 기대감은 긍정적일 수 있음.",
    "other": "관련 이벤트 확인. 추가 확인 필요.",
}
