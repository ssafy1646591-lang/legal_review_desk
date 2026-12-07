"""여러 가지 실무 사례를 가상 문서로 만들기.   python scripts/make_cases.py

정상 서류만 있으면 검토 도구를 시험할 수 없다. 실제로 반려·보완이 나오는 경우를 사례별로 만든다.
(명의인 불일치, 계좌번호 오기재, 날짜 오기재, 판사 직인 흐림, 압수 장소 오기재·구주소·별지 누락,
 동의서 필수 문구 누락, 영장 범위 밖 자료 요구, 법원 사실조회 등)

- 사례 하나를 '구조화된 값'으로 한 번만 적고, 그 값으로 ① 글자 본문(.txt) ② 스캔본 이미지를 함께 만든다.
  그래서 본문과 스캔본 내용이 어긋나지 않는다.
- 결과: data/samples_cases/*.txt, data/samples_cases/expected.json, data/scans/SC*.png·pdf
- 사람·기관·계좌·사건번호는 모두 가상이다. 은행은 '가상은행'(data/bank/bank.json)이다.
- 영장 양식은 공개 보도에 실린 금융계좌추적용 영장 갑지의 '칸 구성'만 참고해 다시 그렸다.
"""
import json
import random
import sys
from pathlib import Path

from PIL import Image, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_scans import H, M, OUT as SCAN_DIR, W, Page, font, request_form  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "samples_cases"
NOTE = "※ 포트폴리오용 가상 문서입니다. 실제 인물·기관·사건과 관계없습니다."
BANK_PLACE = "가상은행 본점 (서울특별시 중구 가상대로 100)"


# ───────────────────────── 문서 조각 (글자 본문) ─────────────────────────

def request_text(r: dict) -> str:
    """금융거래정보 제공요구서 (금융실명법 제4조 제2항의 기재 항목)."""
    lines = ["금융거래정보 제공요구서", "수신: 가상은행 금융거래정보 제공 담당부서",
             f"작성일: {r['date']}", f"요구기관: {r['agency']}",
             f"1. 명의인 인적사항: {r['holder']} ({r['id']})",
             f"2. 요구 대상 거래기간: {r['period']}",
             f"3. 요구의 법적 근거: {r.get('basis', '')}".rstrip(),
             f"4. 사용 목적: {r['purpose']}",
             f"5. 요구하는 거래정보등의 내용: {r['info']}"]
    if r.get("accounts"):
        lines.append(f"6. 대상 계좌: 가상은행 {', '.join(r['accounts'])}")
    lines.append(f"담당자: {r['officer']} / 책임자: {r['supervisor']}")
    return "\n".join(lines)


def warrant_text(w: dict) -> str:
    """압수·수색·검증 영장 [금융계좌추적용] 갑지 — 칸 순서대로."""
    seal = {"확인": "판사 ○○○ (서명날인)",
            "흐림": "판사 ○○○ (서명날인)\n※ 접수 메모: 스캔본의 판사 서명날인 부분이 흐려 알아볼 수 없음"}[w.get("seal", "확인")]
    place = "별지 기재와 같다" if w.get("place") == "별지" else w["place"]
    return "\n".join([
        "[첨부] 압수·수색·검증 영장 [금융계좌추적용] 사본",
        f"법원: {w['court']} / 영장번호: {w['no']} / 죄명: {w['crime']}",
        f"피의자: 성명 {w['name']} / 직업 {w.get('job', '회사원')} / 주민등록번호 {w['id']} / 주거 {w.get('addr', '서울특별시 ○○구 ○○로 00')}",
        f"청구한 검사: 검사 ○○○ / 변호인: 없음",
        f"압수·수색·검증을 요하는 사유: 별지 기재와 같다 / 유효기간: {w['valid']}까지",
        "대상 계좌",
        f"  계좌명의인: ■ 피의자 본인  □ 제3자",
        f"  개설은행·계좌번호: {w.get('bank_accounts', '가상은행 ' + ', '.join(w.get('accounts', [])))}",
        f"  거래기간: {w['period']}",
        f"  법적근거: 형사소송법 제215조, 금융실명거래및비밀보장에관한법률 제4조 제1항",
        f"  사용목적: 위 사건 범죄 수사를 위하여",
        f"  거래정보등의 내용: {w['scope']}",
        f"압수·수색·검증할 장소, 물건 등: {place}",
        "일부기각의 취지: □ 대상계좌 □ 물건 □ 장소 □ 기타",
        "위 사건의 범죄수사에 필요하므로, 위와 같이 압수, 수색, 검증을 한다.",
        "유효기간을 경과하면 집행에 착수하지 못하며, 영장을 반환하여야 한다.",
        f"발부일: {w['issued']}",
        seal,
    ])


