"""中英文素材標籤與穩定素材 ID（Mo 2026-12-18 基礎建設）。

每個素材入庫時依其英文 keywords/tags/search_query/editorial_group
生成 tags_en + tags_zh，寫回 catalog record；製片端中文旁白直接
以 tags_zh 命中，不再只靠即時展開層。既有庫存由
scripts/backfill_asset_tags.py 一次補齊。
"""
from __future__ import annotations
import hashlib, re

# 英文詞 -> 中文標籤（可多個）。覆蓋頻道各線主題詞彙。
EN_ZH = {
 "bitcoin":["比特幣"],"btc":["比特幣"],"ethereum":["以太坊","以太幣"],"eth":["以太幣"],
 "crypto":["加密貨幣"],"cryptocurrency":["加密貨幣"],"blockchain":["區塊鏈"],
 "mining":["挖礦","礦場"],"miner":["礦工","礦機"],"asic":["礦機"],
 "wallet":["錢包"],"cold":["冷錢包"],"hardware":["硬體錢包"],"seed":["助記詞"],
 "exchange":["交易所"],"trading":["交易"],"trader":["交易員"],"chart":["圖表","K線"],
 "candlestick":["K線"],"stock":["股票","股市"],"market":["市場"],"wall":["華爾街"],
 "street":["街道"],"nasdaq":["那斯達克"],"dow":["道瓊"],"index":["指數"],
 "etf":["ETF","指數股票型基金"],"fund":["基金"],"investor":["投資人"],
 "bank":["銀行"],"central":["中央銀行","央行"],"federal":["聯準會"],"reserve":["儲備","聯準會"],
 "european":["歐洲央行"],"england":["英格蘭銀行"],"japan":["日本央行"],
 "taiwan":["台灣"],"taipei":["台北"],"semiconductor":["半導體"],"chip":["晶片"],
 "factory":["工廠"],"energy":["能源"],"power":["電力"],"solar":["太陽能"],
 "data":["數據"],"center":["數據中心"],"server":["伺服器"],"computer":["電腦"],
 "phone":["手機"],"mobile":["手機"],"payment":["支付"],"card":["卡片"],
 "coin":["硬幣","幣"],"coins":["硬幣"],"gold":["黃金","金條"],"dollar":["美元"],
 "money":["金錢","資金"],"cash":["現金"],"savings":["儲蓄","存錢"],"piggy":["存錢筒"],
 "lock":["鎖頭","安全"],"key":["鑰匙"],"security":["安全"],"password":["密碼"],
 "city":["城市"],"building":["建築","大樓"],"capitol":["國會大廈"],"congress":["國會"],
 "white":["白宮"],"house":["房屋"],"office":["辦公室"],"meeting":["會議"],
 "person":["人物"],"man":["男子"],"woman":["女子"],"people":["人群"],"crowd":["人群"],
 "queue":["排隊"],"line":["排隊"],"moving":["搬家"],"box":["箱子"],"boxes":["箱子"],
 "port":["港口"],"ship":["貨船"],"trade":["貿易"],"oil":["石油","油價"],
 "bond":["債券"],"yield":["殖利率"],"interest":["利率"],"rate":["利率"],
 "inflation":["通膨"],"price":["價格"],"graph":["走勢圖"],"growth":["成長"],
 "decline":["下跌"],"crash":["崩盤"],"bull":["牛市"],"bear":["熊市"],
 "stablecoin":["穩定幣"],"usdt":["泰達幣","USDT"],"tether":["泰達幣"],
 "defi":["去中心化金融"],"nft":["NFT"],"solana":["索拉納"],"altcoin":["山寨幣"],
 "derivatives":["衍生品"],"futures":["期貨"],"leverage":["槓桿"],"liquidation":["清算"],
 "whale":["巨鯨","大戶"],"institution":["機構"],"regulation":["監管"],"sec":["美國證管會"],
 "treasury":["財政部","財庫"],"government":["政府"],"policy":["政策"],
 "saylor":["賽勒","Michael Saylor"],"vitalik":["Vitalik"],"warsh":["華許"],
 "screen":["螢幕"],"monitor":["螢幕"],"laptop":["筆記型電腦"],"keyboard":["鍵盤"],
 "hand":["手"],"hands":["手"],"holding":["持有"],"desk":["桌面"],
 "night":["夜晚"],"day":["白天"],"skyline":["天際線"],"bridge":["橋"],
 "convenience":["超商"],"store":["商店"],"atm":["提款機"],"counter":["櫃檯"],
 "vertical":["直式"],"horizontal":["橫式"],"portrait":["直式"],
}
PHRASE_ZH = [
 ("european central bank",["歐洲央行"]),("bank of england",["英格蘭銀行"]),
 ("bank of japan",["日本央行"]),("federal reserve",["聯準會","美國聯準會"]),
 ("central bank",["中央銀行","央行"]),("wall street",["華爾街"]),
 ("cold wallet",["冷錢包"]),("hardware wallet",["硬體錢包","冷錢包"]),
 ("seed phrase",["助記詞"]),("stock market",["股市"]),("data center",["數據中心"]),
 ("mining farm",["礦場"]),("bitcoin mining",["比特幣挖礦","礦場"]),
 ("white house",["白宮"]),("united states capitol",["美國國會大廈"]),
 ("taipei 101",["台北101"]),("interest rate",["利率"]),
 ("piggy bank",["存錢筒"]),("credit card",["信用卡"]),
]

