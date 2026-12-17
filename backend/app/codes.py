"""유형/세부분류 코드표 (legacy/sharing_happiness.html 의 CODES 를 그대로 이관)와 키워드 사전."""
from __future__ import annotations

import re
from datetime import date

TYPES: dict[str, str] = {
    "MF": "식사식품지원",
    "HS": "주거관련지원",
    "CS": "현금상품권지원",
    "ES": "생필품지원",
    "MD": "의료관련지원",
    "OS": "기타서비스지원",
}

TYPE_SHORTS: dict[str, str] = {
    "MF": "식품", "HS": "주거", "CS": "현금", "ES": "생필품", "MD": "의료", "OS": "기타",
}

# 자원 카드 표시 색(사용자 선택). 실제 색값은 화면(CSS)이 정하고 여기서는 허용 키만 검증한다. 빈 값은 기본색.
RESOURCE_COLORS = ("sage", "clay", "amber", "sky", "indigo", "plum", "rose", "slate")


def valid_color(v: str | None) -> bool:
    return not v or v in RESOURCE_COLORS


# 유형별 아이콘 식별자(lucide 아이콘 이름). 화면은 이 값 대신 유형 코드로 아이콘을 고르며, 이모지는 쓰지 않는다.
TYPE_ICONS = {"MF": "utensils", "HS": "house", "CS": "wallet", "ES": "shopping-basket", "MD": "stethoscope", "OS": "shapes"}
ALLOWED_TYPE_ICONS = (
    "utensils", "house", "wallet", "shopping-basket", "stethoscope", "shapes",
    "book-open", "heart-handshake", "gift", "car", "shirt", "wrench", "briefcase", "package", "baby",
)

CATEGORIES: dict[str, list[str]] = {
    "MF": ["MF_RICE", "MF_RAMEN", "MF_KIMCHI", "MF_GROCERY", "MF_FOODMARKET", "MF_ETC"],
    "HS": ["HS_REPAIR", "HS_WALLPAPER", "HS_FLOOR", "HS_FUEL", "HS_ETC"],
    "CS": ["CS_DONATION", "CS_LIVING", "CS_VOUCHER", "CS_SCHOLAR", "CS_ETC"],
    "ES": ["ES_APPLIANCE", "ES_MEDICAL", "ES_BEDDING", "ES_STATIONERY", "ES_ETC"],
    "MD": ["MD_BILL", "MD_CHECKUP", "MD_SUPPLY", "MD_ETC"],
    "OS": ["OS_CULTURE", "OS_HOUSEWORK", "OS_JOB", "OS_ETC"],
}

ALL_CATEGORIES: list[str] = [c for cs in CATEGORIES.values() for c in cs]

# 한글 라벨 (임베딩 텍스트·화면 표시용)
CATEGORY_LABELS: dict[str, str] = {
    "MF_RICE": "쌀·곡류", "MF_RAMEN": "라면·즉석식품", "MF_KIMCHI": "김치·반찬",
    "MF_GROCERY": "부식·식료품", "MF_FOODMARKET": "푸드마켓 이용", "MF_ETC": "기타 식품",
    "HS_REPAIR": "집수리", "HS_WALLPAPER": "도배", "HS_FLOOR": "장판·바닥",
    "HS_FUEL": "난방·연료", "HS_ETC": "기타 주거",
    "CS_DONATION": "후원금", "CS_LIVING": "생계비", "CS_VOUCHER": "상품권",
    "CS_SCHOLAR": "장학금", "CS_ETC": "기타 현금",
    "ES_APPLIANCE": "가전제품", "ES_MEDICAL": "의료·위생용품", "ES_BEDDING": "침구류",
    "ES_STATIONERY": "학용품", "ES_ETC": "기타 생필품",
    "MD_BILL": "의료비", "MD_CHECKUP": "건강검진", "MD_SUPPLY": "의료용품", "MD_ETC": "기타 의료",
    "OS_CULTURE": "문화·여가", "OS_HOUSEWORK": "가사·돌봄", "OS_JOB": "일자리", "OS_ETC": "기타 서비스",
}

PROTECTION_CLASSES = ["기초수급", "차상위", "일반"]
PROTECTION_WEIGHT = {"기초수급": 1.0, "차상위": 0.6, "일반": 0.3}

GENDERS = ("남", "여")
_GENDER_ALIASES = {
    "남": "남", "남자": "남", "남성": "남", "M": "남", "MALE": "남",
    "여": "여", "여자": "여", "여성": "여", "F": "여", "FEMALE": "여",
}
_RRN_RE = re.compile(r"^(\d{2})(\d{2})(\d{2})-?([0-9])(?:[\d*]{6})?$")


