"""요청서에서 뽑아낼 항목의 '양식'.

LLM 은 이 양식을 채우기만 한다. 문서에 없는 내용은 비워 두게(None) 해서
'없는 항목'을 규칙(rules.py)이 정확히 잡아낼 수 있게 한다.
"""
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

DocType = Literal["압수수색검증영장", "제출명령", "금융거래정보 제공요구서", "금융거래정보 제공 동의서", "사실조회 촉탁", "협조 공문", "기타"]
AgencyType = Literal[
    "법원", "검찰", "경찰", "국세청·세무서", "지방자치단체", "금융당국", "감사원",
    "선거관리위원회", "공직자윤리위원회", "금융정보분석원", "국회", "보험회사·민간기업", "변호사·개인", "기타",
]

EMPTY = "문서에 없으면 null. 추측해서 채우지 말 것."
RAW = "적힌 글자를 그대로. 틀려 보여도 고치지 말 것."


def _none_to_list(v):
    """LLM 이 빈 목록 대신 null 을 보내도 받아 준다 (검증용 문서에서 '항목 추출 실패'로 멈추던 문제)."""
    return [] if v is None else v


class Person(BaseModel):
    name: Optional[str] = Field(None, description="성명. " + EMPTY)
    position: Optional[str] = Field(None, description="직책·직위. " + EMPTY)


class Warrant(BaseModel):
    court: Optional[str] = Field(None, description="영장을 발부한 법원. " + EMPTY)
    issued_date: Optional[str] = Field(None, description="발부일 YYYY-MM-DD. " + EMPTY)
    valid_until: Optional[str] = Field(None, description="유효기간 마지막 날 YYYY-MM-DD. " + EMPTY)
    target_name: Optional[str] = Field(None, description="영장에 적힌 피의자·대상자의 성명만 ('피의자' 같은 호칭 제외). " + EMPTY)
    period_start: Optional[str] = Field(None, description="영장이 허용한 거래기간 시작일 YYYY-MM-DD. " + EMPTY)
    period_end: Optional[str] = Field(None, description="영장이 허용한 거래기간 종료일 YYYY-MM-DD. " + EMPTY)
    accounts: list[str] = Field(default_factory=list, description="영장에 적힌 계좌번호 목록. " + RAW + " 없으면 빈 목록.")
    info_scope: Optional[str] = Field(
        None, description="영장의 '거래정보등의 내용' 칸(없으면 '압수할 물건' 칸) 원문. " + RAW + " " + EMPTY)
    search_place: Optional[str] = Field(
        None, description="영장의 '수색할 장소'(또는 압수할 장소) 칸 원문. 은행 이름·주소 포함. " + RAW + " " + EMPTY)
    place_refers_attachment: bool = Field(
        False, description="수색할 장소 칸이 '별지 기재', '별지 목록' 처럼 별지를 가리키는가")
    attachment_text: Optional[str] = Field(
        None, description="문서에 실제로 들어 있는 별지(금융기관 목록 등)의 내용 원문. 별지가 문서에 없으면 null.")
    _accounts = field_validator("accounts", mode="before")(_none_to_list)
    judge_seal: Optional[Literal["확인됨", "판독 불가", "없음"]] = Field(
        None, description="판사(법관) 서명날인 상태. 문서에 '(서명날인)' 등으로 확인되면 확인됨, "
                          "'판독 불가'·'흐림' 메모가 있으면 판독 불가, 서명날인 자리가 비어 있다고 적혀 있으면 없음. "
                          "언급이 없으면 null.")


class Consent(BaseModel):
    """명의인이 직접 써 준 거래정보 제공 동의서 (금융실명법 시행령 제8조 제1항)."""
    holder_name: Optional[str] = Field(None, description="동의한 명의인 성명. " + EMPTY)
    recipient: Optional[str] = Field(None, description="거래정보등을 제공받을 자. " + EMPTY)
    provider: Optional[str] = Field(None, description="거래정보등을 제공할 금융회사 이름. " + RAW + " " + EMPTY)
    scope: Optional[str] = Field(None, description="제공할 거래정보등의 내용 및 범위. " + EMPTY)
    purpose: Optional[str] = Field(None, description="제공 목적. " + EMPTY)
    refusal_notice: bool = Field(
        False, description="'동의를 거부할 수 있다'는 문구와 거부 시 불이익(또는 불이익이 없다는) 안내가 적혀 있는가")
    written_date: Optional[str] = Field(None, description="동의서 작성연월일 YYYY-MM-DD. " + EMPTY)
    valid_until: Optional[str] = Field(None, description="동의서 유효기간 마지막 날 YYYY-MM-DD. " + EMPTY)
    signature: Optional[Literal["자필서명", "날인", "없음"]] = Field(
        None, description="명의인의 자필서명 또는 도장 여부. 서명란이 비어 있다고 적혀 있으면 없음. " + EMPTY)


class Deferral(BaseModel):
    requested: bool = Field(False, description="명의인 통보 유예를 요청했는가")
    reason: Optional[str] = Field(None, description="유예 요청 사유. " + EMPTY)
    months: Optional[int] = Field(None, description="요청한 유예 기간(개월). " + EMPTY)


class RequestInfo(BaseModel):
    doc_type: DocType = Field(description="문서 종류")
    agency: Optional[str] = Field(None, description="요청 기관 이름 (예: ○○경찰서). " + EMPTY)
    agency_type: AgencyType = Field(description="요청 기관 분류")
    request_date: Optional[str] = Field(None, description="요청일(문서 작성일) YYYY-MM-DD. " + EMPTY)
    legal_basis_text: list[str] = Field(
        default_factory=list,
        description="문서에 적힌 법적 근거를 원문 그대로 나열. 없으면 빈 목록.")
    holder_name: Optional[str] = Field(None, description="명의인(거래정보 주인) 성명. " + EMPTY)
    holder_id: Optional[str] = Field(
        None, description="명의인 식별정보. 이름 옆 괄호 안의 생년월일·주민번호 앞자리를 그대로 옮긴다 "
                          "(예: '1981. 7. 7.생', '900101-1******', '850315'). " + EMPTY)
    period_start: Optional[str] = Field(None, description="요구하는 거래기간 시작일 YYYY-MM-DD. " + EMPTY)
    period_end: Optional[str] = Field(None, description="요구하는 거래기간 종료일 YYYY-MM-DD. " + EMPTY)
    purpose: Optional[str] = Field(None, description="사용 목적. " + EMPTY)
    requested_info: Optional[str] = Field(
        None, description="요구서의 '요구하는 거래정보등의 내용' 원문. 요약하지 말 것. " + RAW + " " + EMPTY)
    officer: Optional[Person] = Field(None, description="요구 기관 담당자")
    supervisor: Optional[Person] = Field(None, description="요구 기관 책임자")
    warrant: Optional[Warrant] = Field(None, description="영장·제출명령 정보. 해당 없으면 null")
    deferral: Optional[Deferral] = Field(None, description="통보 유예 요청 정보. 해당 없으면 null")
    accounts: list[str] = Field(default_factory=list, description="요구서에 적힌 계좌번호 목록. " + RAW + " 없으면 빈 목록.")
    consent: Optional[Consent] = Field(None, description="명의인의 거래정보 제공 동의서가 들어 있으면 그 내용. 없으면 null")
    _lists = field_validator("accounts", "legal_basis_text", mode="before")(_none_to_list)
