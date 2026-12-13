"""data/ 의 테스트 엑셀을 가구 단위 구조(가구주=대상자, 가구원은 가구주 아래)에 맞춰 다시 만든다.

- 요청(beneficiaries)·자원(resources)·배부(allocations)의 내용은 그대로 두고(테스트 기대값 보존),
  대상자·배부 파일에 '주민등록번호' 열을 채운다(같은 사람은 같은 번호).
- 대상자 명부(roster_test_data.xlsx)를 새로 만든다. 요청 대상자 120명은 대부분 가구주('본인')이고,
  일부는 다른 사람의 가구원(배우자·자녀·부모)이다. 명부를 먼저 가져오면 그 가구원의 요청·배부가 가구주 몫이 된다.
    · 가구원 6명: 가구주도 요청 대상자(같은 가구에서 두 사람이 요청한 경우)
    · 가구원 6명: 가구주는 요청 대상자가 아닌 사람(명부에만 있음)
- 주민등록번호는 모두 지어낸 값이며 마지막 검증 숫자를 일부러 틀리게 만들어 실제 번호와 겹치지 않게 한다.

실행(저장소 루트에서, 여러 번 실행해도 같은 결과):
    backend\\.venv\\Scripts\\python.exe scripts\\make_test_data.py
"""
from __future__ import annotations

import random
import sys
from datetime import date, timedelta
from pathlib import Path

import openpyxl
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
BEN = DATA / "beneficiaries_test_data.xlsx"
ALLOC = DATA / "allocations_test_data.xlsx"
ROSTER = DATA / "roster_test_data.xlsx"
SEED = 20261213

QUALS = {   # 보호구분 → 명부 자격명 후보(가져오면 자격분류·보호구분이 이 값으로 정해진다)
    "기초수급": ["기초생계급여", "기초의료급여", "기초주거급여", "기초생계급여, 기초의료급여", "기초주거급여, 기초교육급여"],
    "차상위": ["차상위계층 확인", "차상위본인부담경감대상자", "차상위장애인", "모자가족", "부자가족", "조손가족"],
    "일반": [""],
}
SURNAMES = list("김이박최정강조윤장임한오서신권황안송류전홍고문양손배백허유남심노하곽성차주우구민나진지엄채원천방공현함변염여추도소석선설마길연위표명기반왕금옥육인맹제모남궁탁국")
GIVEN_M = ["민준", "서준", "도윤", "예준", "시우", "하준", "주원", "지호", "지후", "준우", "현우", "건우", "우진", "선우", "연우",
           "정우", "승현", "준혁", "영수", "영호", "상철", "광수", "성호", "동현", "재훈", "태호", "병철", "종민", "기현", "정훈"]
GIVEN_F = ["서연", "서윤", "지우", "서현", "민서", "하은", "하윤", "윤서", "지민", "채원", "지유", "수아", "다은", "예은", "수빈",
           "영희", "순자", "미숙", "정숙", "경희", "은주", "혜진", "미영", "선희", "옥순", "말순", "현정", "지영", "은영", "명숙"]


def read(path: Path) -> tuple[list[str], list[list]]:
    ws = openpyxl.load_workbook(path).active
    rows = [list(r) for r in ws.iter_rows(values_only=True)]
    return [str(h) for h in rows[0]], [r for r in rows[1:] if any(v not in (None, "") for v in r)]


def write(path: Path, title: str, headers: list[str], rows: list[list]) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = title
    ws.append(headers)
    for r in rows:
        ws.append(r)
    for c in ws[1]:
        c.font = Font(bold=True)
    for i, h in enumerate(headers, 1):
        width = max([len(str(h))] + [len(str(r[i - 1] or "")) for r in rows]) + 4
        ws.column_dimensions[get_column_letter(i)].width = min(40, width)
    ws.freeze_panes = "A2"
    wb.save(path)


def without(headers: list[str], rows: list[list], col: str) -> tuple[list[str], list[list]]:
    """이미 만든 열(재실행)은 빼고 원본 열만 남긴다."""
    if col not in headers:
        return headers, rows
    i = headers.index(col)
    return headers[:i] + headers[i + 1:], [r[:i] + r[i + 1:] for r in rows]


def insert_after(headers: list[str], rows: list[list], after: str, col: str, values: list) -> tuple[list[str], list[list]]:
    i = headers.index(after) + 1
    return headers[:i] + [col] + headers[i:], [r[:i] + [v] + r[i:] for r, v in zip(rows, values)]