def normalize_gender(value) -> str:
    """'남'/'남자'/'남성'/'M' → '남', '여'/'여자'/'여성'/'F' → '여'. 알 수 없거나 비어 있으면 ''."""
    if value is None:
        return ""
    raw = str(value).strip()
    if not raw:
        return ""
    return _GENDER_ALIASES.get(raw.upper(), "")


def parse_rrn(value) -> tuple[date | None, str]:
    """한국 주민등록번호(예: 540315-1042817, 030821-4******)에서 (생년월일, 성별) 추출.

    뒷자리 첫 숫자 규칙:
    - 1, 3, 5, 7, 9 → 남 / 2, 4, 6, 8, 0 → 여
    - 1, 2, 5, 6 → 1900년대 / 3, 4, 7, 8 → 2000년대 / 9, 0 → 1800년대
    """
    if value is None:
        return None, ""
    raw = str(value).strip().replace(" ", "")
    if not raw:
        return None, ""
    m = _RRN_RE.match(raw)
    if not m:
        return None, ""
    yy, mm, dd, g = int(m[1]), int(m[2]), int(m[3]), m[4]
    gender = "남" if g in ("1", "3", "5", "7", "9") else "여"
    century = 1900 if g in ("1", "2", "5", "6") else (2000 if g in ("3", "4", "7", "8") else 1800)
    year = century + yy
    bd: date | None = None
    try:
        cand = date(year, mm, dd)
        if 1900 <= cand.year and cand <= date.today():
            bd = cand
    except ValueError:
        bd = None
    return bd, gender


def normalize_rrn(value) -> str:
    """주민등록번호를 'YYMMDD-NNNNNNN' 으로 정규화. 13자리가 아니거나 마스킹(*)된 값이면 ''.

    엑셀이 숫자로 저장해 앞자리 0 이 사라진 경우(예: 0308214123456 → 308214123456)도 복원한다.
    """
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    raw = str(value).strip()
    if isinstance(value, int):
        raw = raw.zfill(13)
    digits = re.sub(r"[\s-]", "", raw)
    if not re.fullmatch(r"\d{13}", digits):
        return ""
    return f"{digits[:6]}-{digits[6:]}"


def mask_rrn(value) -> str:
    """화면·로그용 마스킹: 900101-1234567 → 900101-1******. 형식이 다르면 앞 6자리 외 모두 가린다."""
    if not value:
        return ""
    raw = str(value).strip()
    norm = normalize_rrn(raw)
    if norm:
        return norm[:8] + "*" * 6
    return raw[:6] + "*" * max(0, len(raw) - 6) if len(raw) > 6 else "*" * len(raw)


# ---------------- 대상자 명부 코드값 ----------------
# 자격분류(상위) → 자격명
QUALIFICATIONS: dict[str, list[str]] = {
    "수급자": ["기초생계급여", "기초의료급여", "기초주거급여", "기초교육급여"],
    "차상위": ["모자가족", "부자가족", "조손가족", "차상위장애인", "차상위본인부담경감대상자", "차상위계층 확인"],
}
# 자격분류 → 기본 보호구분(카탈로그 기본값)
QUALIFICATION_PROTECTION = {"수급자": "기초수급", "차상위": "차상위"}
# 장애인복지법 시행령 별표1의 법정 장애유형(15종)
DISABILITY_TYPES = [
    "지체장애", "뇌병변장애", "시각장애", "청각장애", "언어장애", "지적장애", "자폐성장애", "정신장애",
    "신장장애", "심장장애", "호흡기장애", "간장애", "안면장애", "장루·요루장애", "뇌전증장애",
]
DISABILITY_GRADES = ["심한장애", "심하지 않은 장애"]
MEDICAL_AID_TYPES = ["1종", "2종"]


def _squash(v) -> str:
    return re.sub(r"\s+", "", str(v or ""))


def qualification_class(name, qualifications: dict[str, list[str]] | None = None) -> str:
    """자격명 → 자격분류(수급자/차상위). 모르면 ''."""
    table = qualifications if qualifications is not None else QUALIFICATIONS
    n = _squash(name)
    for cls, names in table.items():
        if any(_squash(x) == n for x in names):
            return cls
    return ""


