"""당행(가상은행) 정보와 계좌 원장 조회.

실제 업무에서는 요청서에 적힌 계좌번호를 계정계에서 조회해 '우리 은행 계좌인지, 명의인이 맞는지'를 본다.
여기서는 data/bank/bank.json 의 가상 원장으로 그 단계를 흉내 낸다.
"""
import json
import re
from functools import lru_cache

import config

PATH = config.ROOT / "data" / "bank" / "bank.json"


@lru_cache
def profile() -> dict:
    return json.loads(PATH.read_text(encoding="utf-8"))


def name() -> str:
    return profile()["name"]


def normalize(account: str) -> str:
    """'110 201 000101' · '110201000101' → '110-201-000101'. 숫자가 12자리가 아니면 적힌 그대로 둔다."""
    digits = re.sub(r"\D", "", account)
    return f"{digits[:3]}-{digits[3:6]}-{digits[6:]}" if len(digits) == 12 else account.strip()


def valid_format(account: str) -> bool:
    return re.fullmatch(profile()["account_pattern"], normalize(account)) is not None


def holder_of(account: str):
    """당행 계좌면 명의인 이름, 아니면 None."""
    return profile()["accounts"].get(normalize(account))


def mentions_bank(text: str) -> bool:
    return name() in (text or "").replace(" ", "")


def mentions_old_address(text: str) -> bool:
    t = (text or "").replace(" ", "")
    return any(k.replace(" ", "") in t for k in profile()["old_address_keys"])

