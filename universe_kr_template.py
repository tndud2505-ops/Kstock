from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from services.models import SymbolMeta

# 운영 원칙
# - industry/sub_industry는 무시하고 group_key만 신뢰한다.
# - Main/RS는 동일 universe를 공유한다.
# - 실제 운영 시 이 파일만 유지보수한다.

GROUP_KEYS = [
    "semiconductor",
    "holding",
    "auto",
    "battery",
    "bio",
    "shipbuilding",
    "internet",
    "defense",
    "bank",
    "insurance",
    "securities",
    "steel",
    "chemical",
    "energy",
    "utility",
    "retail",
    "consumer",
    "telecom",
    "construction",
    "machinery",
    "display",
    "software",
    "game",
    "entertainment",
    "logistics",
    "semicon_equipment",
    "semicon_material",
    "platform",
    "medical_device",
    "pharma",
    "food",
    "other",
]

AUTO_UNIVERSE_TARGET = 2500
ALL_STOCKS_PATH = Path(__file__).resolve().parent / "cache" / "all_stocks.json"
MANUAL_UNIVERSE_PATH = Path(__file__).resolve().parent / "data" / "manual_universe_kr.json"

GROUP_LABELS = {
    "semiconductor": "반도체",
    "holding": "지주사",
    "auto": "자동차",
    "battery": "이차전지",
    "bio": "바이오",
    "shipbuilding": "조선",
    "internet": "인터넷",
    "defense": "방산",
    "bank": "은행",
    "insurance": "보험",
    "securities": "증권",
    "steel": "철강",
    "chemical": "화학",
    "energy": "에너지",
    "utility": "유틸리티",
    "retail": "유통",
    "consumer": "소비재",
    "telecom": "통신",
    "construction": "건설",
    "machinery": "기계",
    "display": "디스플레이",
    "software": "소프트웨어",
    "game": "게임",
    "entertainment": "엔터테인먼트",
    "logistics": "물류",
    "semicon_equipment": "반도체장비",
    "semicon_material": "반도체소재",
    "platform": "플랫폼",
    "medical_device": "의료기기",
    "pharma": "제약",
    "food": "식품",
    "other": "기타",
}

ETF_NAME_KEYWORDS = (
    "TIGER",
    "KODEX",
    "KOSEF",
    "KBSTAR",
    "HANARO",
    "ARIRANG",
    "ACE",
    "RISE",
    "TIMEFOLIO",
    "PLUS",
    "SOL",
    "TREX",
    "FOCUS",
    "QV",
    "SMART",
    "ETN",
    "ETF",
    "스팩",
    "리츠",
    "인버스",
    "레버리지",
    "액티브",
    "선물",
    "채권",
)

PREFERRED_STOCK_PATTERN = re.compile(r"(?:우|우B|1우|2우B|3우B|전환우|우선주)$")

GROUP_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("semiconductor", ("반도체", "하이닉스", "실리콘", "칩", "파운드리")),
    ("semicon_equipment", ("베큠", "장비", "테크닉스", "주성엔지니어링", "유진테크", "원익ips", "sfa반도체")),
    ("semicon_material", ("머트리얼", "qnc", "케미칼", "첨단소재", "웨이퍼", "포토", "마스크")),
    ("battery", ("배터리", "전지", "양극재", "음극재", "전해질", "분리막", "리튬", "에너지솔루션")),
    ("auto", ("자동차", "모비스", "기아", "현대차", "타이어", "만도", "위아", "오토텍", "한온", "에스엘")),
    ("shipbuilding", ("조선", "중공업", "오션", "조선해양", "해양플랜트", "엔진")),
    ("defense", ("방산", "항공우주", "한화에어로", "lig넥스원", "로템", "쎄트렉", "휴니드")),
    ("bank", ("금융지주", "은행", "뱅크", "저축은행")),
    ("insurance", ("손해보험", "화재", "생명", "보험", "코리안리")),
    ("securities", ("증권", "선물", "자산운용", "투자증권", "금융투자")),
    ("steel", ("제철", "철강", "스틸", "특수강", "금속")),
    ("chemical", ("화학", "케미칼", "케미", "소재", "신소재", "첨단소재")),
    ("utility", ("한국전력", "가스공사", "발전", "전력", "전기")),
    ("energy", ("에너지", "가스", "오일", "석유", "정유", "풍력", "태양광", "수소")),
    ("construction", ("건설", "토건", "개발", "플랜트", "엔지니어링")),
    ("machinery", ("기계", "로봇", "자동화", "산업", "유압", "중장비")),
    ("display", ("디스플레이", "oled", "lcd", "패널")),
    ("telecom", ("텔레콤", "통신", "kt", "lg유플러스")),
    ("platform", ("페이", "결제", "kcp", "이니시스", "모빌리언스", "머니트리")),
    ("internet", ("naver", "카카오", "포털", "인터넷")),
    ("software", ("소프트", "소프트웨어", "클라우드", "데이터", "솔루션", "erp", "보안", "ai")),
    ("game", ("게임", "크래프톤", "넷마블", "펄어비스", "위메이드", "엔씨", "컴투스", "네오위즈")),
    ("entertainment", ("엔터", "ent.", "하이브", "jyp", "sm ", "yg", "스튜디오", "콘텐츠", "미디어")),
    ("medical_device", ("의료기기", "임플란트", "메디칼", "치과", "클래시스", "레이", "오스템")),
    ("pharma", ("제약", "약품", "생명과학", "바이오", "헬스케어", "메디")),
    ("food", ("식품", "푸드", "제과", "제당", "음료", "사료", "주류", "농심", "오리온")),
    ("retail", ("리테일", "백화점", "마트", "쇼핑", "면세점", "편의점")),
    ("consumer", ("화장품", "패션", "의류", "생활", "코스메", "애경", "아모레", "f&f")),
    ("logistics", ("물류", "택배", "해운", "항공", "운수", "대한통운", "hmm")),
]

