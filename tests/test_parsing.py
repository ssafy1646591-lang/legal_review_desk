"""LLM 출력 후처리 테스트 — LLM 없이 돌아간다."""
from pipeline.extract import _found_in
from pipeline.judge import CITE


def _ids(text: str) -> list[str]:
    return [c.strip(" []") for g in CITE.findall(text) for c in g.split(",")]


def test_citation_with_nested_brackets():
    assert _ids("제공할 수 있습니다. [근거: [금융실명법-4-1]]") == ["금융실명법-4-1"]


def test_citation_with_multiple_ids():
    assert _ids("[근거: 금융실명법-4-2, 금융실명법-4의3-1]") == ["금융실명법-4-2", "금융실명법-4의3-1"]


def test_recheck_value_must_exist_in_document():
    doc = "명의인: 김가상 (1990. 1. 1.생)\n담당자: 수사과 경위 이담당"
    assert _found_in(doc, "1990. 1. 1.", digits_only=True)        # 원문에 있는 값은 채택
    assert not _found_in(doc, "1985. 3. 15.", digits_only=True)   # 원문에 없는 값(지어낸 값)은 버림
    assert not _found_in(doc, "1990", digits_only=True)           # 숫자가 너무 짧으면 근거 부족
    assert _found_in(doc, "이담당")
    assert not _found_in(doc, "박지어")


def test_citation_respelled_only_when_unambiguous():
    from pipeline.judge import _respell
    allowed = {"금융실명법-4의3-2", "금융실명법-4-3", "금융실명법-4의2-2"}
    assert _respell("금융실명법-4-3-2", allowed) == "금융실명법-4의3-2"
    assert _respell("금융실명법-4-3", allowed) == "금융실명법-4-3"       # 원래 있는 id 는 그대로
    assert _respell("금융실명법-4-9-9", allowed) == "금융실명법-4-9-9"   # 없는 id 는 오류로 남김