def attachment_text(rows: list[str]) -> str:
    return "\n".join(["[별지] 압수·수색·검증할 장소 및 물건"] + [f"{i}. {r}" for i, r in enumerate(rows, 1)])


def consent_text(c: dict) -> str:
    """금융거래정보 제공 동의서 (금융실명법 시행령 제8조 제1항 각 호). 빠진 항목은 줄째 없다."""
    lines = ["[첨부] 금융거래정보 제공 동의서", f"명의인: {c['holder']} ({c['id']})"]
    for key, label in [("recipient", "제공받을 자"), ("provider", "제공할 금융회사"),
                       ("scope", "제공할 거래정보등의 내용 및 범위"), ("purpose", "제공 목적"),
                       ("valid", "동의서 유효기간")]:
        if c.get(key):
            lines.append(f"{label}: {c[key]}" + ("까지" if key == "valid" else ""))
    if c.get("notice", True):
        lines.append("본인은 위 거래정보등의 제공에 대한 동의를 거부할 권리가 있으며, 동의를 거부하는 경우 "
                     f"{c.get('disadvantage', '관련 업무 처리가 지연되거나 제한될 수 있음')}을 안내받았습니다.")
    lines.append(f"작성일: {c['date']}")
    lines.append(f"동의인: {c['holder']} (자필서명)" if c.get("signed", True) else "동의인 서명란: (비어 있음)")
    return "\n".join(lines)


def letter_text(l: dict) -> str:
    return "\n".join([l["org"], l["title"], ""] + l["body"] + ["", l["date"], l["footer"]])


# ───────────────────────── 문서 조각 (스캔본 그림) ─────────────────────────

X0, X3 = M, W - M
GX = X0 + 64          # 묶음 칸(피의자·대상 계좌) 너비
L1 = X0 + 250         # 항목 이름 칸 끝


def _lines(p, text, width, f):
    out, line = [], ""
    for ch in str(text):
        if p.d.textlength(line + ch, font=f) > width - 24:
            out.append(line)
            line = ""
        line += ch
    return out + [line]


def grid_row(p, cells, size=20):
    """cells = [(x0, x1, 글자, 이름칸인가)] 한 줄을 그린다. 칸 높이는 가장 긴 칸에 맞춘다."""
    f, fb = font(size), font(size, True)
    wrapped = [_lines(p, t, x1 - x0, fb if lab else f) for x0, x1, t, lab in cells]
    h = max(len(w) for w in wrapped) * (size + 9) + 18
    for (x0, x1, _, lab), ls in zip(cells, wrapped):
        p.d.rectangle([x0, p.y, x1, p.y + h], fill=(240, 240, 240) if lab else "white", outline="black", width=1)
        for i, ln in enumerate(ls):
            p.d.text((x0 + 10, p.y + 10 + i * (size + 9)), ln, font=fb if lab else f, fill="black")
    p.y += h


def grid_group(p, label, rows):
    """왼쪽에 세로로 '피의자', '대상 계좌' 같은 묶음 이름이 붙는 칸들."""
    top = p.y
    for r in rows:
        grid_row(p, r)
    p.d.rectangle([X0, top, GX, p.y], fill=(240, 240, 240), outline="black", width=1)
    f = font(20, True)
    y = (top + p.y) / 2 - len(label) * 13
    for ch in label:
        p.d.text((X0 + 22, y), ch, font=f, fill="black")
        y += 26


def kv(label, value, x_label=X0):
    return [(x_label, L1, label, True), (L1, X3, value, False)]


def kv2(l1, v1, l2, v2, x_label=X0):
    mid, mid2 = 640, 790
    return [(x_label, L1, l1, True), (L1, mid, v1, False), (mid, mid2, l2, True), (mid2, X3, v2, False)]


