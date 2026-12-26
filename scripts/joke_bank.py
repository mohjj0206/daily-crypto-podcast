"""笑話梗庫（Mo 2026-12-26）：種子梗輪替、標記用過防重複。

用法：pick_jokes(n, used_ids) 挑未用過的梗；用過後把 id 寫回
joke_bank.json 的 used 欄位（或外部 ledger），同一梗不重複用。
梗只是種子，寫稿時必須改寫扣當集主題，不可原句照抄硬塞。
"""
import json
from pathlib import Path

BANK_PATH = Path(__file__).with_name("joke_bank.json")


def load_bank(path=BANK_PATH):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def pick_jokes(n=3, used_ids=None, path=BANK_PATH):
    bank = load_bank(path)
    used = set(used_ids or []) | {j["id"] for j in bank if j.get("used")}
    fresh = [j for j in bank if j["id"] not in used]
    return (fresh or bank)[:n]


def mark_used(joke_ids, path=BANK_PATH):
    bank = load_bank(path)
    for j in bank:
        if j["id"] in set(joke_ids):
            j["used"] = True
    Path(path).write_text(json.dumps(bank, ensure_ascii=False, indent=1),
                          encoding="utf-8")
    return bank
