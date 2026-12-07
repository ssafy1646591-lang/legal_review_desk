"""규칙 기반 점검 — 이 프로젝트의 핵심.

법적 판단은 LLM 에게 맡기지 않는다. 같은 문서를 넣으면 언제나 같은 결과가 나와야 하고,
왜 그렇게 판단했는지 조문으로 설명할 수 있어야 하기 때문이다.
LLM 은 요청서에서 항목을 뽑는 일(extract.py)과 결과를 문장으로 설명하는 일(judge.py)만 한다.

참고 조문은 data/laws 에 저장된 공개 법령이며, 각 점검 결과에 조문 id 를 붙여 둔다.
"""
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

from . import bank, categories
from .schema import RequestInfo

PASS, FIX, REJECT, WARN, INFO = "통과", "보완", "거부", "주의", "참고"


@dataclass
class Check:
    name: str
    status: str
    detail: str
    refs: list[str] = field(default_factory=list)  # 근거 조문 id (data/laws 의 id)


@dataclass
class RuleResult:
    basis_code: Optional[str]
    basis_label: str
    checks: list[Check]
    missing_fields: list[str]
    verdict: str
    categories: list[str] = field(default_factory=list)  # 요구 자료 종류 (pipeline/categories.py)


# 금융실명법 제4조 제1항 본문(명의인 동의) · 각 호 · 제6항(다른 법률에 따른 요구)
BASES = {
    "동의": ("제4조 제1항 본문 — 명의인의 서면상의 동의", ["금융실명법-4-1", "금융실명법시행령-8-1"]),
    "1호": ("제4조 제1항 제1호 — 법원의 제출명령 또는 법관이 발부한 영장", ["금융실명법-4-1"]),
    "2호": ("제4조 제1항 제2호 — 조세에 관한 법률에 따른 요구", ["금융실명법-4-1"]),
    "3호": ("제4조 제1항 제3호 — 국정조사", ["금융실명법-4-1"]),
    "4호": ("제4조 제1항 제4호 — 금융당국의 감독·검사", ["금융실명법-4-1"]),
    "6항-감사원법": ("제4조 제6항 — 감사원법 제27조 제2항", ["금융실명법-4-6", "감사원법-27-2"]),
    "6항-정치자금법": ("제4조 제6항 — 정치자금법 제52조 제2항", ["금융실명법-4-6", "정치자금법-52-2"]),
    "6항-공직자윤리법": ("제4조 제6항 — 공직자윤리법 제8조 제5항", ["금융실명법-4-6", "공직자윤리법-8-5"]),
    "6항-상증법": ("제4조 제6항 — 상속세및증여세법 제83조 제1항", ["금융실명법-4-6", "상속세및증여세법-83-1"]),
    "6항-특정금융정보법": ("제4조 제6항 — 특정금융정보법 제13조 제3항", ["금융실명법-4-6", "특정금융정보법-13-3"]),
    "6항-과세자료제출법": ("제4조 제6항 — 과세자료제출법 제6조 제1항", ["금융실명법-4-6", "과세자료제출법-6-1"]),
}

# 근거마다 '무엇이 있어야 제공할 수 있나'. 기관 요구서만으로 되는 곳과, 영장·동의서가 꼭 있어야 하는 곳이 다르다.
HOW = {
    "동의": "명의인이 직접 서명한 동의서로 제공합니다. 요구 기관이 수사기관이어도 영장 대신 동의서로 집행할 수 있습니다.",
    "1호": "영장(또는 법원의 제출명령)이 있어야만 제공할 수 있습니다. 요구서만으로는 제공할 수 없습니다.",
}
HOW_FORM_ONLY = "영장이나 동의서 없이 기관의 요구서(표준양식)만으로 제공할 수 있습니다."

