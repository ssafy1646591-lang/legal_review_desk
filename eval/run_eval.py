"""가상 요청서로 전체 흐름을 돌리고 정답(expected.json)과 비교한다.

    python -m eval.run_eval                  # 개발용 8건, 문서마다 3번 반복
    python -m eval.run_eval --set holdout    # 검증용 8건 (규칙을 고칠 때 보지 않은 문서)
    python -m eval.run_eval --repeat 1

LLM 은 같은 문서도 실행할 때마다 답이 조금씩 달라질 수 있다.
그래서 한 번 맞았다고 끝내지 않고 여러 번 돌려 '몇 번 중 몇 번 맞는가'를 본다.
결과는 화면에 찍고 eval/results.md (검증용은 results_holdout.md) 에도 저장한다.

개발용(dev) 문서는 틀린 사례를 보고 규칙·프롬프트를 고치는 데 쓴다. 그러면 그 문서에 맞춰질 수 있으므로,
고칠 때 보지 않은 검증용(holdout) 문서로 따로 잰다.
"""
import argparse
import json
from pathlib import Path

import config
from pipeline.checker import check_document

HERE = Path(__file__).resolve().parent
METRICS = ["판정", "근거", "누락", "인용"]
SETS = {"dev": (config.SAMPLE_DIR, "results.md", "개발용"),
        "holdout": (config.ROOT / "data" / "samples_holdout", "results_holdout.md", "검증용"),
        "cases": (config.ROOT / "data" / "samples_cases", "results_cases.md", "실무 사례")}


def score(out: dict, exp: dict) -> dict:
    return {
        "판정": out["verdict"] == exp["verdict"],
        "근거": out["basis_code"] == exp["basis"],
        "누락": sorted(out["missing_fields"]) == sorted(exp["missing"]),
        "인용": not out["opinion"]["invalid_citations"],
    }


def main(repeat: int, which: str) -> None:
    sample_dir, out_name, label = SETS[which]
    expected = json.loads((sample_dir / "expected.json").read_text(encoding="utf-8"))
    total = {m: 0 for m in METRICS}
    rows, secs, tokens, runs = [], [], [], 0
    for doc_id, exp in expected.items():
        text = (sample_dir / f"{doc_id}.txt").read_text(encoding="utf-8")
        hits, verdicts = {m: 0 for m in METRICS}, []
        for _ in range(repeat):
            out = check_document(text, doc_id)
            for m, ok in score(out, exp).items():
                hits[m] += ok
            verdicts.append(out["verdict"])
            secs.append(out["seconds"]["total"])
            tokens.append(sum(out["tokens"].values()))
            runs += 1
        for m in METRICS:
            total[m] += hits[m]
        cells = " | ".join(f"{hits[m]}/{repeat}" for m in METRICS)
        rows.append(f"| {doc_id} | {exp['verdict']} | {', '.join(sorted(set(verdicts)))} | {cells} |")
        print(f"{doc_id:<20} 정답={exp['verdict']:<8} 판정 {hits['판정']}/{repeat}")

    pct = lambda k: f"{k}/{runs} ({k / runs:.0%})"
    report = "\n".join([
        f"### 평가 결과 ({label}) — 가상 요청서 {len(expected)}건 × {repeat}회 = {runs}회 실행, 모델 {config.CHAT_MODEL}", "",
        f"- 판정 정확도: {pct(total['판정'])}",
        f"- 근거 유형 분류 정확도: {pct(total['근거'])}",
        f"- 누락 항목 탐지 정확도: {pct(total['누락'])}",
        f"- 인용 검증 통과(목록 밖 조문 인용 없음): {pct(total['인용'])}",
        f"- 건당 평균 처리 시간 {sum(secs) / runs:.1f}초, 평균 토큰 {sum(tokens) / runs:.0f}",
        "", "| 문서 | 정답 | 나온 판정 | 판정 | 근거 | 누락 | 인용 |", "|---|---|---|---|---|---|---|", *rows,
    ])
    (HERE / out_name).write_text(report + "\n", encoding="utf-8")
    print("\n" + report)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--set", choices=SETS, default="dev")
    args = ap.parse_args()
    main(args.repeat, args.set)
