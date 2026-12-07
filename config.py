"""프로젝트 전체에서 같이 쓰는 설정값."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")  # .env 에 GMS_KEY 를 넣어 둔다 (깃에 올리지 않음)

# SSAFY GMS 는 OpenAI 와 같은 모양의 API 다. 주소(base_url)만 바꿔 쓰면 된다.
GMS_BASE_URL = "https://gms.ssafy.io/gmsapi/api.openai.com/v1/"
CHAT_MODEL = os.getenv("CHAT_MODEL", "gpt-5.4-nano")
EMBED_MODEL = os.getenv("EMBED_MODEL", "text-embedding-3-small")

LAW_DIR = ROOT / "data" / "laws"
SAMPLE_DIR = ROOT / "data" / "samples"
CHROMA_DIR = ROOT / "data" / "chroma"
LOG_DIR = ROOT / "logs"


def gms_key() -> str:
    # 화면(streamlit)을 켜 둔 채로 .env 를 고쳐도 반영되게, 키를 쓸 때마다 다시 읽는다.
    load_dotenv(ROOT / ".env", override=True)
    key = os.getenv("GMS_KEY")
    if not key:
        raise RuntimeError(".env 파일에 GMS_KEY=발급받은_키 를 넣어 주세요 (.env.example 참고)")
    return key