# 제4조의2(명의인 통보)가 적용되는 근거. 4호(금융당국)·특정금융정보법은 해당 없음.
NOTIFY_BASES = {"1호", "2호", "3호", "6항-감사원법", "6항-정치자금법", "6항-공직자윤리법",
                "6항-상증법", "6항-과세자료제출법"}


def _d(s: Optional[str]) -> Optional[date]:
    """'2026-03-01' 같은 문자열을 날짜로. 형식이 틀리면 None."""
    try:
        return date.fromisoformat(s) if s else None
    except ValueError:
        return None


def _same_name(a: Optional[str], b: Optional[str]) -> bool:
    """'피의자 한가짜'와 '한가짜'처럼 앞에 호칭이 붙어도 같은 사람으로 본다."""
    if not (a and b):
        return False
    # '남주소 (840412-2******)', '남주소(피의자)' 처럼 괄호가 붙어 와도 이름만 비교한다.
    a, b = (re.sub(r"\(.*?\)|\s", "", x) for x in (a, b))
    return a == b or a.endswith(b) or b.endswith(a)


# 기관 이름에 이 글자가 있으면 그 분류로 본다. LLM 이 agency_type 을 '기타'로 잘못 고르는 경우가 있어서
# (검증용 문서 '정부공직자윤리위원회' → 기타), 이름으로 한 번 더 확인한다.
AGENCY_HINTS = {
    "감사원": ["감사원"], "선거관리위원회": ["선거관리위원회", "선관위"],
    "공직자윤리위원회": ["윤리위원회"], "금융정보분석원": ["금융정보분석원"],
    "국세청·세무서": ["국세청", "세무서"], "지방자치단체": ["시청", "군청", "구청", "도청"],
    "국회": ["국회"], "금융당국": ["금융감독원", "금융위원회"], "법원": ["법원"],
    "변호사·개인": ["변호사", "법률사무소", "법무법인"],
    "보험회사·민간기업": ["보험", "캐피탈", "신용정보", "추심", "주식회사", "(주)"],
}


def _has_consent(info: RequestInfo) -> bool:
    c = info.consent
    filled = c is not None and any([c.recipient, c.provider, c.scope, c.written_date, c.signature])
    return filled or info.doc_type == "금융거래정보 제공 동의서"


def _agency_type(info: RequestInfo) -> str:
    if info.agency_type != "기타" or not info.agency:
        return info.agency_type
    name = info.agency.replace(" ", "")
    for kind, words in AGENCY_HINTS.items():
        if any(w in name for w in words):
            return kind
    return info.agency_type


PRESUMED = {"국세청·세무서": "2호", "금융당국": "4호"}


def classify_basis(info: RequestInfo) -> Optional[str]:
    """요청 기관 + 문서 종류 + 적힌 법적 근거로 어느 호(항)에 해당하는지 고른다."""
    basis = "".join(info.legal_basis_text).replace(" ", "")
    a = _agency_type(info)
    # 명의인이 직접 써 준 동의서가 있으면 제4조 제1항 본문(동의)에 따른 제공이다.
    if _has_consent(info):
        return "동의"
    if a == "감사원" and "감사원법" in basis:
        return "6항-감사원법"
    if a == "선거관리위원회" and "정치자금법" in basis:
        return "6항-정치자금법"
    if a == "공직자윤리위원회" and "공직자윤리법" in basis:
        return "6항-공직자윤리법"
    if a == "금융정보분석원" and "특정금융" in basis:
        return "6항-특정금융정보법"
    if a == "국세청·세무서":
        if "상속세" in basis and "83" in basis:
            return "6항-상증법"
        if "과세자료" in basis:
            return "6항-과세자료제출법"
        if basis:
            return "2호"
    if a == "지방자치단체" and "지방세" in basis:
        return "2호"
    if a == "국회" and "국정" in basis:
        return "3호"
    if a == "금융당국" and basis:
        return "4호"
    # 법적 근거 칸이 비어 있어도 기관 자체가 근거가 분명한 곳(세무서·금융당국)은 그 근거로 추정한다.
    # 근거가 없다고 바로 거부하지 않고, 필수 기재사항 점검에서 '법적 근거 누락'으로 보완을 요청하게 한다.
    if not basis and a in PRESUMED:
        return PRESUMED[a]
    # 실무에서는 '제공요구서(표준양식) + 영장 사본'으로 오는 경우가 많다. 영장이 첨부돼 있으면 제1호로 본다.
    # 기관별 근거를 먼저 본 뒤에 확인한다 — LLM 이 영장 칸을 잘못 채워도 감사원·세무서 요청이 1호로 바뀌지 않게.
    # 법원·변호사회의 사실조회(조사의 촉탁)는 제출명령이 아니다. 영장 칸이 채워져 있어도 1호로 보지 않는다.
    if info.doc_type == "사실조회 촉탁":
        return None
    has_warrant = info.warrant is not None and bool(info.warrant.court or info.warrant.issued_date)
    if info.doc_type in ("압수수색검증영장", "제출명령") or has_warrant:
        return "1호"
    return None


