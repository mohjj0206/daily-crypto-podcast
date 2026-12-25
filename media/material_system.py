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


# ---------------------------------------------------------------------------
# 素材視覺多樣性（Mo 2026-12-25）
#
# 證據：2026-12-25 日報 scene_plan 41 幕中 25 幕素材 title/tags 含
# bitcoin、19/20 幕同標題 "coins bitcoin magnifying glass"，視覺疲勞。
# 根因不是單一 asset_id 重複（那已有去重），而是「不同 asset_id、
# 同一視覺主體」從未被擋：旁白幾乎每幕都提比特幣，比特幣圓圖靠
# 泛用詞命中每幕都贏；cards_disabled 保底又依庫存順序拿未用素材，
# 庫存偏比特幣圓圖就整段都是圓圖。
#
# 規則（程式化，不靠臨場判斷）：
# 1. 每個素材依 title/keywords/entities/categories 分一個視覺主體
#    （visual_subject），同片任一主體 <=25% 幕、相鄰幕不重複主體。
# 2. 比特幣圓圖（bitcoin_coin）最嚴：只准旁白明確講比特幣本身
#    （比特幣本身/中本聰/總量/減半/創世區塊/實體幣…）且無更具體
#    素材時用；播報其他主題能配其他素材就不用圓圖——加密貨幣
#    不只有比特幣圖。單提「比特幣價格/ETF 買比特幣」不算講本身。
# 3. 旁白有具體對象時先配具體對象素材（ETF->華爾街/交易所、
#    礦機->礦場、貿易->港口/白宮…），優先於泛 bitcoin。
# ---------------------------------------------------------------------------

VISUAL_SUBJECT_MAX_SHARE = 0.25

# 主體判定標記（順序即優先序：具體場景先於泛比特幣圓圖；
# 例 "bitcoin mining farm" 是礦場不是圓圖、"bitcoin exchange
# trading screen" 是交易所不是圓圖）。
_VISUAL_SUBJECT_MARKERS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("mining", ("mining farm", "bitcoin mining", "miner", "asic",
                "礦場", "礦機", "挖礦", "礦工")),
    ("wallet_security", ("cold wallet", "hardware wallet", "seed phrase",
                         "冷錢包", "硬體錢包", "助記詞", "私鑰", "錢包")),
    ("central_bank", ("federal reserve", "central bank",
                      "european central bank", "bank of england",
                      "bank of japan", "聯準會", "美聯儲", "中央銀行",
                      "央行")),
    ("government", ("white house", "capitol", "congress", "白宮",
                    "國會", "總統府")),
    ("port_trade", ("container port", "cargo ship", "shipping port",
                    "港口", "貨船", "貨櫃", "碼頭")),
    ("wall_street", ("wall street", "stock exchange", "nasdaq",
                     "華爾街", "證交所", "那斯達克", "紐約證券")),
    ("exchange_trading", ("trading screen", "candlestick",
                          "cryptocurrency exchange", "交易螢幕",
                          "交易所", "盤面", "k線", "行情螢幕")),
    ("taiwan_tech", ("taipei 101", "semiconductor", "taiwan",
                     "台北101", "台積電", "半導體", "晶圓", "台灣",
                     "台北")),
    ("energy", ("oil field", "power plant", "solar panel", "原油",
                "油田", "發電廠", "太陽能", "電力")),
    ("gold", ("gold bar", "gold bullion", "金條", "黃金")),
    ("data_center", ("data center", "server room", "資料中心",
                     "數據中心", "伺服器")),
    ("ethereum", ("ethereum", "以太坊", "以太幣")),
    ("stablecoin_payment", ("stablecoin", "tether", "穩定幣",
                            "泰達幣", "支付", "付款")),
    ("chart_data", ("stock chart", "price chart", "graph chart",
                    "走勢圖", "圖表", "折線圖")),
    ("city", ("city skyline", "skyline", "城市天際", "天際線",
              "金融區")),
    ("people", ("crowd of people", "人群", "排隊")),
    # 比特幣圓圖放最後：只有泛 bitcoin/coin 標記、沒有上面任何
    # 具體場景時才歸這類。title/tags 含 bitcoin 的圓圖特寫
    # （coins bitcoin magnifying glass 等）全進這一桶受上限管。
    ("bitcoin_coin", ("bitcoin coin", "coins bitcoin", "bitcoin coins",
                      "golden bitcoin", "bitcoin", "btc", "比特幣",
                      "金幣", "硬幣", "圓圖")),
)

