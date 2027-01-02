"""B-roll 獨立 skill（Hub §30 技巧96-107，Mo 2027-01-02 精進版）。

輸入：一句旁白（或四維標籤）。輸出：精確相關的 B-roll 候選。
流程寫死：關鍵字拆解（主體/動作/情緒/場景＋實體＋否定）→
多語搜尋查詢（中/英/日，精確→寬鬆分層，附負面詞）→
素材池先挑（同義詞正規化評分）→池內無>=3才外找→
外找結果以 metadata 精確評分排序→入池累積（去重/標籤豐富化）→
builder 宣告 checks.broll＋broll_evidence，quality_gate 複驗。
相關性精確化：同義詞/多語正規化（戒指=ring=指輪）、主體為門
（主體0命中總分封頂2，無關湊幕必擋）、泛用標籤（風景/城市/人物）
不計分、覆蓋率加權。閘門本體在 broll_gate，本模組是選材大腦。
"""
from __future__ import annotations
import hashlib, re

# canonical -> (en, ja, [同義詞...])；拆詞與正規化共用同一詞庫
LEXICON = {
 # 主體：幣圈/金融
 "比特幣":("bitcoin","ビットコイン",["btc","bitcoin","ビットコイン"]),
 "以太幣":("ethereum","イーサリアム",["eth","ethereum","イーサリアム"]),
 "交易所":("crypto exchange","暗号資産取引所",["exchange","取引所"]),
 "錢包":("crypto wallet","ウォレット",["wallet","ウォレット","冷錢包","熱錢包"]),
 "手機":("smartphone","スマートフォン",["iphone","android","スマートフォン","スマートフォン"]),
 "電腦":("computer laptop","パソコン",["laptop","パソコン","筆電"]),
 "圖表":("stock chart graph","チャート",["chart","graph","k線","チャート","走勢圖"]),
 "鈔票":("cash money bills","紙幣",["cash","money","紙幣","現金","新台幣","美元"]),
 "信用卡":("credit card payment","クレジットカード",["credit card","クレジットカード","刷卡"]),
 "銀行":("bank building","銀行",["bank","銀行"]),
 "金條":("gold bars","金塊",["gold","金塊","黃金"]),
 "鑽石":("diamond","ダイヤモンド",["diamond","ダイヤモンド"]),
 "戒指":("ring jewelry","指輪",["ring","指輪"]),
 "礦機":("bitcoin mining rig","マイニング",["mining","マイニング","挖礦"]),
 "伺服器":("server room data center","サーバー",["server","サーバー","機房"]),
 "駭客":("hacker cyber attack","ハッカー",["hacker","ハッカー","黑客"]),
 "詐騙訊息":("scam message phone","詐欺メッセージ",["scam","詐欺","釣魚","phishing"]),
 "提款機":("atm cash withdrawal","atm",["atm","提款"]),
 "商店":("store shop retail","店舗",["store","shop","店舗","店面","門市"]),
 "櫃台":("service counter desk","カウンター",["counter","カウンター"]),
 "餐廳":("restaurant dining","レストラン",["restaurant","レストラン"]),
 "食物":("food meal eating","食べ物",["food","食べ物","餐點"]),
 "健身房":("gym workout","ジム",["gym","ジム","健身"]),
 "汽車":("car driving","自動車",["car","自動車"]),
 "房子":("house home building","家",["house","home","住宅"]),
 "工廠":("factory production line","工場",["factory","工場"]),
 "辦公室":("office workplace","オフィス",["office","オフィス"]),
 "人群":("crowd people street","群衆",["crowd","群衆","人潮"]),
 "排隊":("people queue line waiting","行列",["queue","line","行列"]),
 "包裹":("delivery package parcel","荷物",["package","parcel","荷物","快遞"]),
 "鑰匙":("key lock security","鍵",["key","鍵","鎖","lock"]),
 "警示":("warning alert sign","警告",["warning","alert","警告"]),
 "加密貨幣":("cryptocurrency crypto","暗号資産",["cryptocurrency","crypto","暗号資産","虛擬貨幣"]),
 "區塊鏈":("blockchain network","ブロックチェーン",["blockchain","ブロックチェーン"]),
 "穩定幣":("stablecoin usdt","ステーブルコイン",["stablecoin","usdt","tether","泰達幣"]),
 "索拉納":("solana blockchain","ソラナ",["solana","ソラナ"]),
 "央行":("central bank","中央銀行",["central bank","中央銀行"]),
 "聯準會":("federal reserve","連邦準備制度",["federal reserve","fed"]),
 "通膨":("inflation prices rising","インフレ",["inflation","インフレ"]),
 "利率":("interest rate","金利",["interest rate","金利","殖利率"]),
 "股市":("stock market","株式市場",["stock market","株式市場","股票"]),
 "石油":("oil pumpjack energy","石油",["oil","石油","油價"]),
 "半導體":("semiconductor factory","半導体",["semiconductor","半導体"]),
 "晶片":("computer chip gpu","半導体チップ",["chip","gpu","チップ"]),
 "助記詞":("seed phrase notebook","シードフレーズ",["seed phrase","seed","種子詞"]),
 "硬體錢包":("hardware wallet device","ハードウェアウォレット",["hardware wallet","cold wallet","冷錢包"]),
 "存錢筒":("piggy bank saving","貯金箱",["piggy bank","貯金箱","豬公仔"]),
 "紙箱":("cardboard boxes moving","段ボール箱",["cardboard box","boxes","段ボール","搬家箱"]),
 "太陽能":("solar panel farm","太陽光発電",["solar","太陽光"]),
 "水力發電":("hydroelectric dam","水力発電",["hydroelectric","dam","水力発電","水壩"]),
 "客服":("customer service headset","カスタマーサービス",["customer service","客服人員"]),
 "監管":("regulation government documents","規制",["regulation","regulatory","規制"]),
 "基金":("investment fund etf","投資ファンド",["fund","etf","ファンド"]),
 "債券":("bond treasury","債券",["bond","treasury","債券"]),
 "港口":("cargo port ship","港",["port","cargo ship","港"]),
 "超商":("convenience store","コンビニ",["convenience store","コンビニ","便利商店"]),
 "密碼":("password security login","パスワード",["password","パスワード"]),
 "螢幕":("computer screen monitor","画面",["screen","monitor","画面","顯示器"]),
 # 動作
 "買進":("buying purchasing","購入",["buy","buying","購入","購買","下單"]),
 "賣出":("selling","売却",["sell","selling","売却","拋售"]),
 "下跌":("price falling crash","下落",["falling","crash","drop","下落","暴跌","跌"]),
 "上漲":("price rising growth","上昇",["rising","growth","上昇","漲","反彈"]),
 "登入":("login signing in","ログイン",["login","ログイン","登錄"]),
 "更新":("software update installing","アップデート",["update","アップデート","升級"]),
 "點擊":("clicking tapping screen","クリック",["click","tap","クリック"]),
 "掃碼":("scanning qr code","qrコード",["qr","掃描"]),
 "轉帳":("money transfer sending","送金",["transfer","送金","匯款"]),
 "回收":("recycling pawn buyback","買取",["buyback","買取","典當"]),
 "檢查":("checking inspecting","確認",["checking","確認","核對","查核"]),
 "等待":("waiting","待つ",["waiting","待つ"]),
 "工作":("working typing","仕事",["working","仕事"]),
 "吃":("eating tasting","食べる",["eating","食べる"]),
 "走路":("walking street","歩く",["walking","歩く"]),
 "交易":("trading terminal","取引",["trading","取引","交易員"]),
 "支付":("digital payment terminal","決済",["payment","決済","付款"]),
 "存錢":("saving money coins","貯金",["saving","savings","貯金","儲蓄"]),
 "搬家":("moving house boxes","引っ越し",["moving","引っ越し"]),
 "挖礦":("mining farm machines","マイニング",["mining farm","礦場"]),
 # 情緒
 "驚訝":("surprised shocked face","驚き",["surprised","shocked","驚き","震驚"]),
 "焦慮":("anxious worried stress","不安",["anxious","worried","不安","緊張","恐慌"]),
 "開心":("happy smiling joy","喜び",["happy","joy","喜び"]),
 "憤怒":("angry frustrated","怒り",["angry","怒り","生氣"]),
 "貪婪":("greed money desire","強欲",["greed","強欲"]),
 "安心":("relief calm safe","安心",["relief","calm","安心"]),
 # 場景
 "夜晚":("night city lights","夜",["night","夜"]),
 "台灣街道":("taipei taiwan street","台北",["taipei","taiwan","台北","台灣"]),
 "市場":("market trading floor","市場",["market","市場"]),
 "家裡":("at home living room","自宅",["at home","自宅","家中"]),
 "礦場":("mining farm facility","マイニング施設",["mining farm","マイニング施設"]),
 "華爾街":("wall street finance district","ウォール街",["wall street","ウォール街"]),
}
DIMS_OF = {}
for _w in "比特幣 以太幣 交易所 錢包 手機 電腦 圖表 鈔票 信用卡 銀行 金條 鑽石 戒指 礦機 伺服器 駭客 詐騙訊息 提款機 商店 櫃台 餐廳 食物 健身房 汽車 房子 工廠 辦公室 人群 排隊 包裹 鑰匙 警示 加密貨幣 區塊鏈 穩定幣 索拉納 央行 聯準會 通膨 利率 股市 石油 半導體 晶片 助記詞 硬體錢包 存錢筒 紙箱 太陽能 水力發電 客服 監管 基金 債券 港口 超商 密碼 螢幕".split():
    DIMS_OF[_w] = "subject"
