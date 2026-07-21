from __future__ import annotations

import json
from collections import Counter
from dataclasses import asdict
from html.parser import HTMLParser
from pathlib import Path
import sys
from typing import Iterable
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import universe_kr_template as universe_template

MANUAL_UNIVERSE_PATH = ROOT / "data" / "manual_universe_kr.json"
DROPPED_UNIVERSE_PATH = ROOT / "data" / "manual_universe_kr_dropped_from_kind.json"
UNIVERSE_CACHE_PATH = ROOT / "cache" / "universe_today.json"
KIND_CORP_LIST_URL = (
    "https://kind.krx.co.kr/corpgeneral/corpList.do?method=download&searchType=13"
)

HEADER_INDEX = {
    "name": 0,
    "market": 1,
    "code": 2,
    "industry": 3,
    "products": 4,
}

GROUP_LABELS = universe_template.GROUP_LABELS
CURATED_GROUP_BY_CODE = {
    meta.code: meta.group_key for meta in universe_template.UNIVERSE_KR if meta.group_key
}
CURATED_INDUSTRY_BY_CODE = {
    meta.code: meta.industry for meta in universe_template.UNIVERSE_KR if meta.industry
}

INDUSTRY_GROUP_MAP = {
    "1차 비철금속 제조업": "steel",
    "1차 철강 제조업": "steel",
    "기타 금융업": "holding",
    "가구 제조업": "consumer",
    "가전제품 및 정보통신장비 소매업": "retail",
    "가정용 기기 제조업": "consumer",
    "가죽, 가방 및 유사제품 제조업": "consumer",
    "건물 건설업": "construction",
    "건물설비 설치 공사업": "construction",
    "건축기술, 엔지니어링 및 관련 기술 서비스업": "construction",
    "건축자재, 철물 및 난방장치 도매업": "construction",
    "경비, 경호 및 탐정업": "software",
    "고무제품 제조업": "chemical",
    "골판지, 종이 상자 및 종이용기 제조업": "consumer",
    "곡물가공품, 전분 및 전분제품 제조업": "food",
    "과실, 채소 가공 및 저장 처리업": "food",
    "광고업": "platform",
    "구조용 금속제품, 탱크 및 증기발생기 제조업": "machinery",
    "귀금속 및 장신용품 제조업": "consumer",
    "그외 기타 개인 서비스업": "consumer",
    "그외 기타 운송장비 제조업": "machinery",
    "그외 기타 제품 제조업": "consumer",
    "개인 및 가정용품 임대업": "consumer",
    "기계장비 및 관련 물품 도매업": "machinery",
    "기반조성 및 시설물 축조관련 전문공사업": "construction",
    "기초 의약물질 제조업": "pharma",
    "기초 화학물질 제조업": "chemical",
    "기타 금속 가공제품 제조업": "steel",
    "기타 비금속 광물제품 제조업": "chemical",
    "기타 사업지원 서비스업": "other",
    "기타 상품 전문 소매업": "retail",
    "기타 식품 제조업": "food",
    "기타 운송관련 서비스업": "logistics",
    "기타 정보 서비스업": "software",
    "기타 전기장비 제조업": "machinery",
    "기타 전문 도매업": "retail",
    "기타 종이 및 판지 제품 제조업": "consumer",
    "기타 화학제품 제조업": "chemical",
    "금속 주조업": "steel",
    "금융 지원 서비스업": "other",
    "나무제품 제조업": "consumer",
    "내화, 비내화 요업제품 제조업": "chemical",
    "담배 제조업": "consumer",
    "도로 화물 운송업": "logistics",
    "도축, 육류 가공 및 저장 처리업": "food",
    "동·식물성 유지 및 낙농제품 제조업": "food",
    "동물용 사료 및 조제식품 제조업": "food",
    "떡, 빵 및 과자류 제조업": "food",
    "무기 및 총포탄 제조업": "defense",
    "무점포 소매업": "retail",
    "방적 및 가공사 제조업": "consumer",
    "보험 및 연금관련 서비스업": "insurance",
    "보험업": "insurance",
    "봉제의복 제조업": "consumer",
    "부동산 임대 및 공급업": "construction",
    "비료, 농약 및 살균, 살충제 제조업": "chemical",
    "비알코올음료 및 얼음 제조업": "food",
    "상품 종합 도매업": "retail",
    "상품 중개업": "retail",
    "서적, 잡지 및 기타 인쇄물 출판업": "consumer",
    "석유 정제품 제조업": "energy",
    "섬유, 의복, 신발 및 가죽제품 소매업": "retail",
    "섬유제품 염색, 정리 및 마무리 가공업": "consumer",
    "선박 및 보트 건조업": "shipbuilding",
    "생활용품 도매업": "retail",
    "소프트웨어 개발 및 공급업": "software",
    "수산물 가공 및 저장 처리업": "food",
    "스포츠 서비스업": "entertainment",
    "시멘트, 석회, 플라스터 및 그 제품 제조업": "construction",
    "신발 및 신발 부분품 제조업": "consumer",
    "신탁업 및 집합투자업": "securities",
    "알코올음료 제조업": "food",
    "악기 제조업": "consumer",
    "어로 어업": "food",
    "연료 소매업": "energy",
    "연료용 가스 제조 및 배관공급업": "utility",
    "여행사 및 기타 여행보조 서비스업": "logistics",
    "영화, 비디오물, 방송프로그램 제작 및 배급업": "entertainment",
    "예술관련 서비스업": "entertainment",
    "오디오물 출판 및 원판 녹음업": "entertainment",
    " 음식점업": "consumer",
    "음·식료품 및 담배 도매업": "retail",
    "은행 및 저축기관": "bank",
    "육상 여객 운송업": "logistics",
    "유리 및 유리제품 제조업": "chemical",
    "유원지 및 기타 오락관련 서비스업": "entertainment",
    "의료용 기기 제조업": "medical_device",
    "의료용품 및 기타 의약 관련제품 제조업": "medical_device",
    "의약품 제조업": "pharma",
    "음식점업": "consumer",
    "일반 및 생활 숙박시설 운영업": "consumer",
    "일반 목적용 기계 제조업": "machinery",
    "일차전지 및 이차전지 제조업": "battery",
    "인쇄 및 인쇄관련 산업": "consumer",
    "자료처리, 호스팅, 포털 및 기타 인터넷 정보매개 서비스업": "internet",
    "자연과학 및 공학 연구개발업": "bio",
    "자동차 부품 및 내장품 판매업": "auto",
    "자동차 신품 부품 제조업": "auto",
    "자동차용 엔진 및 자동차 제조업": "auto",
    "자동차 판매업": "auto",
    "전구 및 조명장치 제조업": "machinery",
    "전기 및 통신 공사업": "construction",
    "전기 통신업": "telecom",
    "전기업": "utility",
    "전동기, 발전기 및 전기 변환 · 공급 · 제어 장치 제조업": "machinery",
    "전문디자인업": "consumer",
    "전자부품 제조업": "other",
    "절연선 및 케이블 제조업": "machinery",
    "제재 및 목재 가공업": "consumer",
    "종합 소매업": "retail",
    "증기, 냉·온수 및 공기조절 공급업": "utility",
    "직물직조 및 직물제품 제조업": "consumer",
    "창작 및 예술관련 서비스업": "entertainment",
    "철도장비 제조업": "machinery",
    "초등 교육기관": "consumer",
    "측정, 시험, 항해, 제어 및 기타 정밀기기 제조업; 광학기기 제외": "other",
    "컴퓨터 및 주변장치 제조업": "other",
    "컴퓨터 프로그래밍, 시스템 통합 및 관리업": "software",
    "텔레비전 방송업": "entertainment",
    "토목 건설업": "construction",
    "통신 및 방송 장비 제조업": "other",
    "특수 목적용 기계 제조업": "machinery",
    "펄프, 종이 및 판지 제조업": "consumer",
    "편조원단 제조업": "consumer",
    "플라스틱제품 제조업": "chemical",
    "항공 여객 운송업": "logistics",
    "항공기,우주선 및 부품 제조업": "defense",
    "합성고무 및 플라스틱 물질 제조업": "chemical",
    "해상 운송업": "logistics",
    "해체, 선별 및 원료 재생업": "chemical",
    "화학섬유 제조업": "chemical",
    "회사 본부 및 경영 컨설팅 서비스업": "holding",
}

