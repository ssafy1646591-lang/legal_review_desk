"""조문 데이터 — 불러오기, Vector DB(Chroma) 적재, 검색.

    python -m pipeline.laws      # 색인(한 번만, 조문을 새로 받았을 때 다시)
"""
import json
from functools import lru_cache

import chromadb

import config
from . import llm

COLLECTION = "laws"


@lru_cache
def load_all() -> dict[str, dict]:
    """data/laws/*.json 의 모든 조각을 {id: 조각} 으로."""
    records = {}
    for path in sorted(config.LAW_DIR.glob("*.json")):
        for r in json.loads(path.read_text(encoding="utf-8")):
            records[r["id"]] = r
    if not records:
        raise RuntimeError("조문이 없습니다. 먼저 python scripts/fetch_laws.py 를 실행하세요.")
    return records


def get(ids: list[str]) -> list[dict]:
    """규칙이 지목한 조문은 검색 없이 id 로 바로 꺼낸다."""
    laws = load_all()
    return [laws[i] for i in dict.fromkeys(ids) if i in laws]


def _collection():
    client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
    return client.get_or_create_collection(COLLECTION, metadata={"hnsw:space": "cosine"})


def build_index() -> int:
    records = list(load_all().values())
    texts = [f"{r['ref']}\n{r['text']}" for r in records]  # 조문 이름을 같이 넣어야 '제6조' 같은 검색이 잘 된다
    vectors = llm.embeddings().embed_documents(texts)
    client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
    try:
        client.delete_collection(COLLECTION)
    except Exception:
        pass
    col = _collection()
    col.add(ids=[r["id"] for r in records], documents=texts, embeddings=vectors,
            metadatas=[{"law": r["law"], "ref": r["ref"]} for r in records])
    return len(records)


def search(query: str, k: int = 4) -> list[dict]:
    """질문과 뜻이 가까운 조문 k 개."""
    col = _collection()
    if col.count() == 0:
        raise RuntimeError("색인이 비어 있습니다. 먼저 python -m pipeline.laws 를 실행하세요.")
    vec = llm.embeddings().embed_query(query)
    hit = col.query(query_embeddings=[vec], n_results=k)
    return get(hit["ids"][0])


if __name__ == "__main__":
    print(f"{build_index()}개 조각을 {config.CHROMA_DIR} 에 색인했습니다.")
