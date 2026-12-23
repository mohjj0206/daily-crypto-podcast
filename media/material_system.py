"""素材系統共用規則（Mo 2026-12-18 素材系統重整）。

唯一素材資料庫 = 加密 media_library（收集流程每天多次累積）；
scene_library/pinned 只當種子備援。即時網路找只補缺、補到入庫。
本模組放跨線共用、無副作用的規則：授權白名單、收集主題中文
關鍵字展開、跨集重疊率量測與閘門、各線版型歷史路徑。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

# 授權白名單：白名單外（review_required/blocked/未確認）不上片。
LICENSE_WHITELIST_PREFIXES = (
    "pixabay", "cc0", "cc by", "public domain", "wikimedia",
    "pexels", "unsplash",
)
LICENSE_BLOCKED_STATUSES = {"blocked", "review_required", "unknown", ""}


def license_allowed(license_name: str, license_status: str = "") -> bool:
    status = str(license_status or "").strip().lower()
    if status in ("blocked", "review_required"):
        return False
    name = str(license_name or "").strip().lower()
    if not name or name in ("未確認", "unknown"):
        return False
    return any(name.startswith(p) for p in LICENSE_WHITELIST_PREFIXES)


# 收集主題（英文查詢/tags）-> 中文關鍵字：日報旁白是中文，收集庫
# 素材必須帶中文語意標籤才配得上內容，否則收了也用不到（根源之一）。
ZH_KEYWORD_MAP = {
    "central bank": ["央行", "中央銀行", "利率", "升息", "降息"],
    "european central bank": ["歐洲央行", "ECB", "法蘭克福"],
    "bank of england": ["英格蘭銀行", "英國央行", "倫敦"],
    "bank of japan": ["日本央行", "日本銀行", "東京", "植田"],
    "federal reserve": ["聯準會", "美聯儲", "華許"],
    "taiwan": ["台灣", "台北", "台股"],
    "taipei": ["台北", "台灣", "台北101"],
    "semiconductor": ["半導體", "晶片", "台積電"],
    "hardware wallet": ["冷錢包", "硬體錢包", "錢包"],
    "seed phrase": ["助記詞", "冷錢包", "備份"],
    "cryptocurrency exchange": ["交易所", "交易", "買幣"],
    "trading screen": ["盤面", "行情", "交易螢幕", "價格"],
    "stock market": ["股市", "美股", "盤面", "行情"],
    "wall street": ["華爾街", "紐約", "美股"],
    "mining": ["挖礦", "礦工", "礦場", "算力"],
    "data center": ["資料中心", "伺服器", "算力"],
    "power plant": ["電力", "能源", "發電"],
    "gold": ["黃金", "金價"],
    "oil": ["油價", "原油", "能源"],
    "dollar": ["美元", "美金"],
    "bond": ["債券", "殖利率", "公債"],
    "inflation": ["通膨", "物價"],
    "payment": ["支付", "付款", "轉帳"],
    "stablecoin": ["穩定幣", "泰達幣", "USDT"],
    "etf": ["ETF", "機構資金", "基金"],
    "capitol": ["國會", "美國國會"],
    "white house": ["白宮"],
    "saylor": ["塞勒", "Saylor", "微策略"],
    "vitalik": ["Vitalik", "以太坊創辦人"],
    "tom lee": ["Tom Lee", "BitMine"],
    "warsh": ["華許", "聯準會主席"],
    "piggy bank": ["存錢筒", "儲蓄", "定投"],
    "queue": ["排隊", "隊列", "等待"],
    "moving house": ["搬家", "搬運", "轉移"],
    "padlock": ["鎖頭", "鑰匙", "安全", "保管"],
    "wallet": ["錢包", "保管"],
    "bank": ["銀行"],
    "city skyline": ["城市", "金融區"],
    "chart": ["走勢圖", "K線", "盤面"],
    "candlestick": ["K線", "走勢"],
    "volatility": ["波動", "震盪", "恐慌"],
    "security": ["安全", "資安"],
    "smartphone": ["手機", "App", "操作"],
    "atm": ["提款機", "銀行", "入金"],
    "convenience store": ["超商", "繳費", "入金"],
}

# editorial_group -> (categories, 中文關鍵字)
GROUP_MAP = {
    "Bitcoin and mining": (["mining","bitcoin","spot_longterm"], ["比特幣挖礦", "礦場", "算力"]),
    "Ethereum and DeFi": (["ethereum","ethereum_tech"], ["以太坊", "質押", "DeFi"]),
    "Major altcoins": (["altcoin","market_price"], ["山寨幣", "索拉納"]),
    "Stablecoins and payments": (["stablecoin","market_price"], ["穩定幣", "支付", "轉帳"]),
    "Exchange and market structure": (["exchange", "market","market_price","sentiment"],
                                      ["交易所", "盤面", "行情"]),
    "Derivatives and risk": (["leverage_risk","sentiment"], ["槓桿", "期貨", "清算", "風險"]),
    "Infrastructure and security": (["infrastructure","ethereum_tech","tech_stocks"], ["資料中心", "安全", "網路"]),
    "Funds and regulation": (["etf", "regulation","regulation_us"], ["ETF", "監管", "機構"]),
    "Macro economy and cross assets": (["macro", "central_bank"],
                                       ["宏觀", "央行", "利率", "黃金", "美元"]),
    "Visual transitions": (["transition"], ["數據流", "網路"]),
    "Central banks and institutions": (["central_bank", "entity_specific"],
                                       ["央行", "利率"]),
    "Taiwan scenes": (["taiwan","asia_market","tech_stocks"], ["台灣", "台北", "台股", "半導體"]),
    "Exchange and cold wallet practice": (["wallet", "exchange","spot_longterm"],
                                          ["冷錢包", "交易所", "助記詞"]),
    "Onchain mining and energy": (["mining", "energy"],
                                  ["礦場", "電力", "鏈上"]),
    "Macro markets": (["macro"], ["美股", "債券", "黃金", "油價", "美元"]),
    "Life metaphors": (["metaphor","spot_longterm","closing"], ["存錢", "排隊", "搬家", "鎖頭"]),
    "Vertical shorts": (["vertical"], ["直式", "手機"]),
    "crypto_founders": (["person", "entity_specific"], ["創辦人"]),
    "silicon_valley": (["startup","tech_stocks"], ["矽谷", "新創"]),
    "crypto_history": (["history","bitcoin"], ["歷史", "早期"]),
    "finance_security": (["infrastructure"], ["資料中心", "安全"]),
    "daily_entities_real_photos": (["entity_specific"], ["機構", "人物"]),
    "named_people": (["person", "entity_specific"], ["人物"]),
    "central_bank_buildings": (["central_bank", "entity_specific"],
                               ["央行", "利率"]),
    "taiwan_landmarks": (["taiwan","asia_market"], ["台灣", "台北"]),
}


def zh_keywords_for(*texts: str) -> list[str]:
    hay = " ".join(str(t or "") for t in texts).lower()
    out: list[str] = []
    for en, zh in ZH_KEYWORD_MAP.items():
        if en in hay:
            for k in zh:
                if k not in out:
                    out.append(k)
    return out


def exclude_same_day(history: list[dict] | None,
                     today_str: str | None) -> list[dict]:
    """排除同日 history entry（2026-12-19 日報二次擋下根因）。

    history 在正式 render 時、publish gate 裁決前就寫入並經
    actions/cache 跨 run 保存；同日被 gate 擋下未公開的嘗試會成為
    「近 3 集」之一，重跑等於跟自己未公開的嘗試比 overlap，越重跑
    越擋。overlap 語意是跟已公開的前集比，同日嘗試不計入（門檻
    不變）。today_str 為空時原樣回傳（舊呼叫端行為不變）。
    """
    hist = list(history or [])
    if not today_str:
        return hist
    return [h for h in hist if str(h.get("date") or "") != str(today_str)]


def overlap_rate(current, history: list[dict], key: str,
                 recent: int = 3, exclude_date: str | None = None) -> float:
    """本集項目與近 recent 集的交集比例（0..1）。

    exclude_date：同日未公開嘗試不計入（見 exclude_same_day）。
    """
    cur = [str(c) for c in (current or []) if str(c)]
    if not cur:
        return 0.0
    past: set[str] = set()
    for entry in exclude_same_day(history, exclude_date)[-recent:]:
        past.update(str(v) for v in entry.get(key) or [])
    if not past:
        return 0.0
    return sum(1 for c in cur if c in past) / len(cur)


# 重疊閘門門檻：素材近 3 集重用 >25% 或版型 combo 重用 >60%
# 擋公開（test 只警告由上層裁決）。實體專屬素材偶爾重用合理，
# 故素材門檻不設零；版型 34 種可輪，>60% 代表固定版型。
ASSET_OVERLAP_MAX = 0.25
PRESENTATION_OVERLAP_MAX = 0.60


def overlap_gate_reasons(asset_ids, combos, asset_history=None,
                         presentation_history=None,
                         today_str: str | None = None) -> list[str]:
    reasons = []
    a = overlap_rate(asset_ids, asset_history or [], "asset_ids",
                     exclude_date=today_str)
    if a > ASSET_OVERLAP_MAX:
        reasons.append(
            f"asset_overlap_too_high:{a:.2f}>{ASSET_OVERLAP_MAX}")
    p = overlap_rate(combos, presentation_history or [], "combos",
                     exclude_date=today_str)
    if p > PRESENTATION_OVERLAP_MAX:
        reasons.append(
            f"presentation_overlap_too_high:{p:.2f}>"
            f"{PRESENTATION_OVERLAP_MAX}")
    return reasons


def line_history_path(line: str) -> Path:
    """各線版型歷史檔（日報沿用既有檔，其餘分線不互相污染）。"""
    env = os.environ.get(f"PRESENTATION_HISTORY_{line.upper()}_PATH")
    if env:
        return Path(env)
    if line == "daily":
        return Path(os.environ.get(
            "PRESENTATION_HISTORY_PATH",
            "assets/presentation_history.json"))
    return Path(f"assets/presentation_history_{line}.json")


def load_line_history(line: str) -> list[dict]:
    try:
        data = json.loads(line_history_path(line).read_text(
            encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def record_line_history(line: str, date_str: str, combos: list[str],
                        keep: int = 40) -> list[dict]:
    history = [h for h in load_line_history(line)
               if h.get("date") != date_str]
    history.append({"date": date_str, "combos": list(combos)})
    history = history[-keep:]
    path = line_history_path(line)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(history, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    return history
