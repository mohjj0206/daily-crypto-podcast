"""縮圖以太喵表情選擇：依主題情緒選表情＋近幾支輪替避重複（Mo 2026-12-15）。

根因：縮圖一直用同一張托腮幀，四支連看表情姿勢完全相同。
素材：assets/thumb_expressions/<name>.jpg，共用主播庫已驗收片段抽幀，
同一基準圖衍生、同一隻貓；入庫前已固定裁切（原幀 1120x672 裁
x300-960/y105-672）避開兩側春聯與上方橫批的 AI 變形字區。

選擇邏輯（程式化、可重現，GitHub 上靠程式跑）：
1. 標題＋hook 關鍵字比對情緒對照表（依序優先：安全警告 > 大跌驚訝
   > 查帳 > 推估思考 > 上漲開心 > 監管嚴肅 > 升級好奇 > 重點指認）。
2. 每種情緒有候選表情清單；挑第一個不在近 3 支歷史裡的，
   連續影片不連用同一表情；全用過就回到清單第一個。
3. 歷史 assets/thumb_expression_history.json，workflow 以
   actions/cache 跨 run 保存；正式 render 才寫入，test 只讀。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

EXPRESSION_DIR = "assets/thumb_expressions"
HISTORY_PATH = "assets/thumb_expression_history.json"
RECENT_AVOID = 3

EXPRESSIONS = (
    "audit", "curious", "happy", "laugh", "nod", "normal",
    "point", "serious", "shocked", "thinking", "warn",
)

# 情緒 → (關鍵字, 候選表情依序)。順序即優先序：安全與大跌先於其他。
EMOTION_RULES = (
    ("warn", ("外洩", "被盜", "詐騙", "釣魚", "安全", "警告", "小心",
              "出事", "漏洞", "駭客", "假幣", "跑路"),
     ("warn", "serious", "shocked")),
    ("shocked", ("大跌", "暴跌", "失守", "跌破", "崩盤", "爆倉", "恐懼",
                 "血洗", "重挫", "跳水", "腰斬"),
     ("shocked", "serious", "thinking")),
    ("audit", ("查帳", "儲備", "審計", "財報", "證明", "託管", "帳目"),
     ("audit", "thinking", "serious")),
    ("thinking", ("推估", "預測", "會不會", "還是", "一個月後", "未來",
                  "目標價", "怎麼看", "誰表態"),
     ("thinking", "curious", "point")),
    ("happy", ("大漲", "新高", "突破", "暴漲", "流入", "利多", "反彈",
               "收紅", "創新高"),
     ("happy", "laugh", "nod")),
    ("serious", ("監管", "法案", "央行", "利率", "政策", "聽證", "裁決"),
     ("serious", "point", "normal")),
    ("curious", ("升級", "啟動", "上線", "是什麼", "新功能", "測試網",
                 "首度", "第一次"),
     ("curious", "point", "thinking")),
    ("point", ("重點", "關鍵", "注意", "必看", "真相"),
     ("point", "normal", "nod")),
)
DEFAULT_CANDIDATES = ("normal", "point", "curious", "nod")


def expression_path(name: str, base_dir: str = EXPRESSION_DIR) -> str:
    return os.path.join(base_dir, f"{name}.jpg")


def load_history(path: str = HISTORY_PATH) -> list:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def record_history(path: str, date_str: str, expression: str,
                   keep: int = 14) -> list:
    history = [h for h in load_history(path) if h.get("date") != date_str]
    history.append({"date": date_str, "expression": expression})
    history = history[-keep:]
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(history, ensure_ascii=False, indent=2),
                 encoding="utf-8")
    return history


def recent_expressions(history: list, count: int = RECENT_AVOID) -> list:
    names = [h.get("expression") for h in history if isinstance(h, dict)]
    return [n for n in names if n][-count:]


def emotion_for_text(text: str) -> tuple:
    """回傳 (情緒名, 候選表情清單)；無命中回傳 ('default', 預設清單)。"""
    haystack = str(text or "")
    for emotion, keywords, candidates in EMOTION_RULES:
        if any(kw in haystack for kw in keywords):
            return emotion, candidates
    return "default", DEFAULT_CANDIDATES


def choose_expression(text: str, history: list | None = None,
                      base_dir: str = EXPRESSION_DIR) -> dict:
    """依主題情緒選表情，避開近 RECENT_AVOID 支用過的。

    只選實際存在的素材檔；全缺時回傳 name=None，呼叫端 fallback
    既有 avatar.png，不擋片。
    """
    emotion, candidates = emotion_for_text(text)
    recent = recent_expressions(history or [])
    ordered = [c for c in candidates if c not in recent] + \
              [c for c in candidates if c in recent]
    for name in ordered:
        path = expression_path(name, base_dir)
        if os.path.isfile(path):
            return {"emotion": emotion, "expression": name, "path": path,
                    "recent_avoided": recent}
    return {"emotion": emotion, "expression": None, "path": None,
            "recent_avoided": recent}