for _w in "買進 賣出 下跌 上漲 登入 更新 點擊 掃碼 轉帳 回收 檢查 等待 工作 吃 走路 交易 支付 存錢 搬家 挖礦".split():
    DIMS_OF[_w] = "action"
for _w in "驚訝 焦慮 開心 憤怒 貪婪 安心".split():
    DIMS_OF[_w] = "emotion"
for _w in "夜晚 台灣街道 市場 家裡 礦場 華爾街".split():
    DIMS_OF[_w] = "context"
GENERIC = {"風景","城市","人物","影片","畫面","背景","生活","日常","科技","金融",
           "scenery","city","people","video","background","lifestyle","technology"}
NEG = ("不要","不用","沒有","沒","不","別","禁止","避免")
_ALIAS = {}
for canon,(en,ja,syns) in LEXICON.items():
    _ALIAS[canon.lower()] = canon
    for s in syns: _ALIAS[s.lower()] = canon

def canonical(tag):
    t = str(tag or "").strip().lower()
    return _ALIAS.get(t, str(tag or "").strip())

def canonical_tags(tags):
    return {canonical(t) for t in (tags or []) if str(t).strip()} - GENERIC

def decompose_keywords(text):
    """旁白句 -> 四維標籤＋實體/數字/否定詞。詞庫最長匹配優先，
    否定詞後 6 字內的詞標記 negated（不拿來找畫面）。"""
    s = str(text or ""); low = s.lower()
    dims = {d: [] for d in ("subject","action","emotion","context")}
    negated = []
    hits = []
    for alias, canon in _ALIAS.items():
        i = low.find(alias)
        while i >= 0:
            hits.append((i, -len(alias), canon)); i = low.find(alias, i+1)
    hits.sort(); used = []
    for i, neglen, canon in hits:
        span = (i, i-neglen)
        if any(span[0] < u[1] and u[0] < span[1] for u in used): continue
        used.append(span)
        window = s[max(0,i-4):i]
        if not any(c in window for c in "，。、；") and \
           any(window.endswith(n) or n in window[-3:] for n in NEG):
            negated.append(canon); continue
        dim = DIMS_OF.get(canon, "subject")
        if canon not in dims[dim]: dims[dim].append(canon)
    dims["entities"] = re.findall(r"[A-Z][A-Za-z0-9]{1,}|[\u4e00-\u9fff]{2,4}(?:公司|銀行|交易所)", s)
    dims["numbers"] = re.findall(r"\d+(?:\.\d+)?\s*(?:%|％|萬|億|元|美元|倍)?", s)
    dims["negated"] = sorted(set(negated))
    return dims