def check_basis(info: RequestInfo, code: Optional[str]) -> Check:
    if code:
        label, refs = BASES[code]
        if not info.legal_basis_text and code in PRESUMED.values():
            return Check("법적 근거", WARN, f"요구서에 법적 근거가 적혀 있지 않아 기관 종류로 {label}으로 추정했습니다. "
                         "근거 조항을 적어 다시 보내 달라고 요청하세요.", refs)
        return Check("법적 근거", PASS, f"{label}에 해당합니다. {HOW.get(code, HOW_FORM_ONLY)}", refs)
    if info.agency_type in ("검찰", "경찰"):
        detail = ("수사기관은 법관이 발부한 영장이 있어야 거래정보를 요구할 수 있습니다(제4조 제1항 제1호). "
                  "협조 공문만으로는 제공할 수 없어 제4조 제3항에 따라 거부해야 합니다.")
    elif info.doc_type == "사실조회 촉탁" and _agency_type(info) == "법원":
        detail = ("법원의 사실조회(조사의 촉탁)는 제4조 제1항 제1호의 '제출명령'이 아닙니다. "
                  "거래정보는 제출명령·영장이나 명의인 동의가 있어야 제공할 수 있어, 거래정보 부분은 제공을 거부하고 "
                  "법원에 제출명령으로 다시 요청해 달라고 회신합니다.")
    elif _agency_type(info) in ("보험회사·민간기업", "변호사·개인"):
        detail = ("민간 기업·개인은 명의인의 서면 동의가 있어야 거래정보를 받을 수 있습니다(제4조 제1항 본문). "
                  "동의서 없이 온 요청이라 제4조 제3항에 따라 거부하고, 명의인 동의서를 받아 오도록 안내합니다.")
    else:
        detail = "제4조 제1항 각 호나 제6항의 어느 근거에도 해당하지 않습니다. 제4조 제3항에 따라 거부해야 합니다."
    return Check("법적 근거", REJECT, detail, ["금융실명법-4-1", "금융실명법-4-3"])


REQUIRED = [  # 제4조 제2항 각 호 — 표준양식에 반드시 들어가야 하는 6가지
    ("명의인의 인적사항", lambda i: i.holder_name and i.holder_id),
    ("요구 대상 거래기간", lambda i: i.period_start and i.period_end),
    ("요구의 법적 근거", lambda i: i.legal_basis_text),
    ("사용 목적", lambda i: i.purpose),
    ("요구하는 거래정보등의 내용", lambda i: i.requested_info),
    ("담당자 및 책임자의 성명과 직책", lambda i: i.officer and i.officer.name and i.officer.position
        and i.supervisor and i.supervisor.name and i.supervisor.position),
]