def blur_box(p, box, radius=7, fade=0.55):
    """도장 자리를 흐리게 (스캔이 번진 것처럼)."""
    region = p.img.crop(box).filter(ImageFilter.GaussianBlur(radius))
    region = Image.blend(region, Image.new("RGB", region.size, "white"), fade)
    p.img.paste(region, box[:2])


def warrant_page(w: dict) -> Page:
    """영장 갑지. 공개 보도의 갑지 칸 구성을 따랐다 (배치·크기는 다를 수 있음)."""
    p = Page()
    p.d.rectangle([X3 - 120, M - 40, X3, M + 6], outline="black", width=2)
    p.d.text((X3 - 92, M - 34), "사  본", font=font(24, True), fill="black")
    p.y += 10
    p.text("압 수 수 색 검 증 영 장", size=42, bold=True, center=True, gap=14)
    f = font(21)
    p.d.text((X0, p.y), "[금융계좌추적용]", font=f, fill="black")
    p.d.text((X3 - p.d.textlength(w["court"], font=f), p.y), w["court"], font=f, fill="black")
    p.y += 40
    top = p.y
    grid_row(p, kv2("영 장 번 호", w["no"], "죄  명", w["crime"]))
    grid_group(p, "피의자", [kv2("성  명", w["name"], "직  업", w.get("job", "회사원"), GX),
                            kv("주민등록번호", w["id"], GX), kv("주  거", w.get("addr", "서울특별시 ○○구 ○○로 00"), GX)])
    grid_row(p, kv2("청구한 검사", "검사 ○○○", "변 호 인", "없음"))
    grid_row(p, kv2("압수·수색·검증을 요하는 사유", "별지 기재와 같다", "유효기간", f"{w['valid']}까지"))
    grid_group(p, "대상계좌", [
        kv("계좌명의인", "■ 피의자 본인   □ 제3자(인적사항은 별지와 같음)", GX),
        kv("개설은행·계좌번호", w.get("bank_accounts", "가상은행 " + ", ".join(w.get("accounts", []))), GX),
        kv("거래기간", w["period"], GX),
        kv("법적근거", "형사소송법 제215조, 금융실명거래및비밀보장에관한법률 제4조 제1항", GX),
        kv("사용목적", "위 사건 범죄 수사를 위하여", GX),
        kv("거래정보등의 내용", w["scope"], GX)])
    grid_row(p, kv("압수·수색·검증할 장소, 물건 등", "별지 기재와 같다" if w.get("place") == "별지" else w["place"]))
    grid_row(p, kv("일부기각의 취지", "□ 대상계좌   □ 물건   □ 장소   □ 기타"))
    p.d.rectangle([X0, top, X3, p.y], outline="black", width=3)
    p.y += 24
    p.text("위 사건의 범죄수사에 필요하므로, 위와 같이 압수, 수색, 검증을 한다.", size=22, center=True, gap=8)
    p.text("유효기간을 경과하면 집행에 착수하지 못하며, 영장을 반환하여야 한다.", size=22, center=True, gap=30)
    p.text(w["issued"], size=24, center=True, gap=30)
    p.text("판사   ○ ○ ○", size=30, bold=True, center=True)
    sx, sy = W / 2 + 120, p.y - 84
    p.seal("판사", sx, sy)
    if w.get("seal") == "흐림":
        p.d.text((W / 2 - 60, sy - 4), "판사   ○ ○ ○", font=font(30, True), fill="black")
        blur_box(p, (int(W / 2 - 140), int(sy - 20), int(sx + 120), int(sy + 110)))
    return p


def attachment_page(rows: list[str]) -> Page:
    p = Page()
    p.y += 30
    p.text("[별 지]", size=30, bold=True, center=True, gap=10)
    p.text("압수·수색·검증할 장소 및 물건", size=28, bold=True, center=True, gap=40)
    p.table([(f"{i}", r) for i, r in enumerate(rows, 1)], label_w=80, size=22)
    return p


