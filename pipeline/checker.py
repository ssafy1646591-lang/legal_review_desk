"""전체 흐름: 추출(LLM) → 규칙 점검 → 조문 검색(RAG) → 검토 의견(LLM) → 로그."""
import json
import time
from dataclasses import asdict
from datetime import datetime

import config
from . import laws
from .extract import extract
from .judge import explain
from .rules import evaluate


def _mask(name):
    """로그에는 이름을 가린다. 홍길동 → 홍*동"""
    if not name:
        return name
    return name[0] + "*" * max(len(name) - 2, 1) + (name[-1] if len(name) > 2 else "")


def check_document(document: str, doc_id: str = "") -> dict:
    t0 = time.perf_counter()
    info, u1 = extract(document)
    t1 = time.perf_counter()

    result = evaluate(info, document)  # 원문도 넘겨 날짜 오기재를 코드로 한 번 더 본다

    # 규칙이 지목한 조문 + 문서에 적힌 법적 근거와 가까운 조문(벡터 검색)
    rule_refs = [r for c in result.checks for r in c.refs]
    query = " ".join(info.legal_basis_text) or (info.purpose or "") or document[:300]
    provisions = laws.get(rule_refs) + [p for p in laws.search(query) if p["id"] not in rule_refs]
    t2 = time.perf_counter()

    opinion = explain(info, result, provisions)
    t3 = time.perf_counter()

    out = {
        "doc_id": doc_id,
        "info": info.model_dump(),
        "basis_code": result.basis_code,
        "basis_label": result.basis_label,
        "verdict": result.verdict,
        "checks": [asdict(c) for c in result.checks],
        "missing_fields": result.missing_fields,
        "categories": result.categories,
        "provisions": provisions,
        "opinion": opinion,
        "seconds": {"extract": round(t1 - t0, 2), "rules+search": round(t2 - t1, 2),
                    "opinion": round(t3 - t2, 2), "total": round(t3 - t0, 2)},
        "tokens": {k: u1[k] + opinion["usage"][k] for k in ("input", "output")},
    }
    _log(out)
    return out


def _log(out: dict) -> None:
    config.LOG_DIR.mkdir(exist_ok=True)
    row = {
        "at": datetime.now().isoformat(timespec="seconds"),
        "doc_id": out["doc_id"],
        "agency": out["info"]["agency"],
        "holder": _mask(out["info"]["holder_name"]),  # 개인정보는 가려서 남긴다
        "basis": out["basis_code"],
        "verdict": out["verdict"],
        "missing": out["missing_fields"],
        "issues": [c["name"] for c in out["checks"] if c["status"] in ("보완", "거부")],  # 판정이 틀렸을 때 원인 추적용
        "invalid_citations": out["opinion"]["invalid_citations"],
        "seconds": out["seconds"]["total"],
        "tokens": out["tokens"],
    }
    with open(config.LOG_DIR / "runs.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