def normalize_qualification(value, qualifications: dict[str, list[str]] | None = None) -> str:
    """공백 차이를 무시하고 표준 자격명으로 맞춘다. 목록에 없으면 원래 값(공백 정리)."""
    table = qualifications if qualifications is not None else QUALIFICATIONS
    raw = str(value or "").strip()
    n = _squash(raw)
    for names in table.values():
        for x in names:
            if _squash(x) == n:
                return x
    return raw


ALL_QUALIFICATIONS: list[str] = [q for qs in QUALIFICATIONS.values() for q in qs]
# 자격분류 우선순위: 앞에 있을수록 높다(수급자 > 차상위). 둘 다 가지면 높은 쪽으로 정한다.
QUALIFICATION_CLASS_ORDER = list(QUALIFICATIONS)
# 한 칸에 여러 자격명을 적을 때 쓰는 구분자: 쉼표·슬래시·가운뎃점·세미콜론·줄바꿈
_QUAL_SPLIT_RE = re.compile(r"[,，/／·ㆍ・;；\r\n]+")


def split_qualifications(value, qualifications: dict[str, list[str]] | None = None) -> list[str]:
    """'기초생계급여, 모자가족' / '기초생계급여/기초의료급여' / 줄바꿈 등 → 정규화된 자격명 목록(순서 유지, 중복 제거)."""
    if value is None:
        return []
    items = value if isinstance(value, (list, tuple)) else _QUAL_SPLIT_RE.split(str(value))
    out: list[str] = []
    for it in items:
        q = normalize_qualification(it, qualifications)
        if q and q not in out:
            out.append(q)
    return out


def canonical_qualifications(items, qualifications: dict[str, list[str]] | None = None) -> list[str]:
    """중복을 없애고 코드표 순서(수급자 → 차상위, 목록 밖 값은 맨 뒤 입력 순)로 정렬한다. 비교·저장용."""
    table = qualifications if qualifications is not None else QUALIFICATIONS
    all_quals = [q for qs in table.values() for q in qs]
    uniq = split_qualifications(list(items or []), table)
    known = [q for q in all_quals if q in uniq]
    known_set = set(known)
    return known + [q for q in uniq if q not in known_set]


def classify_qualifications(items, qualifications: dict[str, list[str]] | None = None) -> str:
    """자격명 목록 → 자격분류. 수급자 항목이 하나라도 있으면 수급자, 아니면 차상위, 둘 다 없으면 ''."""
    table = qualifications if qualifications is not None else QUALIFICATIONS
    order = list(table)
    classes = {qualification_class(q, table) for q in items or []}
    return next((c for c in order if c in classes), "")


def join_qualifications(items) -> str:
    return ", ".join(items or [])


def normalize_disability_type(value, disability_types: list[str] | None = None) -> str:
    """'지체' / '지체장애' / '장루요루' → 표준 장애유형. 목록에 없으면 원래 값."""
    types = disability_types if disability_types is not None else DISABILITY_TYPES
    raw = str(value or "").strip()
    n = _squash(raw).replace("·", "").replace("/", "").replace("ㆍ", "")
    if not n:
        return ""
    for t in types:
        key = _squash(t).replace("·", "")
        if n in (key, key.removesuffix("장애")):
            return t
    return raw


def normalize_disability_grade(value, disability_grades: list[str] | None = None) -> str:
    """'심한' / '심하지않은장애' / 구 등급(1~3급 → 심한장애, 4~6급 → 심하지 않은 장애) 정규화."""
    grades = disability_grades if disability_grades is not None else DISABILITY_GRADES
    raw = str(value or "").strip()
    n = _squash(raw)
    if not n:
        return ""
    for g in grades:
        if n == _squash(g):
            return g
    if n.startswith("심하지않") and "심하지 않은 장애" in grades:
        return "심하지 않은 장애"
    if n.startswith("심한") and "심한장애" in grades:
        return "심한장애"
    m = re.fullmatch(r"([1-6])(급)?", n)
    if m:
        target = "심한장애" if int(m[1]) <= 3 else "심하지 않은 장애"
        if target in grades:
            return target
    return raw


_MEDICAL_AID_RE = re.compile(r"(?:(?:기초)?의료(?:급여)?|제)?\(?([12])종?\)?")


