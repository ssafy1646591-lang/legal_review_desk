"""3단계 — 규칙 점검 결과를 담당자가 읽을 검토 의견으로 쓴다 (근거 기반 생성).

LLM 은 판정을 바꾸지 못한다. 주어진 조문만 근거로 설명하고, 문장마다 [근거: id] 를 단다.
그 id 가 실제로 넘겨준 조문인지 코드로 다시 확인한다(인용 검증).
"""
import re

from . import llm
from .rules import RuleResult
from .schema import RequestInfo

SYSTEM = """너는 은행 금융거래정보 제공 담당자의 검토 의견 작성을 돕는다.
- 판정과 점검 결과는 이미 정해져 있다. 바꾸거나 새로 판단하지 않는다.
- 아래 [조문] 목록에 있는 내용만 근거로 쓴다. 목록에 없는 법이나 판례는 언급하지 않는다.
- 4~6문장, 문장마다 끝에 [근거: 조문id] 를 붙인다. 조문id 는 목록에 적힌 id 를 글자 그대로 복사한다
  (예: [근거: 금융실명법-4의3-1]. '4-3-1' 처럼 바꿔 쓰지 않는다).
- 보완이 필요하면 요청 기관에 무엇을 다시 받아야 하는지 구체적으로 적는다.
- 마지막 문장은 '최종 판단은 담당자가 원본 문서로 확인합니다.' 로 끝낸다."""

CITE = re.compile(r"\[근거:\s*((?:\[[^\]]*\]|[^\]])+)\]")


def _respell(cid: str, allowed: set[str]) -> str:
    """'금융실명법-4-3-2' 처럼 '의'를 빼고 쓴 id 를 '금융실명법-4의3-2' 로 되돌린다.

    조문 id 는 '법-조-항' 세 칸이라, 숫자가 네 칸이면 '조의N' 표기를 풀어 쓴 것으로만 읽힌다.
    그렇게 고친 id 가 목록에 딱 하나 있을 때만 바꾸고, 아니면 그대로 둬서 인용 오류로 잡히게 한다.
    """
    if cid in allowed:
        return cid
    hits = [a for a in allowed if a.replace("의", "-") == cid]
    return hits[0] if len(hits) == 1 else cid


def explain(info: RequestInfo, result: RuleResult, provisions: list[dict]) -> dict:
    law_block = "\n\n".join(f"[{p['id']}] {p['ref']}\n{p['text']}" for p in provisions)
    check_block = "\n".join(f"- {c.name}: {c.status} — {c.detail}" for c in result.checks)
    user = (f"[판정] {result.verdict}\n[근거 유형] {result.basis_label}\n[점검 결과]\n{check_block}\n\n"
            f"[요청 요약] 기관={info.agency}, 문서={info.doc_type}, 목적={info.purpose}\n\n[조문]\n{law_block}")
    msg = llm.chat().invoke([("system", SYSTEM), ("user", user)])
    allowed = {p["id"] for p in provisions}
    # '[근거: [금융실명법-4-1]]' 처럼 괄호를 겹쳐 쓰는 표기 차이는 정리하고, id 자체가 틀린 것만 잡는다.
    raw = [c.strip(" []") for group in CITE.findall(msg.content) for c in group.split(",")]
    text, cited = msg.content, []
    for c in raw:
        fixed = _respell(c, allowed)
        if fixed != c:
            text = text.replace(c, fixed)  # 화면에도 바른 id 로 보이게
        cited.append(fixed)
    return {
        "text": text,
        "cited": cited,
        "invalid_citations": [c for c in cited if c not in allowed],  # 목록에 없는 조문을 인용했다면 여기에 걸린다
        "usage": llm.usage(msg),
    }
