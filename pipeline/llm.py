"""GMS(SSAFY의 OpenAI 호환 API)에 연결하는 객체를 만든다."""
from langchain_openai import ChatOpenAI, OpenAIEmbeddings

import config


def chat() -> ChatOpenAI:
    return ChatOpenAI(model=config.CHAT_MODEL, api_key=config.gms_key(), base_url=config.GMS_BASE_URL)


def embeddings() -> OpenAIEmbeddings:
    return OpenAIEmbeddings(model=config.EMBED_MODEL, api_key=config.gms_key(), base_url=config.GMS_BASE_URL)


def usage(message) -> dict:
    """응답에 붙은 토큰 사용량 (비용 확인용)."""
    meta = getattr(message, "usage_metadata", None) or {}
    return {"input": meta.get("input_tokens", 0), "output": meta.get("output_tokens", 0)}
