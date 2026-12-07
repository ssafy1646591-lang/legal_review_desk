"""1단계 — 요청서(자유 형식 문서)에서 양식(RequestInfo) 항목을 뽑는다.

기관마다 문서 모양이 제각각이라 규칙(정규식)으로는 뽑기 어렵다. 이 부분만 LLM 에게 맡긴다.

LLM 은 가끔 있는 항목을 빠뜨린다. 그러면 '누락'으로 잘못 판정되므로,
자주 빠뜨리는 항목(명의인 식별정보, 담당자·책임자, 첨부된 동의서)이 비었을 때만 한 번 더 묻는다.
이때 돌아온 값이 원문에 실제로 있는 글자인지 코드로 대조해서, 지어낸 값은 버린다.
"""
import re
from typing import Optional

from pydantic import BaseModel, Field

from . import llm
from .schema import Consent, Person, RequestInfo

SYSTEM = """너는 은행의 금융거래정보 제공 담당자를 돕는 보조자다. 아래 요청 문서에서 양식 항목을 뽑아라.
- 문서에 적힌 내용만 옮긴다. 문서에 없는 항목은 null 로 둔다. 추측하거나 지어내지 않는다.
- 날짜는 모두 YYYY-MM-DD 로 바꾼다.
- legal_basis_text 에는 문서에 적힌 법 조항을 원문 그대로 넣는다.
- 영장(또는 제출명령) 사본이 함께 있으면 그 내용을 warrant 에 넣는다. 문서 자체가 영장·제출명령이면
  그 내용(법원, 발부일, 유효기간, 대상자, 기간)도 warrant 에 넣는다. 둘 다 아니면 warrant 는 null.
- 경찰·검찰이 영장 없이 보낸 공문은 doc_type 을 '협조 공문'으로 한다.
- 날짜·계좌번호는 적힌 그대로 옮긴다. 달력에 없는 날(예: 2월 30일)이나 자릿수가 틀린 계좌번호도 고치지 않는다.
- 영장의 '수색할 장소' 칸은 search_place 에 원문 그대로 넣는다. '별지 기재'라고 되어 있으면 place_refers_attachment 를
  true 로 하고, 문서 안에 별지(금융기관 목록 등)가 실제로 있을 때만 그 내용을 attachment_text 에 넣는다.
- 영장의 '거래정보등의 내용' 칸(없으면 '압수할 물건' 칸)은 warrant.info_scope 에, 요구서의 '요구하는 거래정보등의 내용'은
  requested_info 에 각각 원문 그대로 넣는다. 두 칸은 글자 하나가 판단을 바꾸므로 요약하거나 합치지 않는다.
- 명의인이 직접 쓴 '금융거래정보 제공 동의서'가 들어 있으면 consent 에 넣는다. 요청서 없이 동의서만 왔으면 doc_type 도 동의서로 한다.
- 법원·변호사회가 '사실조회', '조사의 촉탁'으로 보낸 문서는 doc_type 을 '사실조회 촉탁'으로 하고 warrant 는 null 로 둔다.
  '제출명령'이라고 적힌 문서만 제출명령이다.
- 요구서와 영장·동의서에 이름이 다르게 적혀 있으면 각각 적힌 그대로 둔다 (holder_name 은 요구서 기준)."""

RECHECK_SYSTEM = """아래 문서에서 지정한 항목만 다시 찾아라.
문서에 적힌 글자를 그대로 옮긴다. 정말 없으면 null 로 둔다. 추측하거나 지어내지 않는다."""


class Recheck(BaseModel):
    holder_id: Optional[str] = Field(None, description="명의인 이름 옆의 생년월일·주민번호 앞자리 (원문 그대로)")
    officer: Optional[Person] = Field(None, description="요구 기관 담당자 (원문 그대로)")
    supervisor: Optional[Person] = Field(None, description="요구 기관 책임자 (원문 그대로)")


def _complete(p: Optional[Person]) -> bool:
    return bool(p and p.name and p.position)


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s)


def _found_in(document: str, value: Optional[str], digits_only: bool = False) -> bool:
    """LLM 이 준 값이 원문에 실제로 있는가 (지어낸 값을 걸러낸다)."""
    if not value:
        return False
    if digits_only:
        d = _digits(value)
        return len(d) >= 6 and d in _digits(document)
    return value.replace(" ", "") in document.replace(" ", "")


def _recheck(document: str, info: RequestInfo) -> tuple[RequestInfo, dict]:
    need = []
    if not info.holder_id:
        need.append("holder_id(명의인 식별정보)")
    if not _complete(info.officer):
        need.append("officer(담당자 성명·직책)")
    if not _complete(info.supervisor):
        need.append("supervisor(책임자 성명·직책)")
    if not need:
        return info, {"input": 0, "output": 0}

    model = llm.chat().with_structured_output(Recheck, method="function_calling", include_raw=True)
    out = model.invoke([("system", RECHECK_SYSTEM), ("user", f"찾을 항목: {', '.join(need)}\n\n{document}")])
    got: Optional[Recheck] = out["parsed"]
    if got:
        update = {}
        if not info.holder_id and _found_in(document, got.holder_id, digits_only=True):
            update["holder_id"] = got.holder_id
        for key in ("officer", "supervisor"):
            p = getattr(got, key)
            if not _complete(getattr(info, key)) and _complete(p) and _found_in(document, p.name):
                update[key] = p
        info = info.model_copy(update=update)
    return info, llm.usage(out["raw"])


CONSENT_SYSTEM = """아래 문서에 첨부된 '금융거래정보 제공 동의서'의 내용만 옮겨라.
유효기간이 지났거나 내용이 틀려 보여도 적힌 그대로 옮긴다. 문서에 없는 칸은 null 로 둔다."""


def _recheck_consent(document: str, info: RequestInfo) -> tuple[RequestInfo, dict]:
    """동의서가 문서에 있는데 consent 가 비었으면 동의서만 다시 묻는다.
    (실무 사례에서 발견: 유효기간이 지난 동의서를 LLM 이 '해당 없음'으로 보고 통째로 빼먹어,
     보완 요청이어야 할 건이 '동의 없는 민간 요청 → 거부'로 바뀌던 문제)"""
    if info.consent is not None or "동의서" not in document:
        return info, {"input": 0, "output": 0}
    model = llm.chat().with_structured_output(Consent, method="function_calling", include_raw=True)
    out = model.invoke([("system", CONSENT_SYSTEM), ("user", document)])
    got: Optional[Consent] = out["parsed"]
    if got and got.holder_name:
        got.holder_name = re.sub(r"\s*\(.*?\)", "", got.holder_name).strip()   # '엄기한 (810101-…)' → '엄기한'
    if got and _found_in(document, got.holder_name):
        info = info.model_copy(update={"consent": got})
    return info, llm.usage(out["raw"])


def extract(document: str) -> tuple[RequestInfo, dict]:
    model = llm.chat().with_structured_output(RequestInfo, method="function_calling", include_raw=True)
    out = model.invoke([("system", SYSTEM), ("user", document)])
    if out["parsed"] is None:
        raise RuntimeError(f"항목 추출 실패: {out.get('parsing_error')}")
    info, u2 = _recheck(document, out["parsed"])
    info, u3 = _recheck_consent(document, info)
    u1 = llm.usage(out["raw"])
    return info, {k: u1[k] + u2[k] + u3[k] for k in u1}