def build_multilingual_queries(dims, max_queries=8):
    """分層查詢：精確(主體+動作 en) -> 主體+場景 -> 中文 -> 日文 -> 寬鬆。
    每條附 lang/tier/negative（負面詞=否定詞+泛用詞，搜尋端排除）。"""
    subj = dims.get("subject") or []; act = dims.get("action") or []
    ctx = dims.get("context") or []; emo = dims.get("emotion") or []
    en = lambda w: LEXICON.get(w,(w,))[0]; ja = lambda w: LEXICON.get(w,("",w))[1]
    neg = list(dims.get("negated") or []) + ["cartoon","animation","text overlay"]
    q = []
    def add(text, lang, tier):
        text = " ".join(str(text).split())
        if text and all(x["query"] != text for x in q):
            q.append({"query": text, "lang": lang, "tier": tier, "negative": neg})
    if subj and act: add(f"{en(subj[0])} {en(act[0])}", "en", 1)
    if len(subj) > 1: add(f"{en(subj[0])} {en(subj[1])}", "en", 1)
    if subj and ctx: add(f"{en(subj[0])} {en(ctx[0])}", "en", 2)
    if subj and emo: add(f"{en(emo[0])} {en(subj[0])}", "en", 2)
    if subj: add(" ".join(subj[:2] + act[:1]), "zh", 2)
    if subj: add(f"{ja(subj[0])} {ja(act[0]) if act else ''}", "ja", 3)
    if subj: add(en(subj[0]), "en", 3)
    return q[:max_queries]