def normalize_medical_aid(value) -> str:
    """'의료급여1종' / '의료급여 2종' / '1' / '제1종' → '1종'|'2종'. 비어있거나 없음 표기는 ''."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    raw = str(value).strip()
    n = _squash(raw)
    if not n or n in ("없음", "해당없음", "미해당", "비대상", "-"):
        return ""
    m = _MEDICAL_AID_RE.fullmatch(n)
    if m:
        return f"{m[1]}종"
    return raw


VULNERABILITY_TAGS = ["독거", "고령", "장애", "아동", "한부모", "질병", "실직", "긴급위기"]

_TYPE_ALIASES = {
    "식사식품지원": "MF", "식사식품": "MF", "식품": "MF", "식사": "MF",
    "주거관련지원": "HS", "주거": "HS",
    "현금상품권지원": "CS", "현금/상품권": "CS", "현금": "CS", "상품권": "CS",
    "생필품지원": "ES", "생필품": "ES",
    "의료관련지원": "MD", "의료": "MD",
    "기타서비스지원": "OS", "기타서비스": "OS",
}


def normalize_type(value) -> str:
    """'식사식품지원' / 'MF' / '식사식품' 등을 유형 코드로 변환. 알 수 없으면 ''."""
    if value is None:
        return ""
    raw = str(value).strip()
    if not raw:
        return ""
    if raw.upper() in TYPES:
        return raw.upper()
    return _TYPE_ALIASES.get(raw, "")


def type_of_category(category: str | None) -> str:
    return category.split("_", 1)[0] if category and "_" in category else ""


# 규칙 폴백 분류용 키워드 사전: 세부분류 -> 키워드
CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "MF_RICE": ["쌀", "백미", "현미", "잡곡", "곡류", "밥"],
    "MF_RAMEN": ["라면", "즉석", "컵밥", "레토르트", "통조림"],
    "MF_KIMCHI": ["김치", "반찬", "장아찌", "젓갈"],
    "MF_GROCERY": ["부식", "식료품", "채소", "과일", "고기", "계란", "달걀", "식재료", "먹거리", "식품꾸러미"],
    "MF_FOODMARKET": ["푸드마켓", "푸드뱅크", "식품이용권"],
    "HS_REPAIR": ["집수리", "수리", "보수", "누수", "지붕", "창문", "보일러수리"],
    "HS_WALLPAPER": ["도배", "벽지"],
    "HS_FLOOR": ["장판", "바닥", "마루"],
    "HS_FUEL": ["난방", "연탄", "기름", "가스", "도시가스", "연료", "보일러"],
    "CS_DONATION": ["후원금", "기부금", "성금"],
    "CS_LIVING": ["생계비", "생활비", "긴급생계"],
    "CS_VOUCHER": ["상품권", "바우처", "쿠폰"],
    "CS_SCHOLAR": ["장학금", "학비", "등록금", "교육비"],
    "ES_APPLIANCE": ["가전", "냉장고", "세탁기", "밥솥", "선풍기", "전기장판", "에어컨", "텔레비전", "tv"],
    "ES_MEDICAL": ["위생용품", "기저귀", "마스크", "생리대", "세제"],
    "ES_BEDDING": ["침구", "이불", "베개", "담요", "매트리스"],
    "ES_STATIONERY": ["학용품", "문구", "교복", "책가방", "가방"],
    "MD_BILL": ["병원비", "의료비", "치료비", "수술비", "입원비", "약값", "진료비"],
    "MD_CHECKUP": ["건강검진", "검진", "검사"],
    "MD_SUPPLY": ["의료용품", "보청기", "휠체어", "지팡이", "안경", "의료기기", "보조기"],
    "OS_CULTURE": ["문화", "여가", "공연", "관람", "여행", "체험"],
    "OS_HOUSEWORK": ["가사", "돌봄", "청소", "간병", "도우미", "반찬배달", "방문"],
    "OS_JOB": ["일자리", "취업", "구직", "직업", "알바", "근로"],
}

URGENT_KEYWORDS = ["긴급", "위기", "당장", "독촉", "단전", "단수", "퇴거", "쫓겨", "굶", "끼니", "응급", "수술", "입원", "중단"]
TAG_KEYWORDS: dict[str, list[str]] = {
    "독거": ["독거", "혼자 사", "혼자사", "홀로"],
    "고령": ["고령", "노인", "어르신", "80대", "70대", "90대", "할머니", "할아버지"],
    "장애": ["장애", "휠체어", "거동불편", "거동 불편"],
    "아동": ["아동", "아이", "초등", "유치원", "학생"],
    "한부모": ["한부모", "편부", "편모", "조손"],
    "질병": ["암", "투병", "만성", "질환", "치료 중", "질병"],
    "실직": ["실직", "실업", "해고", "무직", "폐업"],
    "긴급위기": ["긴급", "위기", "단전", "단수", "퇴거", "굶"],
}