def consent_page(c: dict) -> Page:
    """금융거래정보 제공 동의서 (시행령 제8조 제1항 각 호의 기재 항목)."""
    p = Page()
    p.y += 20
    p.text("금융거래정보 제공 동의서", size=42, bold=True, center=True, gap=40)
    rows = [("명 의 인", f"{c['holder']}  ({c['id']})")]
    for key, label in [("recipient", "제공받을 자"), ("provider", "제공할 금융회사"),
                       ("scope", "제공할 거래정보등의 내용 및 범위"), ("purpose", "제공 목적"), ("valid", "유효기간")]:
        rows.append((label, (c[key] + ("까지" if key == "valid" else "")) if c.get(key) else ""))
    p.table(rows, label_w=330, size=22)
    if c.get("notice", True):
        p.wrap("※ 본인은 위 거래정보등의 제공에 대한 동의를 거부할 권리가 있으며, 동의를 거부하는 경우 "
               f"{c.get('disadvantage', '관련 업무 처리가 지연되거나 제한될 수 있음')}을 안내받았습니다.", size=22)
    p.y += 20
    p.wrap("「금융실명거래 및 비밀보장에 관한 법률」 제4조 제1항에 따라 위와 같이 거래정보등의 제공에 동의합니다.", size=22)
    p.y += 40
    p.text(c["date"], size=26, center=True, gap=50)
    label = f"동 의 인   {c['holder']}"
    p.text(label + "   (서명)", size=30, bold=True, center=True)
    if c.get("signed", True):     # 누가 봐도 그림인 가상 서명 (실제 필체 아님)
        rng, x, y = random.Random(c["holder"]), W / 2 + 200, p.y - 30
        pts = [(x + i * 18, y + rng.uniform(-14, 14)) for i in range(9)]
        p.d.line(pts, fill=(30, 30, 120), width=4)
    return p


def letter_page(l: dict, seal_label: str) -> Page:
    p = Page()
    p.text(l["org"], size=38, bold=True, center=True, gap=16)
    p.rule(3)
    p.text(l["title"], size=34, bold=True, center=True, gap=30)
    for s in l["body"]:
        p.wrap(s, size=23)
        p.y += 6
    p.y += 50
    p.text(l["date"], size=26, center=True, gap=40)
    p.text(l["footer"], size=28, bold=True, center=True)
    p.seal(seal_label, W / 2 + 200, p.y - 80)
    return p


def request_page(r: dict) -> Page:
    rows = [("명의인 인적사항", f"{r['holder']}  ({r['id']})"), ("요구 대상 거래기간", r["period"]),
            ("요구의 법적 근거", r.get("basis", "")), ("사용 목적", r["purpose"]),
            ("요구하는 거래정보등의 내용", r["info"])]
    if r.get("accounts"):
        rows.append(("대상 계좌", "가상은행 " + ", ".join(r["accounts"])))
    rows += [("담당자", r["officer"]), ("책임자", r["supervisor"])]
    first = r["agency"].split()[0]
    head = r.get("head") or (first + "장" if first.endswith(("서", "청")) else first + " 대표이사")
    return request_form(r["agency"], r.get("doc_no", "가상-2026-0000"), r["date"], rows, head, "기관장")


# ───────────────────────── 사례 ─────────────────────────

POLICE = dict(agency="○○경찰서 수사과", officer="수사과 경위 이담당", supervisor="수사과장 경감 박책임",
              basis="형사소송법 제215조, 금융실명거래 및 비밀보장에 관한 법률 제4조 제1항 제1호",
              purpose="사기 피의사건 수사")
WARRANT = dict(court="서울○○지방법원", crime="사기", issued="2026. 11. 24.", valid="2026. 12. 8.",
               period="2026. 3. 1. ~ 2026. 8. 31.", place=BANK_PLACE,
               scope="위 계좌의 입출금 거래내역 및 거래 상대방 계좌·명의인 정보")
TX = "위 계좌의 입출금 거래내역 및 상대 계좌 정보"


def warrant_case(holder, rid, acct, *, req=None, war=None):
    """경찰 요구서 + 영장 사본. req·war 로 사례마다 다른 칸만 바꾼다."""
    r = dict(POLICE, date="2026. 11. 26.", holder=holder, id=rid, period="2026. 3. 1. ~ 2026. 8. 31.",
             info=TX, accounts=[acct])
    w = dict(WARRANT, no="2026-" + acct[-4:], name=holder, id=rid, accounts=[acct])
    r.update(req or {})
    w.update(war or {})
    return r, w


