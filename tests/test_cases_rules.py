"""다양한 실무 사례 규칙 테스트 — LLM 없이 돌아간다.  실행: pytest -q

data/samples_cases 의 사례와 같은 상황을 양식 값으로 직접 만들어 규칙만 확인한다.
계좌·명의인은 data/bank/bank.json (가상은행 원장)에 있는 가상 값이다.
"""
from pipeline.categories import classify
from pipeline.rules import evaluate
from pipeline.schema import Consent, Person, RequestInfo, Warrant


def warrant_req(warrant=None, **over) -> RequestInfo:
    w = dict(court="서울○○지방법원", issued_date="2026-11-24", valid_until="2026-12-08", target_name="배정상",
             period_start="2026-03-01", period_end="2026-08-31", accounts=["110-733-889901"],
             info_scope="위 계좌의 입출금 거래내역", search_place="가상은행 본점 (서울특별시 중구 가상대로 100)",
             judge_seal="확인됨")
    w.update(warrant or {})
    data = dict(doc_type="금융거래정보 제공요구서", agency="○○경찰서 수사과", agency_type="경찰",
                request_date="2026-11-26", legal_basis_text=["형사소송법 제215조", "금융실명법 제4조 제1항 제1호"],
                holder_name="배정상", holder_id="880512-1******", period_start="2026-03-01", period_end="2026-08-31",
                purpose="사기 피의사건 수사", requested_info="위 계좌의 입출금 거래내역 및 상대 계좌 정보",
                accounts=["110-733-889901"], officer=Person(name="이담당", position="경위"),
                supervisor=Person(name="박책임", position="경감"), warrant=Warrant(**w))
    data.update(over)
    return RequestInfo(**data)


def consent_req(consent=None, **over) -> RequestInfo:
    c = dict(holder_name="문동의", recipient="가상생명보험 주식회사", provider="가상은행",
             scope="가상은행 계좌의 입출금 거래내역", purpose="보험금 지급 심사", refusal_notice=True,
             written_date="2026-11-20", valid_until="2026-12-31", signature="자필서명")
    c.update(consent or {})
    data = dict(doc_type="금융거래정보 제공요구서", agency="가상생명보험 주식회사 보상팀", agency_type="보험회사·민간기업",
                request_date="2026-11-27", legal_basis_text=["명의인 서면 동의"], holder_name="문동의",
                holder_id="860606-2******", purpose="보험금 지급 심사", requested_info="입출금 거래내역",
                accounts=["110-518-640052"], consent=Consent(**c))
    data.update(over)
    return RequestInfo(**data)


def status(r, name):
    return [c.status for c in r.checks if c.name == name]


def test_normal_warrant_with_ledger_account():
    r = evaluate(warrant_req())
    assert r.verdict == "형식 요건 충족"
    assert status(r, "계좌 확인") == ["통과"] and status(r, "수색 장소") == ["통과"]
    assert "영장" in r.checks[0].detail            # 영장이 있어야만 제공 가능하다는 설명


def test_name_differs_between_request_and_warrant():
    r = evaluate(warrant_req({"target_name": "정다은"}, holder_name="정다운", accounts=["110-305-118842"]))
    assert status(r, "대상자 일치") == ["보완"]


def test_account_typo_not_in_ledger_or_warrant():
    r = evaluate(warrant_req(accounts=["110-733-889910"]))
    assert status(r, "계좌 확인") == ["보완"]
    assert "당행에 없는" in r.checks[[c.name for c in r.checks].index("계좌 확인")].detail


def test_reversed_period_and_impossible_date():
    assert status(evaluate(warrant_req(period_start="2026-08-31", period_end="2026-03-01")), "날짜 확인") == ["보완"]
    assert status(evaluate(warrant_req({"issued_date": "2026-11-31"})), "날짜 확인") == ["보완"]


def test_blurred_judge_seal():
    assert evaluate(warrant_req({"judge_seal": "판독 불가"})).verdict == "보완 요청"


def test_search_place_other_bank_old_address_and_attachment():
    assert status(evaluate(warrant_req({"search_place": "△△은행 본점"})), "수색 장소") == ["보완"]
    old = evaluate(warrant_req({"search_place": "가상은행 본점 (서울특별시 중구 가상동 25-1)"}))
    assert status(old, "수색 장소") == ["주의"] and old.verdict == "형식 요건 충족"
    missing = evaluate(warrant_req({"search_place": "별지 기재와 같다", "place_refers_attachment": True}))
    assert status(missing, "수색 장소") == ["보완"]
    attached = evaluate(warrant_req({"search_place": "별지 기재와 같다", "place_refers_attachment": True,
                                     "attachment_text": "1. 가상은행 본점 2. △△은행 본점"}))
    assert status(attached, "수색 장소") == ["통과"]


def test_kinds_follow_exact_wording():
    assert classify("입출금 내역 및 거래 상대방 인적사항") == ["거래 내역"]          # 상대방 정보는 거래 내역에 딸림
    assert classify("접속 IP 주소") == ["접속 기록"]                               # IP '주소'는 명의인 정보가 아님
    assert classify("인적사항, 계좌 개설 서류, 거래내역, 접속 IP") == ["명의인 정보", "계좌 개설 자료", "거래 내역", "접속 기록"]