def check_required(info: RequestInfo) -> tuple[Check, list[str]]:
    missing = [name for name, ok in REQUIRED if not ok(info)]
    if missing:
        return Check("필수 기재사항(6개)", FIX, "빠진 항목: " + ", ".join(missing), ["금융실명법-4-2"]), missing
    return Check("필수 기재사항(6개)", PASS, "6개 항목이 모두 적혀 있습니다.", ["금융실명법-4-2"]), []


def check_warrant(info: RequestInfo) -> list[Check]:
    """영장·제출명령이 근거일 때: 유효기간, 대상자, 허용 기간 범위."""
    w = info.warrant
    if w is None and info.doc_type == "제출명령" and _agency_type(info) == "법원":
        # 법원이 직접 보낸 제출명령은 문서 자체가 근거다. 제출명령에는 유효기간이 없다.
        # (검증용 문서에서 발견: '첨부된 영장 사본'이 없다는 이유로 보완 요청이 나오던 문제)
        return [Check("제출명령 확인", PASS, "법원이 발부한 제출명령 원본입니다.", ["금융실명법-4-1"])]
    if w is None:
        return [Check("영장 확인", FIX, "영장(제출명령) 내용을 확인할 수 없습니다. 사본 첨부를 요청하세요.", ["금융실명법-4-1"])]
    out = []
    # 문서 종류 분류는 LLM 이 헷갈릴 수 있으니, 유효기간이 적혀 있으면 무조건 확인한다.
    # 제출명령에는 유효기간이 없으므로, 유효기간이 없고 제출명령이면 이 점검은 건너뛴다.
    if w.valid_until or info.doc_type != "제출명령":
        until, asked = _d(w.valid_until), _d(info.request_date) or date.today()
        if until is None:
            out.append(Check("영장 유효기간", FIX, "유효기간을 확인할 수 없습니다.", ["형사소송법-114-1"]))
        elif until < asked:
            out.append(Check("영장 유효기간", FIX,
                             f"유효기간({w.valid_until})이 요청일({info.request_date})보다 앞서 이미 지났습니다.",
                             ["형사소송법-114-1"]))
        else:
            out.append(Check("영장 유효기간", PASS, f"{w.valid_until}까지 유효합니다.", ["형사소송법-114-1"]))
    if w.target_name and info.holder_name and not _same_name(w.target_name, info.holder_name):
        out.append(Check("대상자 일치", FIX,
                         f"영장 대상자({w.target_name})와 요구서의 명의인({info.holder_name})이 다릅니다.",
                         ["금융실명법-4-1"]))
    elif w.target_name and info.holder_name:
        out.append(Check("대상자 일치", PASS, "영장 대상자와 명의인이 같습니다.", ["금융실명법-4-1"]))
    ws, we, rs, re_ = _d(w.period_start), _d(w.period_end), _d(info.period_start), _d(info.period_end)
    if ws and we and rs and re_:
        if rs < ws or re_ > we:
            out.append(Check("요구 범위", FIX,
                             f"요구 기간({info.period_start}~{info.period_end})이 영장이 허용한 기간"
                             f"({w.period_start}~{w.period_end})을 벗어납니다. 필요한 최소 범위만 제공해야 합니다.",
                             ["금융실명법-4-1"]))
        else:
            out.append(Check("요구 범위", PASS, "요구 기간이 영장 허용 범위 안에 있습니다.", ["금융실명법-4-1"]))
    return out


RAW_DATE = re.compile(r"(20\d\d)\s*[.\-년]\s*(\d{1,2})\s*[.\-월]\s*(\d{1,2})\s*[.일]?")


def impossible_dates(text: str) -> list[str]:
    """원문에서 달력에 없는 날짜(11월 31일 등)를 직접 찾는다.
    LLM 은 '고치지 말라'고 해도 11. 31.을 11-30 으로 바꿔 옮길 때가 있어서, 원문을 코드로 한 번 더 본다."""
    bad = []
    for m in RAW_DATE.finditer(text or ""):
        y, mo, d = map(int, m.groups())
        try:
            date(y, mo, d)
        except ValueError:
            bad.append(m.group(0).strip())
    return list(dict.fromkeys(bad))