AMBIGUOUS_INDUSTRIES = {
    "기타 금융업",
    "금융 지원 서비스업",
    "회사 본부 및 경영 컨설팅 서비스업",
    "전자부품 제조업",
    "특수 목적용 기계 제조업",
    "통신 및 방송 장비 제조업",
    "영상 및 음향기기 제조업",
    "유리 및 유리제품 제조업",
    "측정, 시험, 항해, 제어 및 기타 정밀기기 제조업; 광학기기 제외",
    "컴퓨터 및 주변장치 제조업",
}

HOLDING_INDUSTRIES = {
    "기타 금융업",
    "회사 본부 및 경영 컨설팅 서비스업",
}

HOLDING_MARKERS = ("지주", "홀딩스", "holding", "경영자문", "경영컨설팅", "지배")

GROUP_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("semicon_equipment", ("반도체 장비", "반도체제조용", "반도체 제조용", "식각", "증착", "cvd", "pvd", "etch", "scrubber", "chiller", "probe", "테스터", "검사장비", "후공정장비", "노광", "세정장비", "진공펌프")),
    ("semicon_material", ("반도체 소재", "웨이퍼", "석영유리", "쿼츠", "실리콘", "실리카", "포토레지스트", "포토", "마스크", "세라믹", "특수가스", "머티리얼", "머트리얼", "slurry")),
    ("battery", ("2차전지", "이차전지", "리튬", "배터리", "양극재", "음극재", "전해액", "분리막", "동박", "ultracapacitor", "ultra capacitor", "ess")),
    ("display", ("디스플레이", "oled", "lcd", "panel", "패널", "fpcb")),
    ("semiconductor", ("반도체", "메모리", "파운드리", "nand", "d램", "dram")),
    ("medical_device", ("의료기기", "진단기기", "치과", "임플란트", "초음파", "엑스레이", "카메라모듈", "내시경", "영상진단", "체외진단")),
    ("pharma", ("의약품", "백신", "치료제", "원료의약품", "합성의약", "제약")),
    ("bio", ("바이오", "세포", "단백질", "진단시약", "유전자", "항체", "배양", "바이오시밀러")),
    ("defense", ("방산", "군납", "레이더", "미사일", "탄약", "전투", "위성", "항공우주", "함정전투체계")),
    ("shipbuilding", ("조선", "선박", "해양", "lpg선", "엔진", "선박용")),
    ("auto", ("자동차", "차량", "모비스", "엔진", "변속기", "브레이크", "램프", "전장", "타이어", "샤시")),
    ("platform", ("전자결제", "간편결제", "간편송금", "핀테크", "pg", "결제", "payment", "커머스플랫폼", "b2b 전자상거래")),
    ("internet", ("포털", "인터넷", "검색", "호스팅", "커뮤니티", "메신저")),
    ("game", ("게임", "mmorpg", "모바일게임", "pc게임")),
    ("entertainment", ("드라마", "영화", "음반", "매니지먼트", "공연", "방송프로그램", "웹툰", "캐릭터")),
    ("software", ("소프트웨어", "si", "erp", "보안", "클라우드", "데이터", "ai", "ict", "솔루션", "플랫폼 운영")),
    ("telecom", ("통신서비스", "이동통신", "유선방송", "네트워크 장비", "중계기", "광전송", "rf 부품", "도어폰")),
    ("bank", ("금융지주", "은행", "뱅크", "저축은행")),
    ("insurance", ("보험", "재보험", "손해보험", "생명보험")),
    ("securities", ("증권", "투자증권", "자산운용", "유가증권", "선물", "벤처투자", "창업투자", "캐피탈", "신탁")),
    ("steel", ("철강", "제철", "특수강", "강관", "알루미늄", "동", "아연", "금속")),
    ("chemical", ("화학", "석유화학", "합성수지", "고무", "플라스틱", "실리카", "도료", "수지", "필름", "접착", "농약")),
    ("energy", ("정유", "석유", "lpg", "lng", "가스", "원유", "태양광", "풍력", "수소", "연료전지")),
    ("utility", ("전력", "전기공급", "도시가스", "집단에너지", "열공급", "냉온수")),
    ("construction", ("건설", "토목", "플랜트", "엔지니어링", "시멘트", "레미콘", "부동산 개발")),
    ("machinery", ("기계", "로봇", "펌프", "산업장비", "공작기계", "자동화설비", "중장비", "모터", "제어장치")),
    ("retail", ("소매", "도매", "유통", "백화점", "마트", "편의점", "면세", "홈쇼핑", "프랜차이즈")),
    ("consumer", ("의류", "화장품", "생활용품", "숙박", "교육", "출판", "담배", "가구", "주류")),
    ("food", ("식품", "음료", "주류", "제과", "제빵", "사료", "육가공", "수산가공", "낙농", "곡물")),
    ("logistics", ("운송", "물류", "해운", "항공", "창고", "택배", "여행", "렌터카")),
]