UNIVERSE_KR = [
    # semiconductor
    SymbolMeta("005930", "삼성전자", group_key="semiconductor"),
    SymbolMeta("000660", "SK하이닉스", group_key="semiconductor"),
    SymbolMeta("042700", "한미반도체", group_key="semiconductor"),
    SymbolMeta("058470", "리노공업", group_key="semiconductor"),
    SymbolMeta("000990", "DB하이텍", group_key="semiconductor"),
    SymbolMeta("067310", "하나마이크론", group_key="semiconductor"),
    SymbolMeta("033640", "네패스", group_key="semiconductor"),
    SymbolMeta("036540", "SFA반도체", group_key="semiconductor"),
    SymbolMeta("089140", "넥스틴", group_key="semiconductor"),
    SymbolMeta("039030", "이오테크닉스", group_key="semiconductor"),
    SymbolMeta("240810", "원익IPS", group_key="semiconductor"),
    SymbolMeta("084370", "유진테크", group_key="semiconductor"),
    SymbolMeta("101490", "에스앤에스텍", group_key="semiconductor"),
    SymbolMeta("095340", "ISC", group_key="semiconductor"),

    # semicon_equipment
    SymbolMeta("074600", "원익QnC", group_key="semicon_equipment"),
    SymbolMeta("357780", "솔브레인", group_key="semicon_equipment"),
    SymbolMeta("014680", "한솔케미칼", group_key="semicon_equipment"),
    SymbolMeta("178320", "서진시스템", group_key="semicon_equipment"),
    SymbolMeta("294090", "이오플로우", group_key="semicon_equipment"),
    SymbolMeta("078600", "대주전자재료", group_key="semicon_equipment"),
    SymbolMeta("171090", "선익시스템", group_key="semicon_equipment"),
    SymbolMeta("264450", "유비쿼스", group_key="semicon_equipment"),
    SymbolMeta("336370", "솔루스첨단소재", group_key="semicon_equipment"),
    SymbolMeta("272290", "이녹스첨단소재", group_key="semicon_equipment"),
    SymbolMeta("253450", "스튜디오드래곤", group_key="semicon_equipment"),
    SymbolMeta("220260", "켐트로닉스", group_key="semicon_equipment"),

    # semicon_material
    SymbolMeta("036930", "주성엔지니어링", group_key="semicon_material"),
    SymbolMeta("112290", "와이씨켐", group_key="semicon_material"),
    SymbolMeta("083450", "GST", group_key="semicon_material"),
    SymbolMeta("104830", "원익머트리얼즈", group_key="semicon_material"),
    SymbolMeta("353200", "대덕전자", group_key="semicon_material"),
    SymbolMeta("285490", "노바텍", group_key="semicon_material"),
    SymbolMeta("214450", "파마리서치", group_key="semicon_material"),
    SymbolMeta("161390", "한국타이어앤테크놀로지", group_key="semicon_material"),
    SymbolMeta("083310", "엘오티베큠", group_key="semicon_material"),
    SymbolMeta("347890", "엠투아이", group_key="semicon_material"),
    SymbolMeta("214150", "클래시스", group_key="semicon_material"),
    SymbolMeta("393890", "더블유씨피", group_key="semicon_material"),

    # auto
    SymbolMeta("005380", "현대차", group_key="auto"),
    SymbolMeta("000270", "기아", group_key="auto"),
    SymbolMeta("012330", "현대모비스", group_key="auto"),
    SymbolMeta("204320", "HL만도", group_key="auto"),
    SymbolMeta("011210", "현대위아", group_key="auto"),
    SymbolMeta("200880", "서연이화", group_key="auto"),
    SymbolMeta("161390", "한국타이어앤테크놀로지", group_key="auto"),
    SymbolMeta("005850", "에스엘", group_key="auto"),
    SymbolMeta("123040", "엠에스오토텍", group_key="auto"),
    SymbolMeta("018880", "한온시스템", group_key="auto"),
    SymbolMeta("010690", "화신", group_key="auto"),
    SymbolMeta("271940", "일진하이솔루스", group_key="auto"),
    SymbolMeta("013570", "디와이", group_key="auto"),
    SymbolMeta("073240", "금호타이어", group_key="auto"),

    # battery
    SymbolMeta("373220", "LG에너지솔루션", group_key="battery"),
    SymbolMeta("006400", "삼성SDI", group_key="battery"),
    SymbolMeta("003670", "포스코퓨처엠", group_key="battery"),
    SymbolMeta("247540", "에코프로비엠", group_key="battery"),
    SymbolMeta("066970", "엘앤에프", group_key="battery"),
    SymbolMeta("450080", "에코프로머티", group_key="battery"),
    SymbolMeta("086520", "에코프로", group_key="battery"),
    SymbolMeta("078600", "대주전자재료", group_key="battery"),
    SymbolMeta("393890", "더블유씨피", group_key="battery"),
    SymbolMeta("361610", "SK아이이테크놀로지", group_key="battery"),
    SymbolMeta("348370", "엔켐", group_key="battery"),
    SymbolMeta("005070", "코스모신소재", group_key="battery"),
    SymbolMeta("178920", "PI첨단소재", group_key="battery"),
    SymbolMeta("083930", "아바코", group_key="battery"),

    # bio
    SymbolMeta("207940", "삼성바이오로직스", group_key="bio"),
    SymbolMeta("068270", "셀트리온", group_key="bio"),
    SymbolMeta("196170", "알테오젠", group_key="bio"),
    SymbolMeta("141080", "리가켐바이오", group_key="bio"),
    SymbolMeta("298380", "에이비엘바이오", group_key="bio"),
    SymbolMeta("128940", "한미약품", group_key="bio"),
    SymbolMeta("000100", "유한양행", group_key="bio"),
    SymbolMeta("006280", "녹십자", group_key="bio"),
    SymbolMeta("185750", "종근당", group_key="bio"),
    SymbolMeta("214450", "파마리서치", group_key="bio"),
    SymbolMeta("214150", "클래시스", group_key="bio"),
    SymbolMeta("145020", "휴젤", group_key="bio"),
    SymbolMeta("237690", "에스티팜", group_key="bio"),
    SymbolMeta("950210", "프레스티지바이오파마", group_key="bio"),

    # pharma
    SymbolMeta("326030", "SK바이오팜", group_key="pharma"),
    SymbolMeta("302440", "SK바이오사이언스", group_key="pharma"),
    SymbolMeta("000250", "삼천당제약", group_key="pharma"),
    SymbolMeta("086900", "메디톡스", group_key="pharma"),
    SymbolMeta("214370", "케어젠", group_key="pharma"),
    SymbolMeta("039200", "오스코텍", group_key="pharma"),
    SymbolMeta("064550", "바이오니아", group_key="pharma"),
    SymbolMeta("067630", "HLB생명과학", group_key="pharma"),
    SymbolMeta("028300", "HLB", group_key="pharma"),
    SymbolMeta("293490", "카카오게임즈", group_key="pharma"),
    SymbolMeta("950160", "코오롱티슈진", group_key="pharma"),
    SymbolMeta("950130", "엑세스바이오", group_key="pharma"),

    # medical_device
    SymbolMeta("287410", "제이시스메디칼", group_key="medical_device"),
    SymbolMeta("290650", "엘앤씨바이오", group_key="medical_device"),
    SymbolMeta("214680", "디알텍", group_key="medical_device"),
    SymbolMeta("060720", "KH바텍", group_key="medical_device"),
    SymbolMeta("048260", "오스템임플란트", group_key="medical_device"),
    SymbolMeta("214150", "클래시스", group_key="medical_device"),
    SymbolMeta("228670", "레이", group_key="medical_device"),
    SymbolMeta("214370", "케어젠", group_key="medical_device"),
    SymbolMeta("263750", "펄어비스", group_key="medical_device"),
    SymbolMeta("950140", "잉글우드랩", group_key="medical_device"),
    SymbolMeta("041960", "코미팜", group_key="medical_device"),
    SymbolMeta("041510", "에스엠", group_key="medical_device"),

    # shipbuilding
    SymbolMeta("267250", "HD현대", group_key="shipbuilding"),
    SymbolMeta("329180", "HD현대중공업", group_key="shipbuilding"),
    SymbolMeta("042660", "한화오션", group_key="shipbuilding"),
    SymbolMeta("010140", "삼성중공업", group_key="shipbuilding"),
    SymbolMeta("100090", "SK오션플랜트", group_key="shipbuilding"),
    SymbolMeta("017960", "한국카본", group_key="shipbuilding"),
    SymbolMeta("009540", "HD한국조선해양", group_key="shipbuilding"),
    SymbolMeta("010620", "HD현대미포", group_key="shipbuilding"),
    SymbolMeta("340930", "유일에너테크", group_key="shipbuilding"),
    SymbolMeta("082740", "한화엔진", group_key="shipbuilding"),
    SymbolMeta("077970", "STX엔진", group_key="shipbuilding"),
    SymbolMeta("042670", "HD현대인프라코어", group_key="shipbuilding"),

    # internet
    SymbolMeta("035420", "NAVER", group_key="internet"),
    SymbolMeta("035720", "카카오", group_key="internet"),
    SymbolMeta("012510", "더존비즈온", group_key="internet"),
    SymbolMeta("377300", "카카오페이", group_key="internet"),
    SymbolMeta("323410", "카카오뱅크", group_key="internet"),
    SymbolMeta("251270", "넷마블", group_key="internet"),
    SymbolMeta("293490", "카카오게임즈", group_key="internet"),
    SymbolMeta("259960", "크래프톤", group_key="internet"),
    SymbolMeta("263750", "펄어비스", group_key="internet"),
    SymbolMeta("036570", "엔씨소프트", group_key="internet"),
    SymbolMeta("112040", "위메이드", group_key="internet"),
    SymbolMeta("041510", "에스엠", group_key="internet"),
    SymbolMeta("181710", "NHN", group_key="internet"),
    SymbolMeta("214320", "이노션", group_key="internet"),

    # platform
    SymbolMeta("377030", "맥스트", group_key="platform"),
    SymbolMeta("347860", "알체라", group_key="platform"),
    SymbolMeta("417200", "LS머트리얼즈", group_key="platform"),
    SymbolMeta("036830", "솔브레인홀딩스", group_key="platform"),
    SymbolMeta("094480", "갤럭시아머니트리", group_key="platform"),
    SymbolMeta("060250", "NHN KCP", group_key="platform"),
    SymbolMeta("046440", "KG모빌리언스", group_key="platform"),
    SymbolMeta("030200", "KT", group_key="platform"),
    SymbolMeta("017670", "SK텔레콤", group_key="platform"),
    SymbolMeta("032640", "LG유플러스", group_key="platform"),
    SymbolMeta("035600", "KG이니시스", group_key="platform"),
    SymbolMeta("052400", "코나아이", group_key="platform"),

    # defense
    SymbolMeta("012450", "한화에어로스페이스", group_key="defense"),
    SymbolMeta("047810", "한국항공우주", group_key="defense"),
    SymbolMeta("079550", "LIG넥스원", group_key="defense"),
    SymbolMeta("272210", "한화시스템", group_key="defense"),
    SymbolMeta("000880", "한화", group_key="defense"),
    SymbolMeta("042670", "HD현대인프라코어", group_key="defense"),
    SymbolMeta("077970", "STX엔진", group_key="defense"),
    SymbolMeta("010120", "LS ELECTRIC", group_key="defense"),
    SymbolMeta("015760", "한국전력", group_key="defense"),
    SymbolMeta("064350", "현대로템", group_key="defense"),
    SymbolMeta("005870", "휴니드", group_key="defense"),
    SymbolMeta("099320", "쎄트렉아이", group_key="defense"),

    # bank
    SymbolMeta("105560", "KB금융", group_key="bank"),
    SymbolMeta("055550", "신한지주", group_key="bank"),
    SymbolMeta("316140", "우리금융지주", group_key="bank"),
    SymbolMeta("086790", "하나금융지주", group_key="bank"),
    SymbolMeta("138930", "BNK금융지주", group_key="bank"),
    SymbolMeta("139130", "DGB금융지주", group_key="bank"),
    SymbolMeta("175330", "JB금융지주", group_key="bank"),
    SymbolMeta("024110", "기업은행", group_key="bank"),
    SymbolMeta("323410", "카카오뱅크", group_key="bank"),
    SymbolMeta("006220", "제주은행", group_key="bank"),
    SymbolMeta("192080", "더즌", group_key="bank"),
    SymbolMeta("032830", "삼성생명", group_key="bank"),

    # insurance
    SymbolMeta("032830", "삼성생명", group_key="insurance"),
    SymbolMeta("088350", "한화생명", group_key="insurance"),
    SymbolMeta("000810", "삼성화재", group_key="insurance"),
    SymbolMeta("005830", "DB손해보험", group_key="insurance"),
    SymbolMeta("001450", "현대해상", group_key="insurance"),
    SymbolMeta("000060", "메리츠화재", group_key="insurance"),
    SymbolMeta("085620", "미래에셋생명", group_key="insurance"),
    SymbolMeta("003690", "코리안리", group_key="insurance"),
    SymbolMeta("082640", "동양생명", group_key="insurance"),
    SymbolMeta("316140", "우리금융지주", group_key="insurance"),

    # securities
    SymbolMeta("006800", "미래에셋증권", group_key="securities"),
    SymbolMeta("039490", "키움증권", group_key="securities"),
    SymbolMeta("005940", "NH투자증권", group_key="securities"),
    SymbolMeta("016360", "삼성증권", group_key="securities"),
    SymbolMeta("001500", "현대차증권", group_key="securities"),
    SymbolMeta("030610", "교보증권", group_key="securities"),
    SymbolMeta("003540", "대신증권", group_key="securities"),
    SymbolMeta("008560", "메리츠증권", group_key="securities"),
    SymbolMeta("078930", "GS", group_key="securities"),
    SymbolMeta("001720", "신영증권", group_key="securities"),

    # steel
    SymbolMeta("005490", "POSCO홀딩스", group_key="steel"),
    SymbolMeta("004020", "현대제철", group_key="steel"),
    SymbolMeta("460860", "동국제강", group_key="steel"),
    SymbolMeta("001430", "세아베스틸지주", group_key="steel"),
    SymbolMeta("084010", "대한제강", group_key="steel"),
    SymbolMeta("120110", "코오롱인더", group_key="steel"),
    SymbolMeta("001230", "동국홀딩스", group_key="steel"),
    SymbolMeta("058430", "포스코스틸리온", group_key="steel"),
    SymbolMeta("008260", "NI스틸", group_key="steel"),
    SymbolMeta("058650", "세아홀딩스", group_key="steel"),

    # chemical
    SymbolMeta("051910", "LG화학", group_key="chemical"),
    SymbolMeta("011170", "롯데케미칼", group_key="chemical"),
    SymbolMeta("006650", "대한유화", group_key="chemical"),
    SymbolMeta("009830", "한화솔루션", group_key="chemical"),
    SymbolMeta("457190", "이수스페셜티케미컬", group_key="chemical"),
    SymbolMeta("014830", "유니드", group_key="chemical"),
    SymbolMeta("002380", "KCC", group_key="chemical"),
    SymbolMeta("003240", "태광산업", group_key="chemical"),
    SymbolMeta("298050", "효성첨단소재", group_key="chemical"),
    SymbolMeta("298020", "효성티앤씨", group_key="chemical"),
    SymbolMeta("192820", "코스맥스", group_key="chemical"),
    SymbolMeta("161890", "한국콜마", group_key="chemical"),

    # energy
    SymbolMeta("096770", "SK이노베이션", group_key="energy"),
    SymbolMeta("267260", "HD현대일렉트릭", group_key="energy"),
    SymbolMeta("010950", "S-Oil", group_key="energy"),
    SymbolMeta("078930", "GS", group_key="energy"),
    SymbolMeta("267290", "경동도시가스", group_key="energy"),
    SymbolMeta("017390", "서울가스", group_key="energy"),
    SymbolMeta("018670", "SK가스", group_key="energy"),
    SymbolMeta("017960", "한국카본", group_key="energy"),
    SymbolMeta("336260", "두산퓨얼셀", group_key="energy"),
    SymbolMeta("271940", "일진하이솔루스", group_key="energy"),
    SymbolMeta("034020", "두산에너빌리티", group_key="energy"),
    SymbolMeta("009540", "HD한국조선해양", group_key="energy"),

    # utility
    SymbolMeta("015760", "한국전력", group_key="utility"),
    SymbolMeta("036460", "한국가스공사", group_key="utility"),
    SymbolMeta("000720", "현대건설", group_key="utility"),
    SymbolMeta("267260", "HD현대일렉트릭", group_key="utility"),
    SymbolMeta("017800", "현대엘리베이", group_key="utility"),
    SymbolMeta("010120", "LS ELECTRIC", group_key="utility"),
    SymbolMeta("001820", "삼화콘덴서", group_key="utility"),
    SymbolMeta("066570", "LG전자", group_key="utility"),
    SymbolMeta("030200", "KT", group_key="utility"),
    SymbolMeta("103590", "일진전기", group_key="utility"),

    # retail
    SymbolMeta("139480", "이마트", group_key="retail"),
    SymbolMeta("023530", "롯데쇼핑", group_key="retail"),
    SymbolMeta("282330", "BGF리테일", group_key="retail"),
    SymbolMeta("007070", "GS리테일", group_key="retail"),
    SymbolMeta("069960", "현대백화점", group_key="retail"),
    SymbolMeta("115390", "락앤락", group_key="retail"),
    SymbolMeta("383220", "F&F", group_key="retail"),
    SymbolMeta("111770", "영원무역", group_key="retail"),
    SymbolMeta("000120", "CJ대한통운", group_key="retail"),
    SymbolMeta("051900", "LG생활건강", group_key="retail"),
    SymbolMeta("161890", "한국콜마", group_key="retail"),
    SymbolMeta("192820", "코스맥스", group_key="retail"),

    # consumer
    SymbolMeta("051900", "LG생활건강", group_key="consumer"),
    SymbolMeta("090430", "아모레퍼시픽", group_key="consumer"),
    SymbolMeta("009240", "한샘", group_key="consumer"),
    SymbolMeta("014820", "동원시스템즈", group_key="consumer"),
    SymbolMeta("097950", "CJ제일제당", group_key="consumer"),
    SymbolMeta("280360", "롯데웰푸드", group_key="consumer"),
    SymbolMeta("145990", "삼양사", group_key="consumer"),
    SymbolMeta("271560", "오리온", group_key="consumer"),
    SymbolMeta("003230", "삼양식품", group_key="consumer"),
    SymbolMeta("004370", "농심", group_key="consumer"),
    SymbolMeta("005300", "롯데칠성", group_key="consumer"),
    SymbolMeta("001680", "대상", group_key="consumer"),
    SymbolMeta("280360", "롯데웰푸드", group_key="consumer"),
    SymbolMeta("271560", "오리온", group_key="consumer"),

    # food
    SymbolMeta("097950", "CJ제일제당", group_key="food"),
    SymbolMeta("271560", "오리온", group_key="food"),
    SymbolMeta("003230", "삼양식품", group_key="food"),
    SymbolMeta("004370", "농심", group_key="food"),
    SymbolMeta("005300", "롯데칠성", group_key="food"),
    SymbolMeta("001680", "대상", group_key="food"),
    SymbolMeta("145990", "삼양사", group_key="food"),
    SymbolMeta("280360", "롯데웰푸드", group_key="food"),
    SymbolMeta("001800", "오리온홀딩스", group_key="food"),
    SymbolMeta("007310", "오뚜기", group_key="food"),
    SymbolMeta("248170", "샘표식품", group_key="food"),
    SymbolMeta("036580", "팜스코", group_key="food"),

    # telecom
    SymbolMeta("017670", "SK텔레콤", group_key="telecom"),
    SymbolMeta("030200", "KT", group_key="telecom"),
    SymbolMeta("032640", "LG유플러스", group_key="telecom"),
    SymbolMeta("361610", "SK아이이테크놀로지", group_key="telecom"),
    SymbolMeta("029780", "삼성카드", group_key="telecom"),
    SymbolMeta("046440", "KG모빌리언스", group_key="telecom"),
    SymbolMeta("060250", "NHN KCP", group_key="telecom"),
    SymbolMeta("035600", "KG이니시스", group_key="telecom"),
    SymbolMeta("052400", "코나아이", group_key="telecom"),
    SymbolMeta("033780", "KT&G", group_key="telecom"),

    # construction
    SymbolMeta("000720", "현대건설", group_key="construction"),
    SymbolMeta("047040", "대우건설", group_key="construction"),
    SymbolMeta("028260", "삼성물산", group_key="construction"),
    SymbolMeta("006360", "GS건설", group_key="construction"),
    SymbolMeta("375500", "DL이앤씨", group_key="construction"),
    SymbolMeta("000210", "DL", group_key="construction"),
    SymbolMeta("097230", "HJ중공업", group_key="construction"),
    SymbolMeta("006260", "LS", group_key="construction"),
    SymbolMeta("000500", "가온전선", group_key="construction"),
    SymbolMeta("001120", "LX인터내셔널", group_key="construction"),
    SymbolMeta("294870", "HDC현대산업개발", group_key="construction"),
    SymbolMeta("014790", "HL D&I", group_key="construction"),

    # machinery
    SymbolMeta("042670", "HD현대인프라코어", group_key="machinery"),
    SymbolMeta("267270", "HD현대건설기계", group_key="machinery"),
    SymbolMeta("064350", "현대로템", group_key="machinery"),
    SymbolMeta("034020", "두산에너빌리티", group_key="machinery"),
    SymbolMeta("000150", "두산", group_key="machinery"),
    SymbolMeta("241560", "두산밥캣", group_key="machinery"),
    SymbolMeta("010620", "HD현대미포", group_key="machinery"),
    SymbolMeta("267250", "HD현대", group_key="machinery"),
    SymbolMeta("011210", "현대위아", group_key="machinery"),
    SymbolMeta("010120", "LS ELECTRIC", group_key="machinery"),
    SymbolMeta("267260", "HD현대일렉트릭", group_key="machinery"),
    SymbolMeta("010060", "OCI홀딩스", group_key="machinery"),

    # display
    SymbolMeta("034220", "LG디스플레이", group_key="display"),
    SymbolMeta("034730", "SK", group_key="display"),
    SymbolMeta("034950", "한국기업평가", group_key="display"),
    SymbolMeta("034730", "SK", group_key="display"),
    SymbolMeta("020760", "일진디스플", group_key="display"),
    SymbolMeta("007660", "이수페타시스", group_key="display"),
    SymbolMeta("007810", "코리아써키트", group_key="display"),
    SymbolMeta("009150", "삼성전기", group_key="display"),
    SymbolMeta("353200", "대덕전자", group_key="display"),
    SymbolMeta("008060", "대덕", group_key="display"),
    SymbolMeta("007660", "이수페타시스", group_key="display"),
    SymbolMeta("272290", "이녹스첨단소재", group_key="display"),

    # software
    SymbolMeta("012510", "더존비즈온", group_key="software"),
    SymbolMeta("030520", "한글과컴퓨터", group_key="software"),
    SymbolMeta("053800", "안랩", group_key="software"),
    SymbolMeta("035900", "JYP Ent.", group_key="software"),
    SymbolMeta("378340", "필에너지", group_key="software"),
    SymbolMeta("307950", "현대오토에버", group_key="software"),
    SymbolMeta("094480", "갤럭시아머니트리", group_key="software"),
    SymbolMeta("365340", "성일하이텍", group_key="software"),
    SymbolMeta("035760", "CJ ENM", group_key="software"),
    SymbolMeta("181710", "NHN", group_key="software"),
    SymbolMeta("032350", "롯데관광개발", group_key="software"),
    SymbolMeta("036570", "엔씨소프트", group_key="software"),

    # game
    SymbolMeta("259960", "크래프톤", group_key="game"),
    SymbolMeta("036570", "엔씨소프트", group_key="game"),
    SymbolMeta("251270", "넷마블", group_key="game"),
    SymbolMeta("293490", "카카오게임즈", group_key="game"),
    SymbolMeta("263750", "펄어비스", group_key="game"),
    SymbolMeta("112040", "위메이드", group_key="game"),
    SymbolMeta("225570", "넥슨게임즈", group_key="game"),
    SymbolMeta("095660", "네오위즈", group_key="game"),
    SymbolMeta("299900", "위지윅스튜디오", group_key="game"),
    SymbolMeta("194480", "데브시스터즈", group_key="game"),
    SymbolMeta("041190", "우리기술투자", group_key="game"),
    SymbolMeta("950190", "미투온", group_key="game"),

    # entertainment
    SymbolMeta("352820", "하이브", group_key="entertainment"),
    SymbolMeta("041510", "에스엠", group_key="entertainment"),
    SymbolMeta("035900", "JYP Ent.", group_key="entertainment"),
    SymbolMeta("122870", "와이지엔터테인먼트", group_key="entertainment"),
    SymbolMeta("253450", "스튜디오드래곤", group_key="entertainment"),
    SymbolMeta("035760", "CJ ENM", group_key="entertainment"),
    SymbolMeta("361570", "알비더블유", group_key="entertainment"),
    SymbolMeta("299900", "위지윅스튜디오", group_key="entertainment"),
    SymbolMeta("048550", "SM C&C", group_key="entertainment"),
    SymbolMeta("078860", "아이오케이", group_key="entertainment"),
    SymbolMeta("032350", "롯데관광개발", group_key="entertainment"),
    SymbolMeta("214320", "이노션", group_key="entertainment"),

    # logistics
    SymbolMeta("000120", "CJ대한통운", group_key="logistics"),
    SymbolMeta("028670", "팬오션", group_key="logistics"),
    SymbolMeta("003490", "대한항공", group_key="logistics"),
    SymbolMeta("020560", "아시아나항공", group_key="logistics"),
    SymbolMeta("086280", "현대글로비스", group_key="logistics"),
    SymbolMeta("089590", "제주항공", group_key="logistics"),
    SymbolMeta("272450", "진에어", group_key="logistics"),
    SymbolMeta("180640", "한진칼", group_key="logistics"),
    SymbolMeta("002320", "한진", group_key="logistics"),
    SymbolMeta("003100", "선광", group_key="logistics"),
    SymbolMeta("011200", "HMM", group_key="logistics"),
    SymbolMeta("091810", "티웨이항공", group_key="logistics"),
]