def check_dates(info: RequestInfo, document: str = "") -> list[Check]:
    """날짜 오기재: 달력에 없는 날, 시작·종료가 뒤바뀐 기간, 발부일보다 앞선 유효기간 등."""
    w, c = info.warrant, info.consent
    fields = [("요청일", info.request_date), ("요구 기간 시작일", info.period_start), ("요구 기간 종료일", info.period_end)]
    if w:
        fields += [("영장 발부일", w.issued_date), ("영장 유효기간", w.valid_until),
                   ("영장 허용 기간 시작일", w.period_start), ("영장 허용 기간 종료일", w.period_end)]
    if c:
        fields += [("동의서 작성일", c.written_date), ("동의서 유효기간", c.valid_until)]
    problems = [f"달력에 없는 날짜 — {n}({v})" for n, v in fields if v and _d(v) is None]
    seen = " ".join(problems)
    problems += [f"원문에 달력에 없는 날짜 — {v}" for v in impossible_dates(document) if v not in seen]
    req, ps, pe = _d(info.request_date), _d(info.period_start), _d(info.period_end)
    if ps and pe and ps > pe:
        problems.append(f"요구 기간의 시작일({ps})이 종료일({pe})보다 늦습니다")
    if pe and req and pe > req:
        problems.append(f"요구 기간 종료일({pe})이 요청일({req})보다 뒤입니다 (아직 생기지 않은 거래)")
    if w:
        iss, until, ws, we = _d(w.issued_date), _d(w.valid_until), _d(w.period_start), _d(w.period_end)
        if iss and until and until < iss:
            problems.append(f"영장 유효기간({until})이 발부일({iss})보다 앞섭니다")
        if ws and we and ws > we:
            problems.append(f"영장 허용 기간의 시작일({ws})이 종료일({we})보다 늦습니다")
        if iss and req and iss > req:
            problems.append(f"영장 발부일({iss})이 요청일({req})보다 뒤입니다")
    if problems:
        return [Check("날짜 확인", FIX, "; ".join(problems) + ". 날짜 오기재로 보고 정정을 요청하세요.", ["금융실명법-4-2"])]
    return [Check("날짜 확인", PASS, "적힌 날짜들이 서로 맞습니다.", ["금융실명법-4-2"])]


RAW_ACCOUNT = re.compile(r"(?<![\d-])\d{3}-\d{3}-\d{4,8}(?![\d-])")


def check_accounts(info: RequestInfo, document: str = "") -> list[Check]:
    """계좌번호 오기재: 당행 형식이 아님 / 당행에 없는 계좌 / 원장 명의인과 다름 / 영장에 없는 계좌.
    LLM 이 틀린 계좌번호를 영장의 맞는 번호로 '고쳐' 옮기는 일이 있어, 원문의 계좌번호도 코드로 직접 모은다."""
    w = info.warrant
    # 다른 은행 이름이 적힌 줄(예: 별지의 △△은행 계좌)은 당행 계좌가 아니므로 빼고 모은다.
    raw = [a for line in (document or "").splitlines()
           if bank.mentions_bank(line) or "은행" not in line for a in RAW_ACCOUNT.findall(line)]
    listed = list(dict.fromkeys(bank.normalize(a) for a in info.accounts + (w.accounts if w else []) + raw))
    if not listed:
        return []
    issues = []
    for a in listed:
        if not bank.valid_format(a):
            issues.append(f"{a}: 당행 계좌번호 형식(3-3-6자리)이 아닙니다")
        elif (holder := bank.holder_of(a)) is None:
            issues.append(f"{a}: 당행에 없는 계좌번호입니다")
        elif info.holder_name and not _same_name(holder, info.holder_name):
            issues.append(f"{a}: 당행 원장의 명의인({holder})이 요구서의 명의인({info.holder_name})과 다릅니다")
    if w and w.accounts and info.accounts:
        allowed = {bank.normalize(a) for a in w.accounts}
        extra = [bank.normalize(a) for a in info.accounts if bank.normalize(a) not in allowed]
        if extra:
            issues.append(f"요구서의 계좌 {', '.join(extra)}가 영장에 적힌 계좌가 아닙니다")
    if issues:
        return [Check("계좌 확인", FIX, "; ".join(issues) + ". 계좌번호 오기재 여부를 요청 기관에 확인하세요.",
                      ["금융실명법-4-1"])]
    return [Check("계좌 확인", PASS, f"계좌 {len(listed)}개 모두 당행 계좌이고 명의인이 일치합니다.", ["금융실명법-4-1"])]