CODE_GROUP_OVERRIDES = {
    "005930": "semiconductor",
    "066570": "consumer",
    "489790": "defense",
    "002230": "utility",
    "004710": "display",
    "007540": "food",
    "009440": "holding",
    "009470": "semicon_material",
    "011070": "semicon_material",
    "011230": "semicon_material",
    "015260": "semicon_material",
    "017250": "entertainment",
    "024850": "semicon_material",
    "025320": "semicon_material",
    "027360": "securities",
    "029530": "machinery",
    "032540": "entertainment",
    "032750": "consumer",
    "033560": "consumer",
    "033790": "chemical",
    "036010": "semicon_material",
    "036690": "telecom",
    "037460": "telecom",
    "037950": "display",
    "105840": "utility",
    "192400": "consumer",
    "229640": "energy",
    "248070": "semicon_material",
    "900260": "auto",
}


class TableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._in_td = False
        self._in_th = False
        self._current_text: list[str] = []
        self._current_row: list[str] = []
        self.rows: list[list[str]] = []

    def handle_starttag(self, tag: str, _attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self._current_row = []
        elif tag == "td":
            self._in_td = True
            self._current_text = []
        elif tag == "th":
            self._in_th = True
            self._current_text = []

    def handle_data(self, data: str) -> None:
        if self._in_td or self._in_th:
            self._current_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in {"td", "th"}:
            self._current_row.append("".join(self._current_text).strip())
            self._current_text = []
            self._in_td = False
            self._in_th = False
        elif tag == "tr" and any(cell.strip() for cell in self._current_row):
            self.rows.append(self._current_row)


def _read_json(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _seed_items() -> list[dict]:
    merged: dict[str, dict] = {}
    for path in (MANUAL_UNIVERSE_PATH, DROPPED_UNIVERSE_PATH):
        for item in _read_json(path):
            code = str(item.get("code", "")).zfill(6)
            if code:
                merged[code] = {
                    "code": code,
                    "name": item.get("name", ""),
                    "group_key": item.get("group_key"),
                    "industry": item.get("industry"),
                    "sub_industry": item.get("sub_industry"),
                    "market": item.get("market"),
                    "is_etf": bool(item.get("is_etf", False)),
                }
    if not merged:
        for meta in universe_template.UNIVERSE_KR:
            merged[meta.code] = asdict(meta)
    return list(merged.values())


def _fetch_kind_rows() -> dict[str, dict[str, str]]:
    raw_html = urlopen(KIND_CORP_LIST_URL, timeout=30).read().decode(
        "euc-kr", errors="ignore"
    )
    parser = TableParser()
    parser.feed(raw_html)
    rows = parser.rows[1:]
    result: dict[str, dict[str, str]] = {}
    for row in rows:
        if len(row) < 5:
            continue
        code = row[HEADER_INDEX["code"]].strip().zfill(6)
        result[code] = {
            "code": code,
            "name": row[HEADER_INDEX["name"]].strip(),
            "market": row[HEADER_INDEX["market"]].strip(),
            "industry": row[HEADER_INDEX["industry"]].strip(),
            "products": row[HEADER_INDEX["products"]].strip(),
        }
    return result


def _normalize_parts(parts: Iterable[str | None]) -> str:
    text = " ".join(part for part in parts if part)
    return text.lower().replace("/", " ").replace(",", " ")


def _pick_group(code: str, name: str, industry: str, products: str) -> str:
    if code in CODE_GROUP_OVERRIDES:
        return CODE_GROUP_OVERRIDES[code]

    curated_group = CURATED_GROUP_BY_CODE.get(code)

    combined = _normalize_parts((name, industry, products))
    if industry in HOLDING_INDUSTRIES and any(marker in combined for marker in HOLDING_MARKERS):
        return "holding"

    for group_key, keywords in GROUP_KEYWORDS:
        if any(keyword.lower() in combined for keyword in keywords):
            return group_key

    if industry in AMBIGUOUS_INDUSTRIES and curated_group and curated_group != "other":
        return curated_group

    return INDUSTRY_GROUP_MAP.get(industry, "other")


def rebuild_manual_universe() -> tuple[list[dict], list[dict]]:
    seed_items = _seed_items()
    kind_rows = _fetch_kind_rows()
    rebuilt: list[dict] = []
    dropped: list[dict] = []

    for item in seed_items:
        code = item["code"]
        row = kind_rows.get(code)
        if row is None:
            dropped.append(item)
            continue

        group_key = _pick_group(
            code=code,
            name=row["name"],
            industry=row["industry"],
            products=row["products"],
        )
        rebuilt.append(
            {
                "code": code,
                "name": row["name"],
                "group_key": group_key,
                "industry": row["industry"] or CURATED_INDUSTRY_BY_CODE.get(code) or GROUP_LABELS[group_key],
                "sub_industry": None,
                "market": row["market"] or item.get("market"),
                "is_etf": False,
            }
        )

    rebuilt.sort(key=lambda entry: entry["code"])
    dropped.sort(key=lambda entry: entry["code"])
    return rebuilt, dropped


def rebuild_cache(manual_universe: list[dict]) -> dict:
    return {
        "date": None,
        "base": len(manual_universe),
        "etl": 0,
        "etf": 0,
        "auto_added": 0,
        "final": len(manual_universe),
        "codes": [item["code"] for item in manual_universe],
        "items": manual_universe,
    }


def main() -> None:
    manual_universe, dropped = rebuild_manual_universe()
    _write_json(MANUAL_UNIVERSE_PATH, manual_universe)
    _write_json(DROPPED_UNIVERSE_PATH, dropped)
    _write_json(UNIVERSE_CACHE_PATH, rebuild_cache(manual_universe))

    counts = Counter(item["group_key"] for item in manual_universe)
    print(f"rebuilt={len(manual_universe)} dropped={len(dropped)}")
    print(f"groups={counts.most_common(12)}")


if __name__ == "__main__":
    main()