class Gen:
    def __init__(self, rnd: random.Random):
        self.rnd = rnd
        self.used_rrn: set[str] = set()
        self.used_names: set[str] = set()

    def rrn(self, birth: date, male: bool) -> str:
        """지어낸 주민등록번호. 7번째 자리는 세기·성별 규칙을 따르고, 마지막 검증 숫자는 일부러 틀리게 한다."""
        g = (1 if male else 2) if birth.year < 2000 else (3 if male else 4)
        while True:
            body = f"{birth:%y%m%d}{g}{self.rnd.randint(0, 99999):05d}"
            weights = [2, 3, 4, 5, 6, 7, 8, 9, 2, 3, 4, 5]
            check = (11 - sum(int(a) * w for a, w in zip(body, weights)) % 11) % 10
            wrong = (check + self.rnd.randint(1, 9)) % 10
            out = f"{body[:6]}-{body[6:]}{wrong}"
            if out not in self.used_rrn:
                self.used_rrn.add(out)
                return out

    def birth(self, lo: int, hi: int) -> date:
        start = date(lo, 1, 1)
        return start + timedelta(days=self.rnd.randint(0, (date(hi, 12, 31) - start).days))

    def name(self, male: bool, surname: str = "") -> str:
        for tries in range(200):
            n = (surname if surname and tries < 100 else self.rnd.choice(SURNAMES)) + self.rnd.choice(GIVEN_M if male else GIVEN_F)
            if n not in self.used_names:
                self.used_names.add(n)
                return n
        raise RuntimeError("겹치지 않는 이름을 만들지 못했습니다")

    def phone(self) -> str:
        return f"010-{self.rnd.randint(2000, 9999)}-{self.rnd.randint(1000, 9999)}"


