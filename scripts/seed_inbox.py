"""접수함에 가상 요청 42건 넣기.   python -m scripts.seed_inbox

- 문서 내용은 data/samples(개발용 8) + data/samples_holdout(검증용 8) + data/samples_cases(실무 사례 26)의 가상 요청서.
- 실무 사례(C로 시작)의 접수 경로는 data/samples_cases/cases.json 을 따른다 (법원 우편 포함).
- 스캔본이 있는 6건은 '스캔 문서'로 접수하고 원본 이미지를 붙인다 (글자는 이미 읽어 들였다고 가정).
- 영장·제출명령은 '전자영장 포털', 나머지 기관 요구서는 '전자 공문'으로 접수한 것으로 둔다.
- 앞의 10건은 지난 처리 이력까지 만든다 (자동 검토 → 담당자 처리). 처리 결과는 실제 자동 검토 판정을 따른다.
- 뒤의 6건은 아직 처리 전: 4건은 자동 검토만 끝난 상태, 2건은 검토 대기 상태로 둔다.
GMS 호출이 38번 일어난다 (건당 약 6~7초).
"""
from datetime import datetime, timedelta

import json

import config
from desk import store
from pipeline.checker import check_document

SCANS = config.ROOT / "data" / "scans"

# (문서 이름, 접수일) — 이미 처리한 건. 접수일은 문서 작성일 다음 날 정도로 둔다.
CLOSED = [
    ("01_영장_정상", "2026-11-11"), ("02_경찰_협조공문", "2026-11-20"), ("05_금감원_검사", "2026-11-12"),
    ("04_세무서_책임자누락", "2026-11-19"), ("07_감사원_표준양식", "2026-11-21"),
    ("H01_선관위_정치자금", "2026-11-24"), ("H02_국세청_상증법_기간누락", "2026-11-24"),
    ("H04_시청_지방세_인적사항누락", "2026-11-25"), ("H06_공직자윤리위", "2026-11-26"),
    ("H07_법원_제출명령", "2026-11-26"),
]
OPEN_REVIEWED = ["03_영장_유효기간만료", "06_영장_범위초과", "08_영장_통보유예", "H05_영장_대상자불일치"]
OPEN_WAITING = ["H03_금융정보분석원", "H08_영장_생명신체_유예"]

CASE_DIR = config.ROOT / "data" / "samples_cases"
CASE_META = json.loads((CASE_DIR / "cases.json").read_text(encoding="utf-8"))
CASES_CLOSED = [
    ("C01_영장_정상_계좌특정", "2026-11-27"), ("C24_채권추심업체_거부", "2026-11-28"), ("C08_압수장소_타행", "2026-11-28"),
    ("C15_동의서_보험사_정상", "2026-11-30"), ("C26_법원우편_사실조회", "2026-11-30"), ("C11_압수장소_별지첨부_정상", "2026-12-01"),
    ("C17_동의서_타금융회사앞", "2026-12-01"), ("C27_법원우편_제출명령_정상", "2026-12-02"), ("C23_세무서_요구서만으로_정상", "2026-12-02"),
]
CASES_WAITING = ["C05_날짜오기재_없는날짜", "C21_동의서_제공받을자불일치"]
CASES_OPEN = [k for k in CASE_META if k not in dict(CASES_CLOSED) and k not in CASES_WAITING]


def source(key):
    folder = {"H": "samples_holdout", "C": "samples_cases"}.get(key[0], "samples")
    return (config.ROOT / "data" / folder / f"{key}.txt").read_text(encoding="utf-8")


def channel_and_pages(key):
    pages = sorted(p.name for p in SCANS.glob(f"S{key}_p*.png"))
    if key.startswith("C"):
        return CASE_META[key]["channel"], pages
    if pages:
        return "스캔 문서", pages
    return ("전자영장 포털" if ("영장" in key or "제출명령" in key) else "전자 공문"), []


def add(key, received: datetime):
    ch, pages = channel_and_pages(key)
    return store.add_request(key, ch, received.strftime("%Y-%m-%d %H:%M"),
                             (received + timedelta(days=3)).strftime("%Y-%m-%d"), source(key), pages)


def first_issue(result):
    for c in result["checks"]:
        if c["status"] in ("거부", "보완"):
            return c["detail"]
    return ""


def main():
    store.init(reset=True)
    for n, (key, day) in enumerate(CLOSED + CASES_CLOSED):
        t = datetime.fromisoformat(day) + timedelta(hours=9, minutes=7 * n % 50)
        rid = add(key, t)
        result = check_document(source(key), key)
        store.save_result(rid, result, (t + timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M"))
        decision = {"형식 요건 충족": "제공 완료", "보완 요청": "보완 요청", "거부 대상": "반려"}[result["verdict"]]
        note = {"제공 완료": "형식 요건 확인 후 회신자료 제공", "보완 요청": f"요청 기관에 보완 요청: {first_issue(result)}",
                "반려": f"반려 사유 안내: {first_issue(result)}"}[decision]
        with store.conn() as c:   # 지난 처리 이력은 그때 시각으로 남긴다
            at = (t + timedelta(hours=4)).strftime("%Y-%m-%d %H:%M")
            c.execute("UPDATE requests SET status=?, updated_at=? WHERE id=?", (decision, at, rid))
            c.execute("INSERT INTO history (request_id, at, actor, action, note) VALUES (?,?,?,?,?)",
                      (rid, at, "담당자", decision, note))
        print(f"[처리 완료] {key}: {result['verdict']} → {decision}")

    now = datetime.now().replace(second=0, microsecond=0)
    for n, key in enumerate(OPEN_REVIEWED):
        t = now - timedelta(hours=30 - n * 6)
        rid = add(key, t)
        result = check_document(source(key), key)
        store.save_result(rid, result, (t + timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M"))
        print(f"[검토 완료] {key}: {result['verdict']}")
    for n, key in enumerate(CASES_OPEN):        # 최근 사흘 동안 들어온 실무 사례 (일부는 처리 기한이 지남)
        t = now - timedelta(hours=80 - n * 4)
        rid = add(key, t)
        result = check_document(source(key), key)
        store.save_result(rid, result, (t + timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M"))
        print(f"[검토 완료] {key}: {result['verdict']}")
    for n, key in enumerate(OPEN_WAITING + CASES_WAITING):
        add(key, now - timedelta(minutes=70 - n * 15))
        print(f"[검토 대기] {key}")


if __name__ == "__main__":
    main()