def _en_tokens(*texts):
    out=[]
    for t in texts:
        if isinstance(t,(list,tuple,set)): t=" ".join(str(x) for x in t)
        out += re.findall(r"[a-z][a-z0-9]+", str(t or "").lower())
    return out

def derive_tags(record):
    """回傳 (tags_en, tags_zh)；保留既有中文標籤。"""
    broll=record.get("broll") if isinstance(record.get("broll"),dict) else {}
    kw=broll.get("search_keywords") if isinstance(broll.get("search_keywords"),dict) else {}
    texts=[record.get("search_query"),record.get("tags"),record.get("title"),
           record.get("keywords"),record.get("tag_tokens"),record.get("editorial_group"),
           broll.get("broad_tags"),broll.get("semantic_tags"),
           kw.get("en"),kw.get("ja")]
    blob=" ".join(str(t or "") for t in texts).lower()
    en=sorted(set(_en_tokens(*texts)))
    zh=set()
    for phrase,labels in PHRASE_ZH:
        if phrase in blob: zh.update(labels)
    for tok in en:
        zh.update(EN_ZH.get(tok,[]))
    for v in (kw.get("zh") or []) + (broll.get("semantic_tags") or []):
        if str(v).strip(): zh.add(str(v).strip())
    for field in ("tags_zh","keywords_zh"):
        for v in record.get(field) or []:
            if str(v).strip(): zh.add(str(v).strip())
    # 型態標籤
    if record.get("media_type")=="video": zh.add("影片素材")
    elif record.get("media_type") in ("image","photo"): zh.add("照片素材")
    orient=str(record.get("orientation") or "")
    if orient=="vertical": zh.add("直式")
    elif orient=="horizontal": zh.add("橫式")
    prov=str(record.get("provider") or "").lower()
    if "pixabay" in prov: zh.add("Pixabay素材")
    if "commons" in prov: zh.add("Commons照片")
    return en, sorted(zh)

def asset_id_for(record):
    """穩定素材 ID：AST-<來源碼>-<sha/asset_key 前12>。"""
    existing=str(record.get("asset_id") or "").strip()
    if existing: return existing
    prov=str(record.get("provider") or "unk").lower()
    code="PX" if "pixabay" in prov else "WC" if "commons" in prov else "CG" if "coingecko" in prov else "OT"
    seed=str(record.get("sha256") or record.get("asset_key") or record.get("source_id") or "")
    digest=hashlib.sha256(seed.encode()).hexdigest()[:12] if seed else "unknown00000"
    return f"AST-{code}-{digest}"

def enrich_record(record):
    en,zh=derive_tags(record)
    record["asset_id"]=asset_id_for(record)
    # 視覺主體入庫定版（2026-12-25 素材多樣性）：planner 依此做
    # 同主體上限/相鄰去重，比特幣圓圖另加專屬標籤供閘門辨識，
    # 不再只靠 title/tags 裡的 bitcoin 字樣事後猜。
    try:
        from media.material_system import visual_subject_for_asset
        subject=visual_subject_for_asset(record)
    except Exception:
        subject=""
    if subject:
        record["visual_subject"]=subject
        if subject=="bitcoin_coin" and "比特幣圓圖" not in zh:
            zh=sorted(zh+["比特幣圓圖"])
    record["tags_en"]=en
    record["tags_zh"]=zh
    record["keywords_zh"]=zh
    return record

def chinese_hit(record, narration):
    """中文旁白命中 tags_zh 的標籤清單。"""
    text=str(narration or "")
    return [t for t in record.get("tags_zh") or [] if len(t)>=2 and t in text]