# categories -> 主體（title/keywords 看不出來時的次要訊號）。
_CATEGORY_SUBJECT = {
    "mining": "mining", "wallet": "wallet_security",
    "central_bank": "central_bank", "regulation_us": "government",
    "exchange": "exchange_trading", "market_price": "exchange_trading",
    "etf": "wall_street", "taiwan": "taiwan_tech",
    "asia_market": "taiwan_tech", "tech_stocks": "taiwan_tech",
    "energy": "energy", "ethereum": "ethereum",
    "ethereum_tech": "ethereum", "stablecoin": "stablecoin_payment",
    "bitcoin": "bitcoin_coin",
}


def visual_subject_for_asset(asset) -> str:
    """素材的視覺主體（決定性分類）。

    asset 可為 dict（scene["asset"] / catalog record）或具
    title_zh/keywords/entities/categories 屬性的物件（LibraryItem）。
    看不出具體主體回 "other"（不受單一主體上限誤傷，但相鄰
    other 不算重複主體——other 內部本來就各不相同）。
    """
    if asset is None:
        return "other"
    if isinstance(asset, dict):
        get = asset.get
        title = get("title_zh") or get("title") or ""
        keywords = get("keywords") or get("tags_zh") or []
        entities = get("entities") or []
        categories = get("categories") or []
        declared = str(get("visual_subject") or "").strip()
    else:
        title = getattr(asset, "title_zh", "") or ""
        keywords = getattr(asset, "keywords", []) or []
        entities = getattr(asset, "entities", []) or []
        categories = getattr(asset, "categories", []) or []
        declared = str(getattr(asset, "visual_subject", "") or "").strip()
    if declared:
        return declared
    if isinstance(keywords, str):
        keywords = keywords.replace(",", " ").split()
    if isinstance(entities, str):
        entities = [entities]
    if isinstance(categories, str):
        categories = [categories]
    # catalog record 的英文標記在 tags/search_query，不在 keywords。
    extra = ""
    if isinstance(asset, dict):
        extra = " ".join(str(asset.get(k) or "") for k in
                         ("tags", "search_query", "editorial_group"))
    hay = " ".join([str(title), extra] + [str(k) for k in keywords or []]
                   + [str(e) for e in entities or []]).lower()
    for subject, markers in _VISUAL_SUBJECT_MARKERS:
        if any(m in hay for m in markers):
            return subject
    for category in categories or []:
        subject = _CATEGORY_SUBJECT.get(str(category))
        if subject:
            return subject
    return "other"


# 旁白具體對象 -> 優先視覺主體（順序即優先序）。有命中時，
# 這些主體的素材優先於泛比特幣圓圖；圓圖在有替代時直接排除。
CONCRETE_OBJECT_MAP: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (("etf", "指數股票型基金", "機構資金", "基金流入", "基金流出"),
     ("wall_street", "exchange_trading")),
    (("礦機", "礦場", "挖礦", "礦工", "算力", "減半"),
     ("mining", "data_center")),
    (("貿易", "關稅", "港口", "出口", "進口", "供應鏈", "貨櫃"),
     ("port_trade", "government")),
    (("白宮", "總統", "川普", "特朗普", "行政命令"),
     ("government",)),
    (("國會", "法案", "監管", "證管會", "sec"),
     ("government", "wall_street")),
    (("聯準會", "美聯儲", "央行", "升息", "降息", "利率決策",
      "華許"),
     ("central_bank",)),
    (("冷錢包", "助記詞", "私鑰", "硬體錢包", "保管", "錢包"),
     ("wallet_security",)),
    (("交易所", "盤面", "k線", "清算", "爆倉", "槓桿", "期貨",
      "永續合約", "資金費率", "未平倉"),
     ("exchange_trading", "chart_data")),
    (("黃金", "金價", "金條"), ("gold",)),
    (("油價", "原油", "能源", "電力"), ("energy",)),
    (("台股", "台北", "台灣", "半導體", "台積電", "晶片"),
     ("taiwan_tech",)),
    (("以太坊", "以太幣", "質押", "主網", "測試網"),
     ("ethereum", "data_center")),
    (("穩定幣", "usdt", "泰達幣", "支付", "轉帳"),
     ("stablecoin_payment", "exchange_trading")),
    (("華爾街", "美股", "那斯達克", "道瓊", "股市"),
     ("wall_street", "exchange_trading")),
    (("伺服器", "資料中心", "數據中心", "ai概念", "輝達"),
     ("data_center", "taiwan_tech")),
    # 比特幣相關但講的是價格/市場/資金流（Mo 2026-12-25 補充）：
    # 素材可找加密貨幣相關圖（交易所/盤面/華爾街/資料中心），
    # 不一定要有比特幣圖案；圓圖只留給講比特幣本身的旁白。
    (("比特幣價格", "比特幣漲", "比特幣跌", "比特幣行情",
      "比特幣市場", "增持比特幣", "買入比特幣", "賣出比特幣",
      "比特幣資金", "比特幣現貨"),
     ("exchange_trading", "chart_data", "wall_street", "data_center")),
)