PLACE_TO_ATTACHMENT = re.compile(r"(장소|물건\s*등)[^\n:]*:\s*별지")
ATTACHMENT_HEADING = re.compile(r"^\s*\[?\s*별\s*지\s*\]", re.M)


def check_place(info: RequestInfo, document: str = "") -> list[Check]:
    """영장의 수색할 장소: 별지 누락 / 다른 금융회사 / 옛 주소.
    '별지 기재'인데 별지가 없는 경우는 LLM 이 놓칠 때가 있어 원문에서도 직접 확인한다."""
    w = info.warrant
    if w is None:
        return []
    refs = ["형사소송법-114-1"]
    raw_refers = bool(PLACE_TO_ATTACHMENT.search(document or ""))
    raw_missing = raw_refers and not ATTACHMENT_HEADING.search(document or "")
    if (w.place_refers_attachment and not w.attachment_text) or raw_missing:
        return [Check("수색 장소", FIX, "수색할 장소가 '별지 기재'로 되어 있지만 별지(금융기관 목록)가 들어오지 않았습니다. "
                      "별지를 포함한 영장 사본을 다시 받으세요.", refs)]
    place = w.attachment_text if w.place_refers_attachment else w.search_place
    if not place:
        return []
    short = place if len(place) <= 40 else place[:40] + "…"
    if not bank.mentions_bank(place):
        return [Check("수색 장소", FIX, f"수색할 장소({short})에 당행({bank.name()})이 없습니다. "
                      "다른 금융회사 앞 영장이거나 장소 오기재입니다.", refs)]
    if bank.mentions_old_address(place):
        return [Check("수색 장소", WARN, f"당행 이름은 맞지만 주소가 옛 본점 주소입니다({short}). "
                      "집행 장소 표시 오류인지 원본을 확인하세요.", refs)]
    return [Check("수색 장소", PASS, f"수색할 장소가 당행입니다({short}).", refs)]


def check_seal(info: RequestInfo) -> list[Check]:
    """판사 서명날인 (형사소송법 제114조 제1항). 전자영장처럼 날인 표시가 따로 없으면 건너뛴다."""
    w = info.warrant
    if w is None or w.judge_seal is None:
        return []
    refs = ["형사소송법-114-1"]
    if w.judge_seal == "판독 불가":
        return [Check("판사 서명날인", FIX, "판사 서명날인을 알아볼 수 없습니다. 원본 제시 또는 선명한 사본 재송부를 요청하세요.", refs)]
    if w.judge_seal == "없음":
        return [Check("판사 서명날인", FIX, "영장에 판사 서명날인이 없습니다.", refs)]
    return [Check("판사 서명날인", PASS, "판사 서명날인을 확인했습니다.", refs)]


CONSENT_ITEMS = [  # 금융실명법 시행령 제8조 제1항 각 호 (제6호는 삭제됨)
    ("제공받을 자", lambda c: c.recipient),
    ("제공할 금융회사", lambda c: c.provider),
    ("제공할 거래정보등의 내용 및 범위", lambda c: c.scope),
    ("제공 목적", lambda c: c.purpose),
    ("동의 거부권과 거부 시 불이익 안내", lambda c: c.refusal_notice),
    ("작성연월일", lambda c: c.written_date),
    ("유효기간", lambda c: c.valid_until),
]


