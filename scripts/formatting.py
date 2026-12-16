"""共用金融數據顯示格式；避免不同影片流程各自實作報價精度。"""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

# 數字語意標籤（run 49131675876：+52.65% 是「近30日現貨成交量增幅」，
# 卻被四處模板寫成 BTC 24H 漲幅）。數字進模板前必須帶標籤，模板按語意
# 選句式；語意不明的數字不得預設為漲幅。
PCT_KIND_PRICE_CHANGE_24H = "price_change_24h"
PCT_KIND_SPOT_VOLUME_CHANGE = "spot_volume_change"
PCT_KIND_UNKNOWN = "unknown"


@dataclass(frozen=True)
class TaggedPercent:
    """帶語意標籤的百分比數字：value 是數值，kind 是語意，
    label 是上屏顯示的口徑（例如 "24H"、"近30日現貨成交量"）。
    模板只從這裡拿語意，不得再從裸數字反推它是漲幅還是成交量增幅。"""

    value: float
    kind: str
    label: str

    @property
    def signed_text(self):
        """帶符號的數值本身，例如 "+52.65%"（不含口徑）。"""
        return f"{float(self.value):+.2f}%"

    def display_text(self):
        """上屏完整寫法：口徑＋帶符號數值，例如 "24H +2.82%"、
        "近30日現貨成交量 +52.65%"。unknown 沒有可信口徑，回空字串，
        呼叫端不得把它當漲幅印出來。"""
        if self.kind == PCT_KIND_UNKNOWN or not self.label:
            return ""
        return f"{self.label} {self.signed_text}"


def normalize_pct_arg(pct):
    """模板入口的單一歸一化點：TaggedPercent 原樣通過；舊的裸 float
    視為歷史約定（劇本現價旁括號內的數字＝24H 漲跌，見
    script_market_numbers 的括號規則）；None／unknown 回 None——
    語意不明時模板不得預設它是漲幅。"""
    if pct is None:
        return None
    if isinstance(pct, TaggedPercent):
        if pct.kind == PCT_KIND_UNKNOWN:
            return None
        return pct
    if isinstance(pct, bool):
        raise TypeError("pct 不得是布林值")
    if isinstance(pct, (int, float)):
        return TaggedPercent(float(pct), PCT_KIND_PRICE_CHANGE_24H, "24H")
    raise TypeError(f"pct 必須是 TaggedPercent、數字或 None，得到 {type(pct).__name__}")


def round_usd(value):
    """金額用四捨五入，不用銀行家捨入。"""
    cleaned = str(value).replace(",", "").replace("$", "").strip()
    return int(Decimal(cleaned).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def format_usd_price(price):
    """分級幣價格式化：≥100 整數、10–100 兩位、<10 四位。"""
    value = float(price)
    if value >= 100:
        return f"${value:,.0f}"
    if value >= 10:
        return f"${value:.2f}"
    return f"${value:.4f}"


def format_usd(value):
    """BTC、ETH、SOL、ZEC 等高價幣報價四捨五入到整數。"""
    rounded = round_usd(value)
    sign = "-" if rounded < 0 else ""
    return f"{sign}$" + f"{abs(rounded):,}"


def format_coin_price(symbol, value):
    """依幣種固定精度：BTC/ETH/SOL/ZEC 整數；XRP/ADA 保留四位小數。"""
    code = str(symbol or "").upper()
    number = float(value)
    sign = "-" if number < 0 else ""
    if code in {"XRP", "ADA"}:
        return f"{sign}$" + f"{abs(number):,.4f}"
    if code in {"BTC", "ETH", "SOL", "ZEC"}:
        return format_usd(number)
    return format_usd_price(number)


def format_mvrv(value, mvrv_type="z_score"):
    """MVRV 無單位鏈上指標，固定兩位小數。"""
    return f"{float(value):.2f}"


def classify_mvrv_zscore(value):
    """MVRV Z-Score 估值區判讀（門檻與 docs/LAOMO_INDICATOR_REGISTRY.md 一致）。"""
    number = float(value)
    if number < 0:
        return "綠色底部區"
    if number < 1:
        return "低估區"
    if number < 3:
        return "中性區"
    if number < 5:
        return "偏熱區"
    if number < 7:
        return "過熱區"
    return "歷史頂部紅區"


def format_metric(value, kind):
    """統一幣價、百分比、比值與市值／成交量的顯示精度。"""
    number = float(value)
    if kind == "price":
        return format_usd_price(number)
    if kind == "percent":
        return f"{number:+.2f}%"
    if kind == "ratio":
        return f"{number:.2f}"
    if kind == "mvrv":
        return format_mvrv(number)
    if kind == "btc":
        return f"{number:.8f}"
    if kind == "compact":
        sign = "-" if number < 0 else ""
        magnitude = abs(number)
        if magnitude >= 1_000_000_000_000:
            return f"{sign}${magnitude / 1_000_000_000_000:.2f}T"
        if magnitude >= 1_000_000_000:
            return f"{sign}${magnitude / 1_000_000_000:.2f}B"
        if magnitude >= 1_000_000:
            return f"{sign}${magnitude / 1_000_000:.2f}M"
        return format_usd(number)
    raise ValueError(f"unknown metric kind: {kind}")