def consent_case(holder, rid, acct, agency, *, req=None, con=None, officer="보상팀 대리 장담당",
                 supervisor="보상팀장 정책임", basis="명의인 서면 동의 (금융실명법 제4조 제1항 본문)"):
    r = dict(agency=agency, date="2026. 11. 27.", holder=holder, id=rid, period="2026. 1. 1. ~ 2026. 10. 31.",
             basis=basis, purpose="보험금 지급 심사", info="보험금 입금 계좌의 입출금 거래내역",
             accounts=[acct], officer=officer, supervisor=supervisor)
    c = dict(holder=holder, id=rid, recipient=agency.split(" ")[0] if "경찰서" in agency else agency,
             provider="가상은행", scope="2026. 1. 1. ~ 2026. 10. 31. 가상은행 계좌의 입출금 거래내역",
             purpose="보험금 지급 심사", valid="2026. 12. 31.", date="2026. 11. 20.",
             disadvantage="보험금 지급 심사가 지연될 수 있음")
    r.update(req or {})
    c.update(con or {})
    return r, c


def build():
    """(사례 이름, 접수 경로, 정답, 글자 조각들, 스캔 쪽들 또는 None, 메모)"""
    cases = []

    def add(name, channel, verdict, basis, parts, pages=None, missing=(), memo=""):
        cases.append((name, channel, {"verdict": verdict, "basis": basis, "missing": list(missing)}, parts, pages, memo))

    # ── 영장 (제4조 제1항 제1호) ──
    r, w = warrant_case("배정상", "880512-1******", "110-733-889901")
    add("C01_영장_정상_계좌특정", "스캔 문서", "형식 요건 충족", "1호",
        [request_text(r), warrant_text(w)], [request_page(r), warrant_page(w)], memo="갑지 양식 정상 서류")

    r, w = warrant_case("정다운", "910304-2******", "110-305-118842", war={"name": "정다은"})
    add("C02_명의인불일치_요구서와영장", "전자영장 포털", "보완 요청", "1호", [request_text(r), warrant_text(w)],
        memo="요구서는 정다운, 영장은 정다은")

    r, w = warrant_case("오계좌", "850707-1******", "110-305-220917", req={"accounts": ["110-305-229017"]})
    add("C03_계좌번호오기재", "전자영장 포털", "보완 요청", "1호", [request_text(r), warrant_text(w)],
        memo="요구서의 계좌번호 두 자리가 뒤바뀜 (원장에 없는 계좌, 영장 계좌와 다름)")

    r, w = warrant_case("하날짜", "790101-1******", "110-518-640077", req={"period": "2026. 8. 31. ~ 2026. 3. 1."})
    add("C04_날짜오기재_기간역전", "전자영장 포털", "보완 요청", "1호", [request_text(r), warrant_text(w)],
        memo="요구 기간의 시작일과 종료일이 뒤바뀜")

    r, w = warrant_case("나달력", "930930-2******", "110-518-640099", war={"issued": "2026. 11. 31."})
    add("C05_날짜오기재_없는날짜", "전자영장 포털", "보완 요청", "1호", [request_text(r), warrant_text(w)],
        memo="영장 발부일이 11월 31일 (달력에 없는 날)")

    r, w = warrant_case("도직인", "820220-1******", "110-620-901233", war={"seal": "흐림"})
    add("C06_판사직인_판독불가", "스캔 문서", "보완 요청", "1호", [request_text(r), warrant_text(w)],
        [request_page(r), warrant_page(w)], memo="스캔본의 판사 서명날인이 번져 알아볼 수 없음")


    r, w = warrant_case("구장소", "760505-1******", "110-620-455120",
                        war={"place": "△△은행 본점 (서울특별시 ○○구 △△대로 1)"})
    add("C08_압수장소_타행", "전자영장 포털", "보완 요청", "1호", [request_text(r), warrant_text(w)],
        memo="압수할 장소가 다른 은행으로 적힘")

    r, w = warrant_case("남주소", "840412-2******", "110-412-503311",
                        war={"place": "가상은행 본점 (서울특별시 중구 가상동 25-1)"})
    add("C09_압수장소_구주소", "전자영장 포털", "형식 요건 충족", "1호", [request_text(r), warrant_text(w)],
        memo="은행 이름은 맞고 주소만 옛 본점 주소 → '주의'로 표시하고 판정은 충족 [완성 후 확정]")

    r, w = warrant_case("유별지", "800808-1******", "110-412-778120", war={"place": "별지"})
    add("C10_압수장소_별지누락", "스캔 문서", "보완 요청", "1호", [request_text(r), warrant_text(w)],
        [request_page(r), warrant_page(w)], memo="장소가 '별지 기재와 같다'인데 별지가 안 들어옴")

    rows = [f"{BANK_PLACE} — 피의자 명의 계좌 110-412-778155 의 거래정보등",
            "△△은행 본점 (서울특별시 ○○구 △△대로 1) — 피의자 명의 계좌의 거래정보등"]
    r, w = warrant_case("진별지", "890909-2******", "110-412-778155", war={"place": "별지"})
    add("C11_압수장소_별지첨부_정상", "스캔 문서", "형식 요건 충족", "1호",
        [request_text(r), warrant_text(w), attachment_text(rows)],
        [request_page(r), warrant_page(w), attachment_page(rows)], memo="별지에 당행이 들어 있음")

    # 요구 자료 범위 (금융실명법 제4조 제1항 단서 '필요한 최소한의 범위', 형사소송법 제114조)
    r, w = warrant_case("차범위", "900120-1******", "110-305-330011",
                        req={"info": "명의인 인적사항, 계좌 개설 서류, 입출금 거래내역, 모바일뱅킹 접속 IP 주소"},
                        war={"scope": "위 계좌의 입출금 거래내역"})
    add("C12_요구항목_영장범위초과", "전자영장 포털", "보완 요청", "1호", [request_text(r), warrant_text(w)],
        memo="영장은 거래 내역만, 요구서는 명의인 정보·개설 자료·접속 기록까지")

    r, w = warrant_case("윤모바", "950615-2******", "110-305-330033",
                        req={"info": "계좌 개설 신청서, 입출금 거래내역, 스마트뱅킹·모바일뱅킹 접속내역(접속 IP·일시)"},
                        war={"scope": "위 계좌의 개설 신청서, 입출금 거래내역, 스마트뱅킹·모바일뱅킹 접속내역(접속 IP·일시)"})
    add("C13_접속기록_영장기재_정상", "전자영장 포털", "형식 요건 충족", "1호", [request_text(r), warrant_text(w)],
        memo="요구한 개설 자료·거래 내역·접속 기록이 모두 영장에 적혀 있음")

    # ── 명의인 동의서 (제4조 제1항 본문) ──
    ins = "가상생명보험 주식회사 보상팀"
    r, c = consent_case("문동의", "860606-2******", "110-518-640052", ins, con={"recipient": "가상생명보험 주식회사"})
    add("C15_동의서_보험사_정상", "스캔 문서", "형식 요건 충족", "동의",
        [request_text(r), consent_text(c)], [request_page(r), consent_page(c)], memo="시행령 제8조 7개 항목 모두 기재")

    r, c = consent_case("송고지", "830303-1******", "110-841-260318", ins,
                        con={"recipient": "가상생명보험 주식회사", "notice": False})
    add("C16_동의서_불이익문구누락", "스캔 문서", "보완 요청", "동의",
        [request_text(r), consent_text(c)], [request_page(r), consent_page(c)],
        missing=["동의 거부권과 거부 시 불이익 안내"], memo="동의 거부권·불이익 안내 문구가 없음")

    r, c = consent_case("서타행", "920202-1******", "110-952-070708", ins,
                        con={"recipient": "가상생명보험 주식회사", "provider": "△△은행"})
    add("C17_동의서_타금융회사앞", "전자 공문", "보완 요청", "동의", [request_text(r), consent_text(c)],
        memo="동의서의 제공할 금융회사가 다른 은행")

    r, c = consent_case("엄기한", "810101-1******", "110-841-511040", ins,
                        con={"recipient": "가상생명보험 주식회사", "valid": "2026. 11. 15.", "date": "2026. 8. 1."})
    add("C18_동의서_유효기간경과", "전자 공문", "보완 요청", "동의", [request_text(r), consent_text(c)],
        memo="동의서 유효기간이 요청일보다 앞서 지남")

    r, c = consent_case("변서명", "880808-2******", "110-952-070707", ins,
                        con={"recipient": "가상생명보험 주식회사", "signed": False})
    add("C19_동의서_서명없음", "스캔 문서", "보완 요청", "동의",
        [request_text(r), consent_text(c)], [request_page(r), consent_page(c)], memo="동의인 서명란이 비어 있음")

    r, c = consent_case("최선미", "940404-2******", "110-952-118800", ins,
                        con={"recipient": "가상생명보험 주식회사", "holder": "최선이"})
    add("C20_동의서_명의인불일치", "전자 공문", "보완 요청", "동의", [request_text(r), consent_text(c)],
        memo="요구서는 최선미, 동의서는 최선이")

    r, c = consent_case("국수취", "870707-1******", "110-201-000606", "가상캐피탈 주식회사 채권관리팀",
                        con={"recipient": "가상생명보험 주식회사"}, officer="채권관리팀 대리 오담당",
                        supervisor="채권관리팀장 남책임", req={"purpose": "대출 심사"})
    add("C21_동의서_제공받을자불일치", "전자 공문", "보완 요청", "동의", [request_text(r), consent_text(c)],
        memo="동의서는 보험사 앞인데 캐피탈사가 요청")

    r, c = consent_case("공동의", "800515-1******", "110-201-000777", "○○경찰서 수사과",
                        officer="수사과 경위 이담당", supervisor="수사과장 경감 박책임",
                        basis="명의인 동의 (금융실명거래 및 비밀보장에 관한 법률 제4조 제1항 본문)",
                        req={"purpose": "보이스피싱 피해 사실 확인", "info": "피해 계좌의 입출금 거래내역"},
                        con={"purpose": "보이스피싱 피해 사실 확인", "disadvantage": "피해 사실 확인이 늦어질 수 있음"})
    add("C22_경찰_영장대신동의서", "전자 공문", "형식 요건 충족", "동의", [request_text(r), consent_text(c)],
        memo="수사기관도 영장 대신 명의인 동의서로 집행 가능")

    # ── 요구서만으로 되는 기관 / 거부 ──
    r = dict(agency="○○세무서 체납징세과", date="2026. 12. 1.", holder="세정상", id="770707-1******",
             period="2026. 1. 1. ~ 2026. 11. 30.",
             basis="국세징수법에 따른 체납처분, 금융실명거래 및 비밀보장에 관한 법률 제4조 제1항 제2호",
             purpose="체납 국세 징수를 위한 재산 조회", info="명의인 명의 예금 잔액 및 입출금 거래내역",
             accounts=["110-201-000303"], officer="체납징세과 조사관 국세무", supervisor="체납징세과장 한책임")
    add("C23_세무서_요구서만으로_정상", "전자 공문", "형식 요건 충족", "2호", [request_text(r)],
        memo="조세 관련 요구는 영장 없이 표준양식 요구서만으로 제공")
    r = dict(r, holder="임근거", id="870815-1******", accounts=["110-733-310045"], basis="", date="2026. 12. 2.")
    add("C07_세무서_법적근거미기재", "전자 공문", "보완 요청", "2호", [request_text(r)],
        missing=["요구의 법적 근거"], memo="요구서의 '요구의 법적 근거' 칸이 비어 있음 → 기관 종류로 근거를 추정하고 보완 요청")

    l = dict(org="가상신용정보 주식회사", title="채무자 계좌 정보 조회 요청", date="2026. 11. 28.",
             footer="가상신용정보 주식회사 대표이사",
             body=["수신: 가상은행장", "1. 당사가 위임받은 채권의 회수를 위하여 아래 채무자의 계좌 정보를 요청합니다.",
                   "    - 채무자: 박채무 (820303-1******)", "    - 요청 내용: 가상은행 계좌번호, 예금 잔액, 최근 3개월 입출금 내역",
                   "2. 근거: 채권의 공정한 추심에 관한 법률", "담당: 추심1팀 과장 하담당 / 팀장 이팀장"])
    add("C24_채권추심업체_거부", "전자 공문", "거부 대상", None, [letter_text(l)], memo="민간 업체는 명의인 동의서 없이는 불가")

    l = dict(org="법무법인 가상", title="사실조회 신청", date="2026. 11. 29.", footer="법무법인 가상 담당변호사 이소송",
             body=["수신: 가상은행", "당 법인이 대리하는 손해배상 청구 사건과 관련하여 아래 사항을 조회하여 주시기 바랍니다.",
                   "    - 조회 대상: 상대방 김상대 (850101-1******) 명의 가상은행 계좌",
                   "    - 조회 사항: 2026. 1. 1. ~ 2026. 6. 30. 입출금 거래내역",
                   "    - 사용 목적: 손해액 입증", "담당: 변호사 이소송 / 사무장 박사무"])
    add("C25_변호사_사실조회_거부", "전자 공문", "거부 대상", None, [letter_text(l)],
        memo="변호사 사실조회로는 거래정보 제공 불가")

    # ── 법원 우편 ──
    l = dict(org="서울○○지방법원", title="사실조회 촉탁서", date="2026. 11. 25.", footer="재판장 판사 ○ ○ ○",
             body=["사건: 2026가단0000 대여금 (가상)", "원고: 김원고 / 피고: 한조회", "수신: 가상은행장",
                   "위 사건에 관하여 민사소송법 제294조에 따라 다음 사항의 조회를 촉탁합니다.",
                   "조회할 사항: 피고 한조회(870203-1******) 명의 가상은행 계좌(110-201-000404)의 "
                   "2025. 1. 1.부터 2025. 12. 31.까지의 입출금 거래내역",
                   "회신 기한: 2026. 12. 12.", "담당: 민사3단독 법원주사 정주사"])
    add("C26_법원우편_사실조회", "법원 우편", "거부 대상", None, [letter_text(l)], [letter_page(l, "법원")],
        memo="사실조회는 제출명령이 아니라 거래정보 부분 거부 [완성 후 확정]")

    l = dict(org="서울○○지방법원", title="금융거래정보 제출명령", date="2026. 11. 27.", footer="재판장 판사 ○ ○ ○",
             body=["사건: 2026가합0000 손해배상(기) (가상)", "제출자: 가상은행",
                   "위 사건에 관하여 민사소송법 제347조에 따라 다음 문서의 제출을 명한다.",
                   "대상자(명의인): 송명령 (1983. 3. 3.생)", "대상 계좌: 가상은행 110-201-000505",
                   "대상 기간: 2026. 1. 1. ~ 2026. 6. 30.", "제출할 문서: 대상자 명의 계좌의 입출금 거래내역",
                   "사용 목적: 손해배상 청구 사건의 손해액 입증", "근거: 금융실명법 제4조 제1항 제1호",
                   "담당: 민사5부 법원주사 금담당 / 재판장 판사 은판사"])
    add("C27_법원우편_제출명령_정상", "법원 우편", "형식 요건 충족", "1호", [letter_text(l)],
        memo="법원 제출명령은 그 자체가 근거")
    return cases


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    SCAN_DIR.mkdir(parents=True, exist_ok=True)
    expected, meta = {}, {}
    for n, (name, channel, exp, parts, pages, memo) in enumerate(build()):
        (OUT / f"{name}.txt").write_text(NOTE + "\n\n" + "\n\n".join(parts) + "\n", encoding="utf-8")
        expected[name] = exp
        meta[name] = {"channel": channel, "memo": memo}
        if pages:
            imgs = [p.finish(seed=500 + n * 10 + i) for i, p in enumerate(pages)]
            imgs[0].save(SCAN_DIR / f"S{name}.pdf", save_all=True, append_images=imgs[1:], resolution=150)
            for i, im in enumerate(imgs, 1):
                im.save(SCAN_DIR / f"S{name}_p{i}.png")
        print(f"{name:<28} {channel:<8} {exp['verdict']}{'  (스캔 ' + str(len(pages)) + '쪽)' if pages else ''}")
    dump = lambda d: json.dumps(d, ensure_ascii=False, indent=1)
    (OUT / "expected.json").write_text(dump(expected), encoding="utf-8")
    (OUT / "cases.json").write_text(dump(meta), encoding="utf-8")


if __name__ == "__main__":
    main()