def check_consent(info: RequestInfo) -> tuple[list[Check], list[str]]:
    """명의인 동의서 (금융실명법 시행령 제8조)."""
    c = info.consent
    if c is None:
        return [Check("동의서 확인", FIX, "동의서 내용을 확인할 수 없습니다. 동의서 원본을 받으세요.",
                      ["금융실명법시행령-8-1"])], []
    out = []
    missing = [n for n, ok in CONSENT_ITEMS if not ok(c)]
    if missing:
        out.append(Check("동의서 필수 기재사항(7개)", FIX, "빠진 항목: " + ", ".join(missing), ["금융실명법시행령-8-1"]))
    else:
        out.append(Check("동의서 필수 기재사항(7개)", PASS, "7개 항목이 모두 적혀 있습니다.", ["금융실명법시행령-8-1"]))
    if c.provider and not bank.mentions_bank(c.provider):
        out.append(Check("제공할 금융회사", FIX, f"동의서의 제공할 금융회사({c.provider})가 당행이 아닙니다. "
                         f"{bank.name()} 앞으로 쓴 동의서가 필요합니다.", ["금융실명법시행령-8-1"]))
    until, asked = _d(c.valid_until), _d(info.request_date) or date.today()
    if until and until < asked:
        out.append(Check("동의서 유효기간", FIX, f"동의서 유효기간({c.valid_until})이 지났습니다.", ["금융실명법시행령-8-1"]))
    if c.signature == "없음":
        out.append(Check("명의인 서명", FIX, "명의인의 자필서명이나 날인이 없습니다. 동의 여부를 확인할 수 없습니다.",
                         ["금융실명법시행령-8-2"]))
    elif c.signature:
        out.append(Check("명의인 서명", PASS, f"명의인 {c.signature}을 확인했습니다.", ["금융실명법시행령-8-2"]))
    if c.holder_name and info.holder_name and not _same_name(c.holder_name, info.holder_name):
        out.append(Check("명의인 일치", FIX, f"동의서의 명의인({c.holder_name})과 요청서의 명의인({info.holder_name})이 다릅니다.",
                         ["금융실명법시행령-8-1"]))
    return out, missing


def _scope_source(info: RequestInfo, code: Optional[str]) -> tuple[Optional[str], str]:
    """요구 항목을 견줄 '허락된 범위' 원문: 영장이면 거래정보등의 내용, 동의서면 동의한 내용 및 범위."""
    if code == "1호" and info.warrant and info.warrant.info_scope:
        return info.warrant.info_scope, "영장의 거래정보등의 내용"
    if code == "동의" and info.consent and info.consent.scope:
        return info.consent.scope, "동의서의 제공 범위"
    return None, ""


def check_scope(info: RequestInfo, code: Optional[str]) -> list[Check]:
    """요구 자료가 영장·동의서에 적힌 범위 안에 있는가.
    금융실명법 제4조 제1항 단서(필요한 최소한의 범위), 형사소송법 제114조 제1항(영장에 압수할 물건 기재)."""
    asked = categories.classify(info.requested_info)
    text, where = _scope_source(info, code)
    allowed = categories.classify(text)
    if not asked or not allowed:
        return []
    refs = ["금융실명법-4-1"] + (["형사소송법-114-1"] if code == "1호" else ["금융실명법시행령-8-1"])
    extra = [c for c in asked if c not in allowed]
    if extra:
        return [Check("요구 자료 범위", FIX,
                      f"요구서는 {' · '.join(asked)}을(를) 요구하지만 {where}에는 {' · '.join(allowed)}만 적혀 있습니다. "
                      f"범위 밖 항목({' · '.join(extra)})은 제공할 수 없으니 요구 내용 정정이나 해당 항목이 들어간 "
                      f"{'영장' if code == '1호' else '동의서'}를 받으세요.", refs)]
    return [Check("요구 자료 범위", PASS, f"요구 자료({' · '.join(asked)})가 {where} 안에 있습니다.", refs)]