# 旁白明確講比特幣本身（圓圖才准用，且仍受同片上限）。
_BITCOIN_ITSELF_TRIGGERS = (
    "比特幣本身", "比特幣是什麼", "比特幣的由來", "比特幣誕生",
    "中本聰", "創世區塊", "2100萬", "2,100萬", "總量上限",
    "比特幣減半", "減半", "實體幣", "比特幣金幣", "比特幣硬幣",
    "比特幣圓圖", "比特幣白皮書",
)


def preferred_subjects_for_narration(text: str) -> list[str]:
    """旁白具體對象對應的優先主體（去重、保序）。"""
    low = str(text or "").lower()
    out: list[str] = []
    for triggers, subjects in CONCRETE_OBJECT_MAP:
        if any(t.lower() in low for t in triggers):
            for subject in subjects:
                if subject not in out:
                    out.append(subject)
    return out


def bitcoin_coin_allowed(text: str) -> bool:
    """旁白是否明確講比特幣本身（圓圖使用前提之一）。

    單提比特幣價格/漲跌、ETF 買比特幣、機構增持比特幣都不算；
    有具體對象（ETF/礦機/貿易…）時即使提到減半等詞，具體
    主體仍優先（planner 排名處理），這裡只回答「講本身」。
    """
    low = str(text or "").lower()
    return any(t.lower() in low for t in _BITCOIN_ITSELF_TRIGGERS)


def subject_cap(total_material_scenes: int,
                max_share: float = VISUAL_SUBJECT_MAX_SHARE) -> int:
    """單一視覺主體同片上限幕數（小集至少容許 2 幕）。"""
    total = max(0, int(total_material_scenes or 0))
    if total <= 0:
        return 0
    return max(2, int(total * max_share))


def visual_subject_counts(subjects) -> dict[str, int]:
    counts: dict[str, int] = {}
    for subject in subjects or []:
        if subject and subject != "other":
            counts[subject] = counts.get(subject, 0) + 1
    return counts


def diversity_gate_reasons(subjects,
                           max_share: float = VISUAL_SUBJECT_MAX_SHARE
                           ) -> list[str]:
    """素材多樣性上限閘門：subjects 為依幕序的視覺主體清單。

    任一主體 >25% 幕、或相鄰幕同主體（other 除外）即回理由；
    空清單回 []。planner 後段再平衡後仍超標時把理由列入
    violations，不假裝通過。
    """
    seq = [str(s or "other") for s in (subjects or [])]
    total = len(seq)
    if not total:
        return []
    reasons: list[str] = []
    cap = subject_cap(total, max_share)
    for subject, count in sorted(visual_subject_counts(seq).items()):
        if count > cap:
            reasons.append(
                f"visual_subject_over_cap:{subject}:{count}/{total}"
                f"={count / total:.2f}>{max_share}")
    adjacent: dict[str, int] = {}
    for i in range(1, total):
        if seq[i] != "other" and seq[i] == seq[i - 1]:
            adjacent[seq[i]] = adjacent.get(seq[i], 0) + 1
    for subject, count in sorted(adjacent.items()):
        reasons.append(
            f"visual_subject_adjacent_repeat:{subject}:x{count}")
    return reasons