def precise_relevance(narration, material):
    """精確評分 0-5：正規化四維交集；主體0命中封頂2（湊幕必擋）；
    泛用標籤不計；回傳 (分, parts, coverage)。"""
    n = narration or {}; m = material or {}; parts = {}; cov = []
    for dim, cap in (("subject",2.0),("action",1.0),("emotion",1.0),("context",1.0)):
        nt, mt = canonical_tags(n.get(dim)), canonical_tags(m.get(dim))
        hit = len(nt & mt)
        parts[dim] = min(cap, float(hit)) if dim == "subject" else (cap if hit else 0.0)
        if nt: cov.append(hit/len(nt))
    total = sum(parts.values())
    if parts["subject"] == 0: total = min(total, 2.0)
    return total, parts, (sum(cov)/len(cov) if cov else 0.0)

def rank_external_hits(hits, dims, limit=5):
    """外找結果（title/tags/description metadata）精確排序：
    metadata 拆詞後評分，>=3 才回傳，同分覆蓋率高優先。"""
    out = []
    for h in hits or []:
        meta = " ".join(str(h.get(k) or "") for k in ("title","description"))
        tags = h.get("tags") or []
        md = decompose_keywords(meta + " " + " ".join(map(str,tags)))
        mat = {d: md[d] + [t for t in tags if DIMS_OF.get(canonical(t)) == d]
               for d in ("subject","action","emotion","context")}
        score, parts, coverage = precise_relevance(dims, mat)
        if score >= 3.0: out.append((score, coverage, parts, h))
    out.sort(key=lambda x: (-x[0], -x[1]))
    return out[:limit]

def _dedupe_key(entry):
    raw = "|".join(str(entry.get(k) or "") for k in ("source_url","source","title","id"))
    return hashlib.sha256(raw.encode()).hexdigest()[:16]

def enrich_entry(entry):
    """入池豐富化：標籤正規化補四維、多語關鍵字、去重鍵。"""
    e = dict(entry)
    tags = canonical_tags(e.get("semantic_tags"))
    for dim, key in (("subject","subjects"),("action","actions"),
                     ("emotion","emotions"),("context","contexts")):
        cur = canonical_tags(e.get(key))
        cur |= {t for t in tags if DIMS_OF.get(t) == dim}
        if cur: e[key] = sorted(cur)
    e["semantic_tags"] = sorted(tags | canonical_tags(
        (e.get("subjects") or []) + (e.get("actions") or [])))
    e["search_keywords"] = sorted({LEXICON[t][i] for t in e["semantic_tags"]
                                   if t in LEXICON for i in (0,1)} | set(e["semantic_tags"]))
    e["dedupe_key"] = _dedupe_key(e)
    return e

def accumulate_pool(ledger, entries):
    """素材池累積：入池檢查＋去重（id/dedupe_key/source_url）＋豐富化。
    回傳 (added, skipped[(id,理由)])，不靜默丟棄。"""
    try:
        from scripts.material_pool import pool_entry_reasons
    except ImportError:
        from material_pool import pool_entry_reasons
    ledger.setdefault("entries", [])
    seen = {e.get("id") for e in ledger["entries"]} | \
           {e.get("dedupe_key") for e in ledger["entries"]} | \
           {e.get("source_url") for e in ledger["entries"] if e.get("source_url")}
    added, skipped = [], []
    for raw in entries or []:
        e = enrich_entry(raw)
        reasons = pool_entry_reasons(e)
        if e.get("id") in seen or e["dedupe_key"] in seen or \
           (e.get("source_url") and e["source_url"] in seen):
            reasons.append("素材池已有同素材（去重）")
        if reasons: skipped.append((e.get("id"), reasons)); continue
        e.setdefault("use_count", 0); e.setdefault("last_used", None)
        ledger["entries"].append(e); added.append(e)
        seen |= {e.get("id"), e["dedupe_key"], e.get("source_url")}
    return added, skipped

def pool_stats(ledger):
    """池健康度：總量/主體覆蓋/冷卻中/缺口主體（選材前先看）。"""
    from datetime import date
    entries = (ledger or {}).get("entries", [])
    subjects = {}
    cooling = 0
    for e in entries:
        for s in e.get("subjects") or []: subjects[s] = subjects.get(s,0)+1
        if e.get("last_used"):
            try:
                if (date.today()-date.fromisoformat(str(e["last_used"]))).days < 14:
                    cooling += 1
            except ValueError: pass
    gaps = [w for w,d in DIMS_OF.items() if d=="subject" and w not in subjects]
    return {"total": len(entries), "subjects": subjects,
            "cooling": cooling, "subject_gaps": gaps}