def check_recipient(info: RequestInfo) -> list[Check]:
    """동의서의 '제공받을 자'와 실제로 요청한 기관이 같은가."""
    c = info.consent
    if not (c and c.recipient and info.agency):
        return []
    a, r = info.agency.replace(" ", ""), c.recipient.replace(" ", "")
    if a in r or r in a:
        return [Check("제공받을 자 일치", PASS, f"동의서의 제공받을 자({c.recipient})가 요청 기관과 같습니다.",
                      ["금융실명법시행령-8-1"])]
    return [Check("제공받을 자 일치", FIX, f"동의서의 제공받을 자({c.recipient})와 요청 기관({info.agency})이 다릅니다. "
                  "명의인은 요청 기관에 주는 것에 동의하지 않았습니다.", ["금융실명법시행령-8-1"])]


def check_notice(info: RequestInfo, code: Optional[str]) -> list[Check]:
    """명의인 통보(제4조의2)와 통보 유예 요청."""
    if code not in NOTIFY_BASES:
        return [Check("명의인 통보", INFO, "이 근거는 제4조의2의 통보 대상이 아닙니다.", ["금융실명법-4의2-1"])]
    d = info.deferral
    if not d or not d.requested:
        return [Check("명의인 통보", INFO, "제공한 날부터 10일 이내에 명의인에게 서면으로 통보해야 합니다.",
                      ["금융실명법-4의2-1"])]
    if not d.reason:
        return [Check("통보 유예", WARN, "유예를 요청했지만 사유가 없습니다. 사유가 없으면 유예할 수 없어 10일 이내 통보 대상입니다.",
                      ["금융실명법-4의2-1", "금융실명법-4의2-2"])]
    life_safety = "생명" in d.reason or "신체" in d.reason  # 제4조의2 제2항 제1호는 6개월 상한 없음
    if d.months and d.months > 6 and not life_safety:
        return [Check("통보 유예", WARN, f"{d.months}개월을 요청했지만 이 사유로는 6개월까지만 유예할 수 있습니다.",
                      ["금융실명법-4의2-2"])]
    return [Check("통보 유예", PASS, f"유예 사유가 적혀 있습니다({d.reason}). 요청 기간 동안 통보를 유예합니다.",
                  ["금융실명법-4의2-2"])]


def evaluate(info: RequestInfo, document: str = "") -> RuleResult:
    code = classify_basis(info)
    checks = [check_basis(info, code)]
    missing: list[str] = []
    if code == "동의":
        consent_checks, missing = check_consent(info)
        checks += consent_checks + check_recipient(info) + check_scope(info, code)
        checks += check_dates(info, document) + check_accounts(info, document)
        checks.append(Check("명의인 통보", INFO, "명의인 동의에 따른 제공은 제4조의2의 통보 대상이 아닙니다.", ["금융실명법-4의2-1"]))
    elif code:
        req, missing = check_required(info)
        checks.append(req)
        checks += check_dates(info, document)
        if code == "1호":
            checks += check_warrant(info) + check_scope(info, code) + check_place(info, document) + check_seal(info)
        checks += check_accounts(info, document)
        checks += check_notice(info, code)
    checks.append(Check("기록·관리", INFO, "요구·제공 내용을 표준양식으로 기록하고 5년간 보관합니다.",
                        ["금융실명법-4의3-1", "금융실명법-4의3-2"]))
    statuses = {c.status for c in checks}
    verdict = "거부 대상" if REJECT in statuses else "보완 요청" if FIX in statuses else "형식 요건 충족"
    label = BASES[code][0] if code else "해당 근거 없음"
    return RuleResult(code, label, checks, missing, verdict, categories.classify(info.requested_info))