def test_requested_items_beyond_warrant_scope():
    r = evaluate(warrant_req(requested_info="입출금 거래내역 및 모바일뱅킹 접속 IP"))
    assert status(r, "요구 자료 범위") == ["보완"]
    assert r.categories == ["거래 내역", "접속 기록"]
    ok = evaluate(warrant_req({"info_scope": "입출금 거래내역 및 전자금융 접속 기록(IP)"},
                              requested_info="입출금 거래내역 및 모바일뱅킹 접속 IP"))
    assert status(ok, "요구 자료 범위") == ["통과"] and ok.verdict == "형식 요건 충족"


def test_consent_complete_and_each_defect():
    assert evaluate(consent_req()).verdict == "형식 요건 충족"
    assert evaluate(consent_req()).basis_code == "동의"
    r = evaluate(consent_req({"refusal_notice": False}))
    assert r.missing_fields == ["동의 거부권과 거부 시 불이익 안내"]
    assert status(evaluate(consent_req({"provider": "△△은행"})), "제공할 금융회사") == ["보완"]
    assert status(evaluate(consent_req({"valid_until": "2026-11-15"})), "동의서 유효기간") == ["보완"]
    assert status(evaluate(consent_req({"signature": "없음"})), "명의인 서명") == ["보완"]
    assert status(evaluate(consent_req({"holder_name": "문동이"})), "명의인 일치") == ["보완"]
    assert status(evaluate(consent_req(agency="가상캐피탈 주식회사")), "제공받을 자 일치") == ["보완"]


def test_police_may_use_consent_instead_of_warrant():
    r = evaluate(consent_req({"recipient": "○○경찰서"}, agency="○○경찰서 수사과", agency_type="경찰"))
    assert r.basis_code == "동의" and r.verdict == "형식 요건 충족"


def test_private_company_without_consent_is_rejected():
    r = evaluate(RequestInfo(
        doc_type="협조 공문", agency="가상신용정보 주식회사", agency_type="보험회사·민간기업",
        legal_basis_text=["채권의 공정한 추심에 관한 법률"], holder_name="박채무"))
    assert r.verdict == "거부 대상" and "동의" in r.checks[0].detail


def test_court_fact_inquiry_is_not_a_production_order():
    r = evaluate(RequestInfo(doc_type="사실조회 촉탁", agency="서울○○지방법원", agency_type="법원",
                             legal_basis_text=["민사소송법 제294조"], holder_name="한조회",
                             warrant=Warrant(court="서울○○지방법원")))   # LLM 이 영장 칸을 채워도 1호가 아님
    assert r.basis_code is None and r.verdict == "거부 대상"
    assert "제출명령" in r.checks[0].detail


def test_tax_office_without_basis_is_fix_not_reject():
    r = evaluate(RequestInfo(doc_type="금융거래정보 제공요구서", agency="○○세무서", agency_type="국세청·세무서",
                             request_date="2026-12-02", holder_name="임근거", holder_id="870815-1******",
                             period_start="2026-01-01", period_end="2026-11-30", purpose="체납 국세 징수",
                             requested_info="예금 잔액 및 입출금 거래내역",
                             officer=Person(name="국세무", position="조사관"), supervisor=Person(name="한책임", position="과장")))
    assert r.basis_code == "2호" and r.verdict == "보완 요청"
    assert r.missing_fields == ["요구의 법적 근거"]


def test_impossible_date_found_in_raw_text_even_if_llm_fixed_it():
    # LLM 이 '2026. 11. 31.'을 2026-11-30 으로 고쳐 옮겼다고 가정 → 원문 대조로 잡는다
    r = evaluate(warrant_req({"issued_date": "2026-11-30"}), document="발부일: 2026. 11. 31.\n판사 ○○○")
    assert status(r, "날짜 확인") == ["보완"]
    assert evaluate(warrant_req(), document="발부일: 2026. 11. 24.").verdict == "형식 요건 충족"


def test_names_with_id_in_parentheses_still_match():
    r = evaluate(warrant_req({"target_name": "배정상 (880512-1******)"}))
    assert status(r, "대상자 일치") == ["통과"]


def test_account_typo_found_in_raw_text_even_if_llm_fixed_it():
    doc = "6. 대상 계좌: 가상은행 110-733-889910\n개설은행·계좌번호: 가상은행 110-733-889901\n영장번호: 2026-9901"
    r = evaluate(warrant_req(), document=doc)   # LLM 은 두 번호를 모두 맞는 번호로 옮겼다고 가정
    assert status(r, "계좌 확인") == ["보완"]


def test_other_bank_accounts_in_text_are_not_flagged():
    doc = "대상 계좌: 가상은행 110-733-889901\n[별지] 2. △△은행 본점 — 피의자 계좌 333-444-555666"
    assert status(evaluate(warrant_req(), document=doc), "계좌 확인") == ["통과"]


def test_missing_attachment_found_in_raw_text():
    doc = "압수·수색·검증을 요하는 사유: 별지 기재와 같다\n압수·수색·검증할 장소, 물건 등: 별지 기재와 같다\n판사 ○○○"
    r = evaluate(warrant_req(), document=doc)      # LLM 이 장소를 당행으로 채웠다고 가정
    assert status(r, "수색 장소") == ["보완"]
    ok = evaluate(warrant_req(), document=doc + "\n[별지] 압수·수색·검증할 장소 및 물건\n1. 가상은행 본점")
    assert status(ok, "수색 장소") == ["통과"]
