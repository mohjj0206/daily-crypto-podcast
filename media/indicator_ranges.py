"""指標判讀範圍＋術語白話共用模組（Mo 2026-12-16 18:57）。

新手友善鐵則（Mo 2026-12-16 18:57、18:59 糾正）：頻道不是只做
給懂專有名詞的人，但要解釋的只有「有數值範圍的專有指標」
（MVRV、Z-Score、恐懼貪婪指數等）：告訴觀眾哪個範圍代表什麼、
現在的值落在哪個區間（例恐懼貪婪低於10極度悲觀、70以上熱絡），
光講數字沒意義。圖卡/縮圖/電視卡顯示指標值必須帶判讀範圍條。
一般名詞（ETF、質押、清算等）不要求每次解釋，劇本自然帶過
即可；GLOSSARY 僅供寫劇本時參考。老莫分析同樣適用。

門檻與 docs/LAOMO_INDICATOR_REGISTRY.md 登記冊一致，不另編。

視覺優先（Mo 2026-12-16 19:00）：解釋不用花很多口說時間，圖卡
範圍條兩端必須標方向語意（哪邊悲觀/超賣/接近熊市底部、哪邊
樂觀/超買/接近牛市頂部），當前值標「現在在這」。顏色語意：
value=低估綠→過熱紅；sentiment（恐懼貪婪）依情緒慣例低=悲觀紅
→高=樂觀綠；reverse（供應虧損）低=頂部風險紅→高=熊市末段綠。
"""
from __future__ import annotations