def declare_broll(evidence, cuts, line=""):
    """builder 宣告接線：寫 checks.broll＋broll_evidence 並即時複驗，
    不過直接 raise（builder 當場修，不等 quality_gate 才爆）。"""
    try:
        from scripts.broll_gate import broll_reasons
    except ImportError:
        from broll_gate import broll_reasons
    ev = {"line": line, "cuts": cuts}
    reasons = broll_reasons(ev, line)
    if reasons: raise ValueError("B-roll 宣告未過閘門：" + "；".join(reasons))
    evidence.setdefault("checks", {})["broll"] = True
    evidence["broll_evidence"] = ev
    return evidence


def multilingual_variants(query, extra=(), max_variants=4):
    """收集端多語查詢：原query優先，其次關鍵字檔zh/ja，再skill分層查詢。
    Pixabay主搜英文，zh/ja只在主搜無合格候選時補搜（collector控制）。"""
    out = []
    def add(q):
        q = " ".join(str(q or "").split())
        if q and q.lower() not in [x.lower() for x in out]: out.append(q)
    add(query)
    for q in extra or (): add(q)
    for item in build_multilingual_queries(decompose_keywords(query)):
        add(item["query"])
    return out[:max_variants]

def collector_metadata(query, hit_tags, group=""):
    """Pixabay收集入池評分＋廣泛標籤（Hub §30-108~110）。
    輸入收集query＋Pixabay tags＋editorial group；輸出四維標籤、
    zh/en/ja多語search_keywords、broad_tags與精確相關性分。
    標籤廣泛供日後命中，評分仍守主體門/泛用不計分，不因廣標籤灌分。"""
    qd = decompose_keywords(str(query or "") + " " + str(group or ""))
    hd = decompose_keywords(str(hit_tags or "").replace(",", " "))
    mat = {d: sorted(set(hd[d]) | {t for t in qd[d] if t in hd[d]})
           for d in ("subject","action","emotion","context")}
    # 素材標籤以hit為準；query只作評分基準，不把query詞硬塞成素材事實
    score, parts, coverage = precise_relevance(qd, mat)
    semantic = sorted({t for d in mat.values() for t in d})
    raw = sorted(set(re.findall(r"[a-z][a-z0-9]+", str(hit_tags or "").lower())))
    broad = sorted(set(raw) | set(semantic) |
                   {LEXICON[t][i] for t in semantic if t in LEXICON for i in (0,1)} |
                   set(re.findall(r"[a-z][a-z0-9]+", str(group or "").lower())))
    return {"score": round(score,3), "parts": parts,
            "coverage": round(coverage,3),
            "subjects": mat["subject"], "actions": mat["action"],
            "emotions": mat["emotion"], "contexts": mat["context"],
            "semantic_tags": semantic, "broad_tags": broad,
            "search_keywords": {"zh": semantic,
                "en": sorted({LEXICON[t][0] for t in semantic if t in LEXICON}),
                "ja": sorted({LEXICON[t][1] for t in semantic if t in LEXICON})},
            "query_dims": {d: qd[d] for d in ("subject","action","emotion","context")}}

def load_catalog(path="assets/material_catalog_index.json"):
    """讀 repo 統一素材目錄帳本（收集 workflow 同步、製作同一份）。"""
    import json as _json
    try:
        data=_json.load(open(path,encoding="utf-8"))
    except (OSError,ValueError):
        return []
    return data.get("entries",[]) if isinstance(data,dict) else []

def pick_from_catalog(narration, entries=None, limit=5):
    """輸入旁白句、輸出目錄內精確 B-roll 候選（>=3 分，廣標籤拆維評分）。"""
    dims=decompose_keywords(narration) if isinstance(narration,str) else narration
    out=[]
    for e in (load_catalog() if entries is None else entries):
        md=decompose_keywords(" ".join(e.get("semantic_tags") or []))
        mat={d: md[d]+[t for t in (e.get("semantic_tags") or [])
              if DIMS_OF.get(canonical(t))==d]
             for d in ("subject","action","emotion","context")}
        score,parts,coverage=precise_relevance(dims,mat)
        if score>=3.0: out.append((score,coverage,parts,e))
    out.sort(key=lambda x:(-x[0],-x[1]))
    return out[:limit]