def build_default_universe() -> list[SymbolMeta]:
    manual = _load_manual_universe()
    seed_universe = manual if manual else UNIVERSE_KR
    unique: list[SymbolMeta] = []
    seen_codes: set[str] = set()
    for meta in seed_universe:
        if meta.code in seen_codes:
            continue
        seen_codes.add(meta.code)
        unique.append(_ensure_industry(meta))

    if len(unique) < AUTO_UNIVERSE_TARGET:
        for meta in _load_auto_universe(tuple(sorted(seen_codes))):
            if meta.code in seen_codes:
                continue
            seen_codes.add(meta.code)
            unique.append(meta)
            if len(unique) >= AUTO_UNIVERSE_TARGET:
                break
    return unique


def _load_manual_universe() -> list[SymbolMeta]:
    if not MANUAL_UNIVERSE_PATH.is_file():
        return []
    try:
        raw = json.loads(MANUAL_UNIVERSE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return []
    if not isinstance(raw, list):
        return []

    out: list[SymbolMeta] = []
    seen_codes: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        code = str(item.get("code") or "").strip().upper()
        name = str(item.get("name") or "").strip()
        if not code or not name or code in seen_codes:
            continue
        seen_codes.add(code)
        group_key = str(item.get("group_key") or "other").strip() or "other"
        out.append(
            SymbolMeta(
                code=code,
                name=name,
                market=item.get("market"),
                industry=str(item.get("industry") or GROUP_LABELS.get(group_key, GROUP_LABELS["other"])),
                sub_industry=item.get("sub_industry"),
                is_etf=bool(item.get("is_etf", False)),
                group_key=group_key,
            )
        )
    return out


def _ensure_industry(meta: SymbolMeta) -> SymbolMeta:
    group_key = meta.group_key or "other"
    return SymbolMeta(
        code=meta.code,
        name=meta.name,
        market=meta.market,
        industry=meta.industry or GROUP_LABELS.get(group_key, GROUP_LABELS["other"]),
        sub_industry=meta.sub_industry,
        is_etf=meta.is_etf,
        group_key=group_key,
    )


def _looks_like_common_stock(code: str, name: str) -> bool:
    text = (name or "").strip()
    upper = text.upper()
    return (
        len(code) == 6
        and code.isdigit()
        and not PREFERRED_STOCK_PATTERN.search(text)
        and not any(token in upper for token in ETF_NAME_KEYWORDS)
    )


def _classify_group(code: str, name: str, curated_group_by_code: dict[str, str]) -> str:
    if code in curated_group_by_code:
        return curated_group_by_code[code]

    text = (name or "").strip()
    lower = text.lower()
    upper = text.upper()
    for group_key, keywords in GROUP_KEYWORDS:
        for keyword in keywords:
            probe = keyword.lower() if keyword.isascii() else keyword
            haystack = lower if keyword.isascii() else text
            if probe in haystack:
                return group_key

    if any(token in text for token in ("바이오", "유전자", "항체", "세포", "진단")):
        return "bio"
    if any(token in text for token in ("제약", "약품", "파마", "헬스", "메디")):
        return "pharma"
    if any(token in text for token in ("의료", "임플란트", "치과", "뷰티", "피부", "에스테틱")):
        return "medical_device"
    if any(token in text for token in ("반도체", "웨이퍼", "칩", "실리콘")):
        return "semiconductor"
    if any(token in text for token in ("디스플레이", "패널", "oled", "lcd", "led", "루멘", "광학")):
        return "display"
    if any(token in text for token in ("전자", "전기", "시스템", "소프트", "솔루션", "정보", "데이터", "테크", "테크노", "컴퓨터", "네트웍", "네트워크")):
        return "software"
    if any(token in text for token in ("중공", "정밀", "기계", "기공", "기전", "산업", "공업", "유압", "로봇", "모터")):
        return "machinery"
    if any(token in text for token in ("건설", "토건", "시멘트", "레미콘", "건재")):
        return "construction"
    if any(token in text for token in ("철강", "스틸", "금속", "강관", "제강", "제철")):
        return "steel"
    if any(token in text for token in ("화학", "케미", "소재", "폴리머", "합성", "수지")):
        return "chemical"
    if any(token in text for token in ("식품", "푸드", "음료", "주류", "사료", "제당", "제과")):
        return "food"
    if any(token in text for token in ("유통", "쇼핑", "마트", "백화점", "상사", "면세점")):
        return "retail"
    if any(token in text for token in ("패션", "의류", "화장품", "생활", "섬유", "제지", "코스메", "아웃도어")):
        return "consumer"
    if any(token in text for token in ("통운", "해운", "항공", "운수", "물류", "로지스", "택배")):
        return "logistics"
    if any(token in text for token in ("에너지", "석유", "가스", "오일", "풍력", "태양광", "태양", "수소", "발전", "전력")):
        return "energy"
    if any(token in text for token in ("텔레콤", "통신", "모바일")):
        return "telecom"
    if any(token in text for token in ("증권", "캐피탈", "투자", "금융")):
        return "securities"
    if any(token in text for token in ("보험", "화재", "생명")):
        return "insurance"
    if any(token in text for token in ("게임", "넷마블", "엔씨", "펄어비스", "크래프톤", "컴투스", "위메이드")):
        return "game"
    if any(token in text for token in ("엔터", "미디어", "스튜디오", "콘텐츠", "뮤직", "방송")):
        return "entertainment"
    if any(token in text for token in ("자동차", "모비스", "오토", "타이어", "모터스", "기아", "차")):
        return "auto"

    if "바이오" in text:
        return "bio"
    if "플랫폼" in text:
        return "platform"
    if "통운" in text or "해운" in text:
        return "logistics"
    if upper.endswith("HOLDINGS") or "홀딩스" in text or "지주" in text:
        return "other"
    return "other"


@lru_cache(maxsize=1)
def _curated_group_by_code() -> dict[str, str]:
    out: dict[str, str] = {}
    for meta in UNIVERSE_KR:
        if meta.code not in out:
            out[meta.code] = meta.group_key or "other"
    return out


@lru_cache(maxsize=1)
def _all_stocks() -> list[dict[str, str]]:
    if not ALL_STOCKS_PATH.is_file():
        return []
    try:
        raw = json.loads(ALL_STOCKS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return []
    if not isinstance(raw, list):
        return []
    out: list[dict[str, str]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        code = str(item.get("code") or "").strip()
        name = str(item.get("name") or "").strip()
        if code and name:
            out.append({"code": code, "name": name})
    return out


@lru_cache(maxsize=1)
def _load_auto_universe(existing_codes_key: tuple[str, ...]) -> list[SymbolMeta]:
    existing_codes = set(existing_codes_key)
    curated_map = _curated_group_by_code()
    generated: list[SymbolMeta] = []
    for item in _all_stocks():
        code = item["code"]
        name = item["name"]
        if code in existing_codes or not _looks_like_common_stock(code, name):
            continue
        group_key = _classify_group(code, name, curated_map)
        generated.append(
            SymbolMeta(
                code=code,
                name=name,
                industry=GROUP_LABELS.get(group_key, GROUP_LABELS["other"]),
                group_key=group_key,
            )
        )
    return generated