# zones: (lo, hi, 標籤)；scale 為範圍條顯示刻度 (min, max)
INDICATORS: dict[str, dict] = {
    "mvrv": {
        "name": "MVRV", "plain": "市場整體賺賠倍數",
        "explain": "把全市場平均成本跟現價比，低於1代表大家平均在賠錢",
        "scale": (0.0, 4.0), "fmt": "{:.3f}",
        "axis": ("◀ 熊市底部／低估", "牛市頂部／泡沫 ▶"), "color_mode": "value",
        "zones": [(0.0, 0.8, "深度低估"), (0.8, 1.0, "低估"),
                  (1.0, 1.5, "中性"), (1.5, 2.5, "偏熱"),
                  (2.5, 3.5, "過熱"), (3.5, 4.0, "頂部區")],
    },
    "mvrv_zscore": {
        "name": "MVRV Z-Score", "plain": "估值溫度計",
        "explain": "估值偏離歷史常態多遠，低於0是歷史超賣區",
        "scale": (-1.0, 8.0), "fmt": "{:.2f}",
        "axis": ("◀ 超賣／熊市底部", "超買／牛市頂部 ▶"), "color_mode": "value",
        "zones": [(-1.0, 0.0, "超賣/底部區"), (0.0, 5.0, "中性"),
                  (5.0, 7.0, "過熱"), (7.0, 8.0, "頂部區")],
    },
    "nupl": {
        "name": "NUPL", "plain": "全市場未實現賺賠比",
        "explain": "大家帳面上賺還是賠，小於0代表整體套牢投降區",
        "scale": (-0.5, 1.0), "fmt": "{:.3f}",
        "axis": ("◀ 投降／悲觀", "狂熱／過熱 ▶"), "color_mode": "value",
        "zones": [(-0.5, 0.0, "投降"), (0.0, 0.25, "希望/恐懼"),
                  (0.25, 0.5, "樂觀"), (0.5, 0.75, "信念"),
                  (0.75, 1.0, "狂熱")],
    },
    "sopr": {
        "name": "SOPR", "plain": "賣幣的人賺賠比",
        "explain": "今天賣出的人平均賺還是賠，小於1是賠錢在賣",
        "scale": (0.85, 1.15), "fmt": "{:.3f}",
        "axis": ("◀ 賠錢投降／悲觀", "獲利了結／過熱 ▶"), "color_mode": "value",
        "zones": [(0.85, 0.95, "投降"), (0.95, 1.0, "虧損賣出"),
                  (1.0, 1.05, "小賺"), (1.05, 1.15, "獲利了結主導")],
    },
    "mayer": {
        "name": "Mayer Multiple", "plain": "現價相對長期均價倍數",
        "explain": "現價是200天均價的幾倍，越低越便宜",
        "scale": (0.0, 3.0), "fmt": "{:.2f}",
        "axis": ("◀ 極便宜／熊市底部", "太貴／泡沫頂部 ▶"), "color_mode": "value",
        "zones": [(0.0, 0.6, "極端低估"), (0.6, 0.8, "低估"),
                  (0.8, 1.5, "中性"), (1.5, 2.4, "偏熱"),
                  (2.4, 3.0, "泡沫")],
    },
    "puell": {
        "name": "Puell Multiple", "plain": "礦工收入溫度",
        "explain": "礦工今天賺的跟一年平均比，太低代表礦工快撐不住",
        "scale": (0.0, 5.0), "fmt": "{:.2f}",
        "axis": ("◀ 礦工撐不住／底部", "礦工暴利／頂部 ▶"), "color_mode": "value",
        "zones": [(0.0, 0.5, "礦工極低收入/底部區"), (0.5, 4.0, "中性"),
                  (4.0, 5.0, "礦工暴利/頂部")],
    },
    "fear_greed": {
        "name": "恐懼貪婪指數", "plain": "市場情緒溫度計",
        "explain": "0到100分，越低大家越怕、越高越貪心",
        "scale": (0.0, 100.0), "fmt": "{:.0f}",
        "axis": ("◀ 極端悲觀／大家很怕", "極端樂觀／大家貪心 ▶"), "color_mode": "sentiment",
        "zones": [(0.0, 10.0, "極端恐懼"), (10.0, 25.0, "恐懼"),
                  (25.0, 75.0, "中性"), (75.0, 90.0, "貪婪"),
                  (90.0, 100.0, "極端貪婪")],
    },
    "supply_loss_pct": {
        "name": "供應虧損比例", "plain": "多少幣套牢中",
        "explain": "全市場有多少比例的幣買在現價之上、帳面虧損",
        "scale": (0.0, 100.0), "fmt": "{:.1f}%",
        "axis": ("◀ 沒人套牢／頂部風險", "大量套牢／熊市末段 ▶"), "color_mode": "reverse",
        "zones": [(0.0, 20.0, "頂部風險"), (20.0, 55.0, "中性"),
                  (55.0, 100.0, "熊市末段條件")],
    },
    "funding_rate": {
        "name": "資金費率", "plain": "做多做空的付費方向",
        "explain": "合約市場多空誰付錢給誰，負值代表空頭太擁擠",
        "scale": (-0.05, 0.1), "fmt": "{:+.4f}%",
        "axis": ("◀ 空頭擁擠／悲觀", "多頭擁擠／過熱 ▶"), "color_mode": "value",
        "zones": [(-0.05, 0.0, "空頭擁擠"), (0.0, 0.05, "中性"),
                  (0.05, 0.1, "多頭極端擁擠")],
    },
    "reserve_risk": {
        "name": "Reserve Risk", "plain": "長期持有者信心",
        "explain": "老手願不願意抱著不賣，越低越是底部區",
        "scale": (0.0, 0.025), "fmt": "{:.5f}",
        "axis": ("◀ 底部區／老手抱緊", "頂部風險／老手鬆手 ▶"), "color_mode": "value",
        "zones": [(0.0, 0.002, "極低/底部區"), (0.002, 0.02, "中性"),
                  (0.02, 0.025, "偏高/頂部風險")],
    },
    "rsi_weekly": {
        "name": "週線 RSI", "plain": "週線動能強弱",
        "explain": "漲跌力道0到100，低於30是跌過頭的超賣",
        "scale": (0.0, 100.0), "fmt": "{:.1f}",
        "axis": ("◀ 超賣／跌過頭", "超買／漲過頭 ▶"), "color_mode": "value",
        "zones": [(0.0, 30.0, "超賣/底部區"), (30.0, 70.0, "中性"),
                  (70.0, 100.0, "超買/頂部風險")],
    },
    "long_short_ratio": {
        "name": "多空帳戶比", "plain": "散戶押多還押空",
        "explain": "做多帳戶是做空的幾倍，太高代表散戶一面倒",
        "scale": (0.0, 3.0), "fmt": "{:.2f}",
        "axis": ("◀ 散戶偏空／悲觀", "散戶極端做多／過熱 ▶"), "color_mode": "value",
        "zones": [(0.0, 0.8, "散戶偏空"), (0.8, 2.5, "中性"),
                  (2.5, 3.0, "散戶極端做多")],
    },
    "vix": {
        "name": "VIX", "plain": "美股恐慌指數",
        "explain": "美股市場多緊張，超過35是恐慌投降",
        "scale": (0.0, 50.0), "fmt": "{:.1f}",
        "axis": ("◀ 平靜／自滿", "恐慌／投降 ▶"), "color_mode": "value",
        "zones": [(0.0, 15.0, "自滿"), (15.0, 35.0, "中性"),
                  (35.0, 50.0, "恐慌投降")],
    },
}

