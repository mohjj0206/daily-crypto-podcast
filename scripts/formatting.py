"""共用金融數據顯示格式；避免不同影片流程各自實作報價精度。"""

from decimal import Decimal, ROUND_HALF_UP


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
