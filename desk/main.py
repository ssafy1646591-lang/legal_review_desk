"""검토 데스크 서버 (FastAPI).   uvicorn desk.main:app --port 8600

화면(frontend/)과 API 를 한 서버에서 같이 연다.
  GET  /api/requests                접수함 목록
  POST /api/requests                새 요청 등록 + 자동 검토
  GET  /api/requests/{id}           요청 상세 (원문, 검토 결과, 처리 이력)
  POST /api/requests/{id}/review    자동 검토 다시 실행
  POST /api/requests/{id}/decision  담당자 처리 (제공 완료 / 보완 요청 / 반려)
"""
from datetime import datetime, timedelta

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import config
from pipeline.checker import check_document

from . import store

app = FastAPI(title="금융거래정보 제공요청 검토 데스크")
store.init()


class NewRequest(BaseModel):
    text: str = Field(min_length=20, description="요청서 본문")


class Decision(BaseModel):
    status: str = Field(description="제공 완료 / 보완 요청 / 반려")
    note: str = Field("", max_length=500)


def _review(rid: int, text: str, key: str) -> None:
    try:
        result = check_document(text, key)
    except RuntimeError as e:  # 키·색인 누락 같은 준비 문제
        raise HTTPException(400, str(e))
    store.save_result(rid, result)


@app.get("/api/requests")
def list_requests():
    rows = store.list_requests()
    counts = {s: sum(r["status"] == s for r in rows) for s in store.STATUSES}
    today = datetime.now().strftime("%Y-%m-%d")
    open_rows = [r for r in rows if r["status"] in ("검토 대기", "검토 완료")]
    return {"items": rows, "counts": counts, "total": len(rows),
            "overdue": sum(r["due_date"] < today for r in open_rows), "model": config.CHAT_MODEL}


@app.post("/api/requests")
def create_request(body: NewRequest):
    now = datetime.now()
    rid = store.add_request(None, "직접 입력", now.strftime("%Y-%m-%d %H:%M"),
                            (now + timedelta(days=3)).strftime("%Y-%m-%d"), body.text)
    _review(rid, body.text, f"manual-{rid}")
    return {"id": rid}


@app.get("/api/requests/{rid}")
def get_request(rid: int):
    r = store.get_request(rid)
    if not r:
        raise HTTPException(404, "요청을 찾을 수 없습니다")
    return r


@app.post("/api/requests/{rid}/review")
def rerun(rid: int):
    r = store.get_request(rid)
    if not r:
        raise HTTPException(404, "요청을 찾을 수 없습니다")
    _review(rid, r["doc_text"], r["doc_key"] or f"manual-{rid}")
    return store.get_request(rid)


@app.post("/api/requests/{rid}/decision")
def decide(rid: int, body: Decision):
    r = store.get_request(rid)
    if not r:
        raise HTTPException(404, "요청을 찾을 수 없습니다")
    if not r["result"]:
        raise HTTPException(409, "자동 검토가 끝난 뒤에 처리할 수 있습니다")
    if body.status in ("보완 요청", "반려") and not body.note.strip():
        raise HTTPException(422, "보완 요청·반려는 사유를 적어야 합니다")
    try:
        store.decide(rid, body.status, body.note.strip())
    except ValueError as e:
        raise HTTPException(422, str(e))
    return store.get_request(rid)


app.mount("/scans", StaticFiles(directory=config.ROOT / "data" / "scans"), name="scans")
app.mount("/", StaticFiles(directory=config.ROOT / "frontend", html=True), name="frontend")