# 專有名詞白話表（僅供寫劇本參考，不強制每次解釋；Mo 18:59）
GLOSSARY: dict[str, str] = {
    "ETF": "在股票市場買賣的基金，等於不用開幣圈帳戶也能買比特幣的管道",
    "質押": "把幣鎖起來幫忙維護網路、換利息，像定存",
    "清算": "槓桿開太大、虧到保證金不夠被強制平倉，就是爆倉",
    "爆倉": "槓桿虧光保證金被強制出場",
    "資金費率": "合約市場多空互相付的費用，看得出哪邊太擁擠",
    "穩定幣": "錨定美元的加密貨幣，一顆約等於一美元",
    "鏈上": "區塊鏈公開帳本上的真實紀錄，誰轉了多少幣都查得到",
    "實現價格": "全市場平均買入成本，現價在它下面代表大家平均賠錢",
    "MVRV": "市場整體賺賠倍數，低於1代表大家平均帳面虧損",
    "MVRV Z-Score": "估值溫度計，低於0是歷史超賣區、超過7是頂部區",
    "NUPL": "全市場帳面賺賠比，小於0是套牢投降區",
    "SOPR": "賣幣的人平均賺還是賠，小於1是賠錢在賣",
    "未平倉": "合約市場還沒結清的部位總量，看槓桿堆多高",
    "槓桿": "借錢放大部位，賺賠都放大",
    "交易所儲備": "放在交易所錢包裡的幣，變多代表可能準備賣",
    "冷錢包": "離線保管幣的硬體裝置，像保險箱",
    "熱錢包": "連網的錢包，方便但風險較高",
    "減半": "比特幣每四年新幣產量減半，供給變少",
    "礦工": "用算力維護比特幣網路、賺新幣的人",
    "算力": "全網挖礦的計算力量，代表網路安全程度",
    "恐懼貪婪指數": "市場情緒0到100分，越低越怕、越高越貪",
    "DXY": "美元指數，美元強弱，太強通常壓制比特幣",
    "殖利率": "債券的利息報酬率，越高資金越被吸走",
    "流動性": "市場上錢多不多，錢多資產容易漲",
    "基差": "期貨跟現貨的價差，看槓桿熱不熱",
    "多頭": "看漲、押價格上漲的一方",
    "空頭": "看跌、押價格下跌的一方",
    "軋空": "空頭被迫回補買入，反而把價格推更高",
    "投降": "賠到受不了認賠賣出的階段，常出現在底部附近",
    "週線均線": "過去幾週平均價格連成的線，看長期趨勢",
}

_ZONE_COLORS = [
    (46, 204, 113), (120, 200, 120), (150, 160, 175),
    (240, 180, 60), (240, 120, 60), (230, 60, 60),
]
# sentiment/reverse：紅（悲觀/風險）→綠（樂觀/底部條件）
_ZONE_COLORS_REV = list(reversed(_ZONE_COLORS))


def zone_color(key: str, i: int, n: int):
    """第 i 個區間的顏色，依指標 color_mode 決定方向語意。"""
    colors = _ZONE_COLORS if INDICATORS[key].get(
        "color_mode", "value") == "value" else _ZONE_COLORS_REV
    idx = round(i * (len(colors) - 1) / max(n - 1, 1)) if n > 1 else 0
    return colors[min(idx, len(colors) - 1)]


def classify(key: str, value: float) -> str:
    """回傳值所在判讀區間標籤。"""
    ind = INDICATORS[key]
    for lo, hi, label in ind["zones"]:
        if lo <= value < hi or (value == hi == ind["scale"][1]):
            return label
    return ind["zones"][0][2] if value < ind["scale"][0] \
        else ind["zones"][-1][2]


def format_value(key: str, value: float) -> str:
    return INDICATORS[key]["fmt"].format(value)


def explain_sentence(key: str, value: float) -> str:
    """首次提到指標的口說句：白話意義＋現在在哪個區間。"""
    ind = INDICATORS[key]
    return (f"{ind['name']} {format_value(key, value)}，"
            f"{ind['explain']}，現在在{ind['plain']}的"
            f"「{classify(key, value)}」區間")


