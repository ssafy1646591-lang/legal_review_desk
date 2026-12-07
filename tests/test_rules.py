"""규칙 점검 테스트 — LLM 없이 돌아간다.  실행: pytest -q"""
from pipeline.rules import evaluate
from pipeline.schema import Deferral, Person, RequestInfo, Warrant


def base_warrant_request(**over) -> RequestInfo:
    data = dict(
        doc_type="압수수색검증영장", agency="○○경찰서", agency_type="경찰", request_date="2026-11-10",
        legal_basis_text=["형사소송법 제215조", "금융실명법 제4조 제1항 제1호"],
        holder_name="김가상", holder_id="900101", period_start="2026-01-01", period_end="2026-06-30",
        purpose="사기 피의사건 수사", requested_info="입출금 거래내역",
        officer=Person(name="이담당", position="경위"), supervisor=Person(name="박책임", position="경감"),
        warrant=Warrant(court="서울○○지방법원", issued_date="2026-11-03", valid_until="2026-11-17",
                        target_name="김가상", period_start="2026-01-01", period_end="2026-06-30"),
    )
    data.update(over)
    return RequestInfo(**data)


def test_valid_warrant_passes():
    r = evaluate(base_warrant_request())
    assert r.basis_code == "1호"
    assert r.verdict == "형식 요건 충족"
    assert r.missing_fields == []


def test_request_form_with_attached_warrant_is_first_item():
    # 실무 형태: 문서 종류는 '제공요구서'이고 영장은 사본으로 첨부
    r = evaluate(base_warrant_request(doc_type="금융거래정보 제공요구서"))
    assert r.basis_code == "1호"
    assert r.verdict == "형식 요건 충족"
    w = base_warrant_request().warrant.model_copy(update={"valid_until": "2026-11-05"})
    r = evaluate(base_warrant_request(doc_type="금융거래정보 제공요구서", warrant=w))
    assert any(c.name == "영장 유효기간" and c.status == "보완" for c in r.checks)


def test_police_letter_without_warrant_is_rejected():
    r = evaluate(base_warrant_request(doc_type="협조 공문", warrant=None, legal_basis_text=["수사 협조 요청"]))
    assert r.basis_code is None
    assert r.verdict == "거부 대상"


def test_expired_warrant_needs_fix():
    w = base_warrant_request().warrant.model_copy(update={"valid_until": "2026-11-05"})
    r = evaluate(base_warrant_request(warrant=w))
    assert r.verdict == "보완 요청"
    assert any(c.name == "영장 유효기간" and c.status == "보완" for c in r.checks)


def test_missing_supervisor_is_detected():
    r = evaluate(base_warrant_request(supervisor=None))
    assert r.missing_fields == ["담당자 및 책임자의 성명과 직책"]
    assert r.verdict == "보완 요청"


def test_period_outside_warrant_scope():
    r = evaluate(base_warrant_request(period_end="2026-09-30"))
    assert any(c.name == "요구 범위" and c.status == "보완" for c in r.checks)


def test_title_before_name_is_same_person():
    w = base_warrant_request().warrant.model_copy(update={"target_name": "피의자 김가상"})
    r = evaluate(base_warrant_request(warrant=w))
    assert any(c.name == "대상자 일치" and c.status == "통과" for c in r.checks)


def test_expiry_checked_even_if_doc_type_mislabeled():
    w = base_warrant_request().warrant.model_copy(update={"valid_until": "2026-11-05"})
    r = evaluate(base_warrant_request(doc_type="제출명령", warrant=w))
    assert any(c.name == "영장 유효기간" and c.status == "보완" for c in r.checks)


def test_target_mismatch():
    r = evaluate(base_warrant_request(holder_name="최다름"))
    assert any(c.name == "대상자 일치" and c.status == "보완" for c in r.checks)


def test_deferral_over_six_months_warns():
    r = evaluate(base_warrant_request(deferral=Deferral(requested=True, reason="증거 인멸 우려", months=9)))
    assert any(c.name == "통보 유예" and c.status == "주의" for c in r.checks)
    assert r.verdict == "형식 요건 충족"  # 주의는 판정을 바꾸지 않는다


def test_tax_office_request_is_second_item():
    r = evaluate(base_warrant_request(doc_type="금융거래정보 제공요구서", agency="○○세무서", agency_type="국세청·세무서",
                                      legal_basis_text=["국세징수법 제9조"], warrant=None))
    assert r.basis_code == "2호"


def test_audit_board_uses_paragraph_six():
    r = evaluate(base_warrant_request(doc_type="금융거래정보 제공요구서", agency="감사원", agency_type="감사원",
                                      legal_basis_text=["감사원법 제27조 제2항"], warrant=None))
    assert r.basis_code == "6항-감사원법"
    assert r.verdict == "형식 요건 충족"


def test_audit_board_stays_paragraph_six_even_if_warrant_slot_filled():
    # 평가에서 실제로 나온 오류: LLM 이 감사원 문서의 영장 칸을 채워 1호로 잘못 분류됨
    r = evaluate(base_warrant_request(doc_type="금융거래정보 제공요구서", agency="감사원", agency_type="감사원",
                                      legal_basis_text=["감사원법 제27조 제2항"]))
    assert r.basis_code == "6항-감사원법"


def test_court_production_order_itself_needs_no_attached_copy():
    # 검증용 문서에서 발견: 법원이 직접 보낸 제출명령인데 '영장 사본 없음'으로 보완 요청이 나옴
    r = evaluate(base_warrant_request(doc_type="제출명령", agency="○○지방법원", agency_type="법원",
                                      legal_basis_text=["금융실명법 제4조 제1항 제1호"], warrant=None))
    assert r.basis_code == "1호"
    assert r.verdict == "형식 요건 충족"


def test_agency_type_recovered_from_name():
    # 검증용 문서에서 발견: LLM 이 '정부공직자윤리위원회'를 '기타'로 분류해 거부 판정이 나옴
    r = evaluate(base_warrant_request(doc_type="금융거래정보 제공요구서", agency="정부공직자윤리위원회",
                                      agency_type="기타", legal_basis_text=["공직자윤리법 제8조 제5항"], warrant=None))
    assert r.basis_code == "6항-공직자윤리법"
