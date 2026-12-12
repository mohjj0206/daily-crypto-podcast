"""主持人表情選擇對照：對話情境 → 現有可用的表情素材與說話／聆聽狀態。

只用倉庫實際存在的檔案（以 ls 核對，2026-12-11）：
- cat_vtober.mp4：以太喵說話動畫（VTuber）
- dor_vtober.mp4：比特汪說話動畫（檔名拼寫就是 dor_，不是 dog_）
- cat_shocked_react.mp4：以太喵驚訝反應
- dog_shocked_react.mp4：比特汪驚訝反應
- cat_think_nod_smug_ez.mp4：以太喵思考點頭／得意反應
- assets/generated/reusable/cat_laugh_react.mp4：以太喵大笑 3 秒（由
  cat_single.png 模型生成，2026-12-12 逐幀驗證通過，像真度完整保留；
  合成音已移除。可重用庫 assets/generated/＋MANIFEST.json，勿重生成）
- cat_single.png / dog_single.png：兩位主持人靜態單人圖（聆聽／待機用）
- avatar.png：雙主持人合併靜態圖（avatars.py 會左右切半當備援）

沒有的素材一律寫在 MISSING_EXPRESSIONS，不編造檔名；渲染端遇到缺素材
的情境就用說話／聆聽靜態狀態代替，嚴肅風險段落絕不用歡樂或驚訝表情。
"""

import os

# 經 ls 核對實際存在的表情素材；不要在這裡加入未經確認的檔名。
EXPRESSION_ASSETS = {
    "cat_talk": "cat_vtober.mp4",
    "dog_talk": "dor_vtober.mp4",
    "cat_shocked": "cat_shocked_react.mp4",
    "dog_shocked": "dog_shocked_react.mp4",
    "cat_nod_smug": "cat_think_nod_smug_ez.mp4",
    # H6：貓大笑反應（2026-12-12 模型生成測試通過，存入可重用庫）。
    "cat_laugh": "assets/generated/reusable/cat_laugh_react.mp4",
    "cat_still": "cat_single.png",
    "dog_still": "dog_single.png",
}

# 情境 → 主持人 → 說話／聆聽／反應素材。reaction 為 None 代表該情境沒有
# 專屬反應短片，渲染端只做說話／聆聽切換，不硬套不相關的反應。
HOST_EXPRESSION_MAP = {
    # 講冷笑話：說話者用說話動畫，另一位維持聆聽靜態；貓有大笑反應短片
    # （assets/generated/reusable/cat_laugh_react.mp4，2026-12-12 驗證通過），
    # 狗仍沒有對等素材。
    "joke": {
        "cat": {"speaking": "cat_vtober.mp4", "listening": "cat_single.png",
                "reaction": "assets/generated/reusable/cat_laugh_react.mp4"},
        "dog": {"speaking": "dor_vtober.mp4", "listening": "dog_single.png", "reaction": None},
    },
    # 被捧（判斷獲證據支持）：只有以太喵有點頭得意短片；比特汪沒有對等素材。
    "praised": {
        "cat": {"speaking": "cat_vtober.mp4", "listening": "cat_single.png",
                "reaction": "cat_think_nod_smug_ez.mp4"},
        "dog": {"speaking": "dor_vtober.mp4", "listening": "dog_single.png", "reaction": None},
    },
    # 被吐槽：沒有專屬反應短片，靠說話／聆聽切換與台詞呈現。
    "teased": {
        "cat": {"speaking": "cat_vtober.mp4", "listening": "cat_single.png", "reaction": None},
        "dog": {"speaking": "dor_vtober.mp4", "listening": "dog_single.png", "reaction": None},
    },
    # 驚訝：兩位都有驚訝反應短片。
    "surprised": {
        "cat": {"speaking": "cat_vtober.mp4", "listening": "cat_single.png",
                "reaction": "cat_shocked_react.mp4"},
        "dog": {"speaking": "dor_vtober.mp4", "listening": "dog_single.png",
                "reaction": "dog_shocked_react.mp4"},
    },
    # 嚴肅風險：沒有專屬嚴肅表情短片；只能用聆聽靜態，絕不套驚訝／得意／笑。
    "serious_risk": {
        "cat": {"speaking": "cat_vtober.mp4", "listening": "cat_single.png", "reaction": None},
        "dog": {"speaking": "dor_vtober.mp4", "listening": "dog_single.png", "reaction": None},
    },
    # 得意（先前判斷獲證據支持）：同被捧，只有以太喵有短片。
    "smug": {
        "cat": {"speaking": "cat_vtober.mp4", "listening": "cat_single.png",
                "reaction": "cat_think_nod_smug_ez.mp4"},
        "dog": {"speaking": "dor_vtober.mp4", "listening": "dog_single.png", "reaction": None},
    },
}

# 明確缺的素材（不要編造檔名；補素材前渲染端只能用說話／聆聽靜態代替）：
# - 冷笑話／大笑反應短片：貓已有（cat_laugh_react.mp4），狗還沒有。
# - 被吐槽反應短片：貓、狗都沒有。
# - 嚴肅風險專屬表情短片：貓、狗都沒有（只能用靜態聆聽，不可套歡樂表情）。
# - 得意／點頭反應短片：只有貓有（cat_think_nod_smug_ez.mp4），狗沒有。
MISSING_EXPRESSIONS = [
    {"scenario": "joke", "host": "dog", "missing": "冷笑話／大笑反應短片"},
    {"scenario": "teased", "host": "cat", "missing": "被吐槽反應短片"},
    {"scenario": "teased", "host": "dog", "missing": "被吐槽反應短片"},
    {"scenario": "serious_risk", "host": "cat", "missing": "嚴肅風險專屬表情短片"},
    {"scenario": "serious_risk", "host": "dog", "missing": "嚴肅風險專屬表情短片"},
    {"scenario": "praised", "host": "dog", "missing": "得意／點頭反應短片（只有貓有）"},
    {"scenario": "smug", "host": "dog", "missing": "得意／點頭反應短片（只有貓有）"},
]


def expression_for(scenario, host, *, speaking=True):
    """回傳某情境下某主持人應用的素材；缺專屬反應時如實標示，不編造檔名。"""
    entry = (HOST_EXPRESSION_MAP.get(str(scenario)) or {}).get(str(host)) or {}
    asset = entry.get("speaking") if speaking else entry.get("listening")
    reaction = entry.get("reaction")
    return {
        "scenario": str(scenario),
        "host": str(host),
        "speaking": bool(speaking),
        "asset": asset,
        "asset_exists": bool(asset) and os.path.isfile(asset),
        "reaction_asset": reaction,
        "reaction_exists": bool(reaction) and os.path.isfile(reaction),
        # 沒有專屬反應時，渲染端只用說話／聆聽切換；嚴肅情境絕不 fallback 到驚訝。
        "fallback": "speaking_or_listening_still_only",
    }


def speaking_asset_for(host):
    """主持人說話動畫檔名（純對照表查詢，不查檔案系統；存在與否由呼叫端
    用自己的 os 判斷，測試 mock 的就是呼叫端的 os）。"""
    return EXPRESSION_ASSETS.get("cat_talk" if host == "cat" else "dog_talk")


def reaction_asset_for(host, scenario="surprised"):
    """某情境的反應短片檔名；該情境沒有專屬短片時回傳 None，不編造檔名。
    存在與否由呼叫端用自己的 os 判斷。"""
    entry = (HOST_EXPRESSION_MAP.get(str(scenario)) or {}).get(str(host)) or {}
    return entry.get("reaction")