def _font(size: int):
    from PIL import ImageFont
    for path in (
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def draw_range_bar(img, box, key: str, value: float,
                   title_size: int = 34, label_size: int = 26):
    """在 img 的 box (x0,y0,x1,y1) 畫判讀範圍條（Mo 19:00 視覺優先）：
    標題（名稱＋值＋白話＋現在區間）、兩端方向語意標籤（哪邊
    悲觀/超賣/熊市底部、哪邊樂觀/超買/牛市頂部）、區間色帶、
    當前值「現在在這」標記、區間標籤。回傳 img。"""
    from PIL import ImageDraw
    ind = INDICATORS[key]
    x0, y0, x1, y1 = box
    d = ImageDraw.Draw(img)
    ts, ls = max(24, title_size), max(24, label_size)
    d.text((x0, y0), f"{ind['name']} {format_value(key, value)}"
           f"（{ind['plain']}）· 現在：{classify(key, value)}",
           font=_font(ts), fill=(255, 255, 255))
    # 兩端方向標籤：左端色＝第一區間色、右端色＝最後區間色
    axis_y = y0 + ts + 6
    left, right = ind["axis"]
    n = len(ind["zones"])
    d.text((x0, axis_y), left, font=_font(ls), fill=zone_color(key, 0, n))
    d.text((x1, axis_y), right, font=_font(ls),
           fill=zone_color(key, n - 1, n), anchor="ra")
    bar_y0 = axis_y + ls + 16
    bar_y1 = min(y1 - ls - 6, bar_y0 + 32)
    lo_s, hi_s = ind["scale"]
    span = hi_s - lo_s or 1.0
    for i, (lo, hi, label) in enumerate(ind["zones"]):
        zx0 = x0 + (max(lo, lo_s) - lo_s) / span * (x1 - x0)
        zx1 = x0 + (min(hi, hi_s) - lo_s) / span * (x1 - x0)
        d.rectangle([zx0, bar_y0, zx1, bar_y1], fill=zone_color(key, i, n))
        tw = d.textlength(label, font=_font(ls))
        if tw < (zx1 - zx0) - 6:
            d.text(((zx0 + zx1) / 2, bar_y1 + 5), label,
                   font=_font(ls), fill=(220, 225, 235), anchor="ma")
    vx = x0 + (min(max(value, lo_s), hi_s) - lo_s) / span * (x1 - x0)
    d.polygon([(vx - 13, bar_y0 - 15), (vx + 13, bar_y0 - 15),
               (vx, bar_y0 - 2)], fill=(255, 220, 60))
    d.line([(vx, bar_y0 - 2), (vx, bar_y1 + 4)],
           fill=(255, 220, 60), width=5)
    # 「現在在這」標籤貼在標記旁，靠邊時往內收不溢出
    tag = "現在在這"
    tw = d.textlength(tag, font=_font(ls))
    left_w = d.textlength(left, font=_font(ls))
    right_w = d.textlength(right, font=_font(ls))
    tx = vx + 18 if vx <= (x0 + x1) / 2 else vx - 18 - tw
    # 避開兩端方向標籤，不重疊
    if tx < x0 + left_w + 12:
        tx = x0 + left_w + 12
    if tx + tw > x1 - right_w - 12:
        tx = x1 - right_w - 12 - tw
    tx = min(max(tx, x0), x1 - tw)
    d.text((tx, bar_y0 - ls - 14), tag, font=_font(ls),
           fill=(255, 220, 60))
    return img


# 指標別名（劇本口語寫法對應 INDICATORS key）
_INDICATOR_ALIASES = {
    "mvrv": ("MVRV",), "mvrv_zscore": ("MVRV Z-Score", "Z-Score", "Z Score"),
    "nupl": ("NUPL",), "sopr": ("SOPR",), "mayer": ("Mayer",),
    "puell": ("Puell",), "fear_greed": ("恐懼貪婪指數", "恐慌指數", "恐懼指數"),
    "supply_loss_pct": ("供應虧損比例",), "funding_rate": ("資金費率",),
    "reserve_risk": ("Reserve Risk",), "rsi_weekly": ("週線 RSI", "RSI"),
    "long_short_ratio": ("多空帳戶比", "多空比"), "vix": ("VIX",),
}


def check_indicator_range_first_use(text: str) -> dict:
    """劇本驗證（Mo 18:59）：只查範圍型指標——首次出現指標值須講
    判讀區間/現在在哪（區間標籤或「低於/高於/代表/區間」線索）。
    一般名詞（ETF、質押、清算等）不強制解釋、不警告。"""
    body = str(text or "")
    unexplained = []
    for key, aliases in _INDICATOR_ALIASES.items():
        hits = [(body.find(a), a) for a in aliases if body.find(a) >= 0]
        if not hits:
            continue
        idx, alias = min(hits)
        window = body[idx + len(alias):idx + 130].split("。")[0].split("；")[0]
        zone_labels = [z[2] for z in INDICATORS[key]["zones"]]
        cues = ("區間", "代表", "意思是", "低於", "高於", "超過",
                "超賣", "低估", "中性", "過熱", "底部", "頂部",
                "悲觀", "熱絡") + tuple(zone_labels)
        if not any(c in window for c in cues):
            unexplained.append(alias)
    return {"ok": not unexplained, "unexplained": unexplained,
            "reason": "" if not unexplained else
            "範圍型指標首次出現未講判讀區間：" + "、".join(unexplained)}


def check_glossary_first_use(text: str) -> dict:
    """相容舊名：Mo 18:59 後只查範圍型指標，一般名詞不強制解釋。"""
    return check_indicator_range_first_use(text)