def main() -> int:
    rnd = random.Random(SEED)
    gen = Gen(rnd)
    bh, brows = without(*read(BEN), "주민등록번호")
    ah, arows = without(*read(ALLOC), "주민등록번호")
    bi = {h: i for i, h in enumerate(bh)}
    ai = {h: i for i, h in enumerate(ah)}

    # 요청 대상자(성명·행정동·보호구분) 목록. 엑셀에 나온 순서대로.
    people: dict[tuple, dict] = {}
    for r in brows:
        key = (r[bi["성명"]], r[bi["행정동"]], r[bi["보호구분"]])
        if key not in people:
            people[key] = {"name": key[0], "district": key[1], "prot": key[2]}
            gen.used_names.add(key[0])
    keys = list(people)

    # 가구원이 될 요청 대상자 고르기: 같은 동·같은 보호구분 가구주에게 붙는 6명 + 명부에만 있는 가구주에게 붙는 6명
    order = keys[:]
    rnd.shuffle(order)
    with_ben_head: dict[tuple, tuple] = {}
    taken: set[tuple] = set()
    for k in order:
        if len(with_ben_head) >= 6:
            break
        if k in taken:
            continue
        head = next((h for h in order if h not in taken and h != k and h[1] == k[1] and h[2] == k[2]), None)
        if head is not None:
            with_ben_head[k] = head
            taken |= {k, head}
    with_new_head = [k for k in order if k not in taken][:6]
    taken |= set(with_new_head)

    # 가구 만들기
    households: list[dict] = []   # {"district","prot","members":[{name,rrn,relation,male,birth}]}
    by_key_house: dict[tuple, dict] = {}

    def member(name: str, male: bool, birth: date, relation: str) -> dict:
        return {"name": name, "male": male, "birth": birth, "relation": relation, "rrn": gen.rrn(birth, male)}

    def relatives(head: dict, n: int) -> list[dict]:
        out: list[dict] = []
        hb = head["birth"]
        options = ["배우자", "자녀", "자녀", "자녀", "부", "모", "손자녀", "형제자매"]
        once: set[str] = set()                         # 배우자·부·모는 한 명씩
        for _ in range(n):
            rel = rnd.choice(options)
            age = 2026 - hb.year
            if rel in once:
                rel = "자녀"
            if rel in ("부", "모") and age > 60:
                rel = "손자녀" if age > 55 else "자녀"
            if rel == "손자녀" and age < 55:
                rel = "자녀"
            if rel == "자녀" and age < 22:
                rel = "형제자매"
            if rel in ("배우자", "부", "모"):
                once.add(rel)
            if rel == "배우자":
                male = not head["male"]
                b = gen.birth(max(1930, hb.year - 4), min(2005, hb.year + 4))
            elif rel == "자녀":
                male = rnd.random() < 0.5
                b = gen.birth(min(2020, hb.year + 22), min(2022, hb.year + 40))
            elif rel == "손자녀":
                male = rnd.random() < 0.5
                b = gen.birth(min(2015, hb.year + 50), min(2023, hb.year + 65))
            elif rel in ("부", "모"):
                male = rel == "부"
                b = gen.birth(hb.year - 32, hb.year - 22)
            else:
                male = rnd.random() < 0.5
                b = gen.birth(hb.year - 6, hb.year + 6)
            same = rel in ("자녀", "손자녀", "형제자매", "부")      # 가구주와 같은 성
            out.append(member(gen.name(male, head["name"][0] if same else ""), male, b, rel))
        return out

    for k in keys:
        if k in with_ben_head or k in with_new_head:
            continue
        male = rnd.random() < 0.45
        head = member(k[0], male, gen.birth(1940, 1992), "본인")
        house = {"district": k[1], "prot": k[2], "members": [head]}
        households.append(house)
        by_key_house[k] = house
    # 요청 대상자가 가구원인 경우(자녀는 2000년대생 → 주민번호 3·4 포함)
    for k, hk in with_ben_head.items():
        house = by_key_house[hk]
        hb = house["members"][0]["birth"]
        rel = rnd.choice(["배우자", "자녀"])
        if rel == "자녀" and hb.year > 1975:
            rel = "배우자"
        male = rnd.random() < 0.5 if rel == "자녀" else not house["members"][0]["male"]
        b = gen.birth(2003, 2008) if rel == "자녀" else gen.birth(hb.year - 4, hb.year + 4)
        house["members"].append(member(k[0], male, b, rel))
    for k in with_new_head:
        hmale = rnd.random() < 0.5
        head = member(gen.name(hmale), hmale, gen.birth(1945, 1975), "본인")
        rel = rnd.choice(["배우자", "자녀", "자녀"])
        male = (not hmale) if rel == "배우자" else rnd.random() < 0.5
        b = gen.birth(head["birth"].year - 4, head["birth"].year + 4) if rel == "배우자" else gen.birth(2003, 2008)
        households.append({"district": k[1], "prot": k[2], "members": [head, member(k[0], male, b, rel)]})
    # 나머지 가구에 가구원 0~3명
    for house in households:
        if len(house["members"]) == 1:
            n = rnd.choices([0, 1, 2, 3], weights=[35, 30, 20, 15])[0]
            house["members"] += relatives(house["members"][0], n)

    # 명부 행
    roster_headers = ["관리행정동", "자격명", "가구원수", "가구주성명", "가구주주민번호", "가구주와의관계", "가구원성명",
                      "가구원주민등록번호", "주소", "의료급여", "장애유형", "장애정도", "전화번호", "모바일번호", "보유자격"]
    roster_rows: list[list] = []
    rrn_by_name_district: dict[tuple[str, str], str] = {}
    for n, house in enumerate(households, 1):
        head = house["members"][0]
        bad = "부자가족" if not head["male"] else "모자가족"     # 한부모 자격은 가구주 성별에 맞춘다
        qual = rnd.choice([q for q in QUALS.get(house["prot"], [""]) if q != bad])
        medical = rnd.choice(["1종", "2종"]) if "기초의료급여" in qual else ""
        addr = f"대전시 서구 {house['district']} {rnd.randint(1, 200)}번지"
        home = f"042-{rnd.randint(200, 999)}-{rnd.randint(1000, 9999)}" if rnd.random() < 0.4 else ""
        for m in house["members"]:
            dis = ("", "")
            if rnd.random() < 0.1:
                dis = (rnd.choice(["지체", "시각", "청각", "뇌병변", "지적", "신장"]), rnd.choice(["심한", "심하지 않은"]))
            held = "한부모" if house["prot"] == "차상위" and m["relation"] == "본인" and "가족" in qual else ""
            roster_rows.append([
                house["district"], qual, len(house["members"]), head["name"], head["rrn"], m["relation"], m["name"],
                m["rrn"], addr, medical, dis[0], dis[1], home, gen.phone() if m["birth"].year < 2012 else "", held,
            ])
            rrn_by_name_district[(m["name"], house["district"])] = m["rrn"]

    rrn_of = {k: rrn_by_name_district[(k[0], k[1])] for k in keys}
    ben_rrn = [rrn_of[(r[bi["성명"]], r[bi["행정동"]], r[bi["보호구분"]])] for r in brows]
    alloc_rrn = [rrn_of.get((r[ai["성명"]], r[ai["행정동"]], r[ai["보호구분"]]), "") for r in arows]
    if not all(alloc_rrn):
        print("배부 파일에 요청 대상자가 아닌 사람이 있습니다", file=sys.stderr)
        return 1

    write(BEN, "Beneficiaries", *insert_after(bh, brows, "성명", "주민등록번호", ben_rrn))
    write(ALLOC, "Allocations", *insert_after(ah, arows, "성명", "주민등록번호", alloc_rrn))
    write(ROSTER, "대상자명부", roster_headers, roster_rows)
    print(f"명부 {len(households)}가구 {len(roster_rows)}명 · 요청 대상자 {len(keys)}명 중 가구원 "
          f"{len(with_ben_head) + len(with_new_head)}명 · 요청 {len(brows)}건 · 배부 {len(arows)}건")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
