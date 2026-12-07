"""접수함 저장소 (SQLite).

requests : 접수된 요청 1건 = 1행. 검토 결과(result_json)는 자동 검토를 돌린 뒤에 채운다.
history  : 누가 언제 무엇을 했는지. 수정·삭제 없이 쌓기만 한다 (감사 추적).
"""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime

import config

DB_PATH = config.ROOT / "desk.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_key       TEXT,                 -- 가상 문서 이름 (예: 01_영장_정상). 직접 등록하면 manual-n
    channel       TEXT NOT NULL,        -- 접수 경로: 전자영장 포털 / 스캔 문서 / 직접 입력
    received_at   TEXT NOT NULL,        -- 접수 일시 'YYYY-MM-DD HH:MM'
    due_date      TEXT NOT NULL,        -- 처리 목표일 (가상 설정: 접수일 + 3일)
    doc_text      TEXT NOT NULL,        -- 요청서 본문 (스캔본은 글자를 읽어 들인 상태로 가정)
    scan_pages    TEXT,                 -- 원본 스캔 이미지 파일 이름 목록 (JSON)
    status        TEXT NOT NULL,        -- 검토 대기 / 검토 완료 / 제공 완료 / 보완 요청 / 반려
    verdict       TEXT,                 -- 자동 검토 판정 (규칙이 낸 값)
    agency        TEXT,
    holder        TEXT,                 -- 목록에는 가린 이름만 저장 (김*상)
    result_json   TEXT,
    updated_at    TEXT
);
CREATE TABLE IF NOT EXISTS history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id  INTEGER NOT NULL REFERENCES requests(id),
    at          TEXT NOT NULL,
    actor       TEXT NOT NULL,          -- 시스템 / 담당자
    action      TEXT NOT NULL,
    note        TEXT
);
"""

STATUSES = ["검토 대기", "검토 완료", "제공 완료", "보완 요청", "반려"]


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


@contextmanager
def conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init(reset: bool = False) -> None:
    if reset and DB_PATH.exists():
        DB_PATH.unlink()
    with conn() as c:
        c.executescript(SCHEMA)


def mask(name):
    """개인정보는 화면 목록에서 가린다. 홍길동 → 홍*동"""
    if not name:
        return None
    return name[0] + "*" * max(len(name) - 2, 1) + (name[-1] if len(name) > 2 else "")


def add_request(doc_key, channel, received_at, due_date, doc_text, scan_pages=None) -> int:
    with conn() as c:
        cur = c.execute(
            "INSERT INTO requests (doc_key, channel, received_at, due_date, doc_text, scan_pages, status, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (doc_key, channel, received_at, due_date, doc_text, json.dumps(scan_pages or [], ensure_ascii=False),
             "검토 대기", received_at))
        rid = cur.lastrowid
        c.execute("INSERT INTO history (request_id, at, actor, action, note) VALUES (?,?,?,?,?)",
                  (rid, received_at, "시스템", "접수", channel))
    return rid


def save_result(rid: int, result: dict, at: str | None = None) -> None:
    at = at or now()
    info = result["info"]
    with conn() as c:
        c.execute("UPDATE requests SET status='검토 완료', verdict=?, agency=?, holder=?, result_json=?, updated_at=?"
                  " WHERE id=?",
                  (result["verdict"], info.get("agency"), mask(info.get("holder_name")),
                   json.dumps(result, ensure_ascii=False), at, rid))
        c.execute("INSERT INTO history (request_id, at, actor, action, note) VALUES (?,?,?,?,?)",
                  (rid, at, "시스템", "자동 검토", f"판정: {result['verdict']} · {result['seconds']['total']}초"))


def decide(rid: int, status: str, note: str, actor: str = "담당자") -> None:
    if status not in ("제공 완료", "보완 요청", "반려"):
        raise ValueError("처리 결과는 제공 완료 / 보완 요청 / 반려 중 하나")
    at = now()
    with conn() as c:
        c.execute("UPDATE requests SET status=?, updated_at=? WHERE id=?", (status, at, rid))
        c.execute("INSERT INTO history (request_id, at, actor, action, note) VALUES (?,?,?,?,?)",
                  (rid, at, actor, status, note))


def list_requests() -> list[dict]:
    with conn() as c:
        rows = c.execute("SELECT id, doc_key, channel, received_at, due_date, status, verdict, agency, holder, "
                         "json_extract(result_json, '$.basis_label') AS basis_label "
                         "FROM requests ORDER BY received_at DESC, id DESC").fetchall()
    return [dict(r) for r in rows]


def get_request(rid: int) -> dict | None:
    with conn() as c:
        r = c.execute("SELECT * FROM requests WHERE id=?", (rid,)).fetchone()
        if not r:
            return None
        hist = c.execute("SELECT at, actor, action, note FROM history WHERE request_id=? ORDER BY id", (rid,)).fetchall()
    d = dict(r)
    d["scan_pages"] = json.loads(d["scan_pages"] or "[]")
    d["result"] = json.loads(d.pop("result_json")) if d.get("result_json") else None
    d["history"] = [dict(h) for h in hist]
    return d
