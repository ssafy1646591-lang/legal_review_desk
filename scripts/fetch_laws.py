"""국가법령정보센터에서 필요한 조문만 내려받아 data/laws/*.json 으로 저장한다.

    python scripts/fetch_laws.py

- 법령 원문은 저작권 보호 대상이 아니라서(저작권법 제7조) 그대로 저장해도 된다.
- 조문은 '항' 단위로 쪼갠다. 검색 결과를 "금융실명법 제4조 제2항"처럼 정확히 인용하기 위해서다.
- 수집 시점의 시행일(efYd)을 함께 저장해서, 나중에 법이 바뀌었는지 확인할 수 있게 한다.
"""
import json
import re
import sys
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "data" / "laws"
BASE = "https://www.law.go.kr"
HEADERS = {"User-Agent": "Mozilla/5.0 (portfolio study project)"}

# 수집할 법령과 조문 번호. "4의2" 는 제4조의2 를 뜻한다.
TARGETS = [
    {"law": "금융실명거래및비밀보장에관한법률", "short": "금융실명법", "articles": ["4", "4의2", "4의3"]},
    {"law": "형사소송법", "short": "형사소송법", "articles": ["114", "215"]},
    {"law": "상속세및증여세법", "short": "상속세및증여세법", "articles": ["83"]},
    {"law": "감사원법", "short": "감사원법", "articles": ["27"]},
    {"law": "정치자금법", "short": "정치자금법", "articles": ["52"]},
    {"law": "공직자윤리법", "short": "공직자윤리법", "articles": ["8"]},
    {"law": "특정금융거래정보의보고및이용등에관한법률", "short": "특정금융정보법", "articles": ["13"]},
    {"law": "과세자료의제출및관리에관한법률", "short": "과세자료제출법", "articles": ["6"]},
    # 명의인 동의서의 필수 기재사항(제8조 제1항)과 동의 확인 방법(제2항)
    {"law": "금융실명거래및비밀보장에관한법률시행령", "short": "금융실명법시행령", "articles": ["8"]},
]

CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"


def find_law_ids(law_name: str) -> tuple[str, str]:
    """법령 이름 주소 페이지에서 lsiSeq(법령 일련번호)와 efYd(시행일)를 찾는다."""
    html = requests.get(f"{BASE}/법령/{law_name}", headers=HEADERS, timeout=20).text
    seq = re.search(r"lsiSeq\s*:\s*'(\d+)'", html)
    ef = re.search(r"efYd\s*=\s*'(\d{8})'", html)
    if not seq or not ef:
        raise RuntimeError(f"{law_name}: 법령 번호를 찾지 못했습니다")
    return seq.group(1), ef.group(1)


def fetch_body(lsi_seq: str, ef_yd: str) -> str:
    """조문 전체가 들어 있는 HTML을 받아온다."""
    data = {"lsiSeq": lsi_seq, "efYd": ef_yd, "chrClsCd": "010202", "ancYnChk": "0"}
    return requests.post(f"{BASE}/LSW/lsInfoR.do", data=data, headers=HEADERS, timeout=20).text


def article_anchor(no: str) -> str:
    """'4의2' → 'J4:2', '215' → 'J215:0' (국가법령정보센터 HTML의 조문 앵커 이름)"""
    main, _, sub = no.partition("의")
    return f"J{main}:{sub or 0}"


def parse_article(soup: BeautifulSoup, no: str) -> tuple[str, list[str]]:
    """조문 하나를 찾아 (조문 제목, 문단 목록)을 돌려준다."""
    anchor = soup.find("a", attrs={"name": article_anchor(no)})
    if anchor is None:
        raise RuntimeError(f"제{no}조를 찾지 못했습니다")
    group = anchor.find_next_sibling("div", class_="pgroup")
    paras = []
    for p in group.select("div.lawcon p"):
        text = re.sub(r"\s+", " ", p.get_text(" ", strip=True)).strip()
        if text:
            paras.append(text)
    label = group.select_one("span.bl label")
    title = re.sub(r"\s+", " ", label.get_text(strip=True)) if label else f"제{no}조"
    # 첫 문단 앞에 붙은 조문 제목은 떼어낸다.
    if paras and paras[0].startswith(title):
        paras[0] = paras[0][len(title):].strip()
    return title, paras


def split_paragraphs(paras: list[str]) -> list[tuple[str, str]]:
    """문단 목록을 항(①②…) 단위로 묶는다. 항이 없는 조문은 통째로 하나."""
    chunks, current_no, buf = [], "", []
    for line in paras:
        if line[0] in CIRCLED:
            if buf:
                chunks.append((current_no, "\n".join(buf)))
            current_no, buf = str(CIRCLED.index(line[0]) + 1), [line]
        else:
            buf.append(line)
    if buf:
        chunks.append((current_no, "\n".join(buf)))
    return chunks


def main() -> None:
    """python scripts/fetch_laws.py [법령 약칭 …]  — 약칭을 주면 그 법령만 다시 받는다."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    only = set(sys.argv[1:])
    total = 0
    for t in TARGETS:
        if only and t["short"] not in only:
            continue
        lsi_seq, ef_yd = find_law_ids(t["law"])
        soup = BeautifulSoup(fetch_body(lsi_seq, ef_yd), "html.parser")
        records = []
        for no in t["articles"]:
            title, paras = parse_article(soup, no)
            for hang, text in split_paragraphs(paras):
                ref = f"{t['short']} {title.split('(')[0]}" + (f" 제{hang}항" if hang else "")
                records.append({
                    "id": f"{t['short']}-{no}-{hang or 0}",
                    "law": t["short"], "article": title, "paragraph": hang,
                    "ref": ref, "text": text, "effective_date": ef_yd,
                    "source": f"{BASE}/법령/{t['law']}",
                })
        path = OUT_DIR / f"{t['short']}.json"
        path.write_text(json.dumps(records, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{t['short']:<14} 시행 {ef_yd}  조문 {len(t['articles'])}개 → {len(records)}개 조각")
        total += len(records)
        time.sleep(1)  # 서버에 부담을 주지 않도록 천천히
    print(f"완료: {total}개 조각을 {OUT_DIR} 에 저장했습니다.")


if __name__ == "__main__":
    sys.exit(main())
