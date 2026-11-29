"""Pure technical-indicator calculations used by the market-data pipeline."""

from datetime import timedelta

import presentation


def calc_sma(arr, p):
    sl = arr[-p:]
    return str(presentation.round_usd(sum(sl) / len(sl))) if sl else "0"


def calc_rsi(arr, p=14):
    sl = arr[-(p+1):]
    if len(sl) < 2:
        return "50.00"
    gains = sum(max(0, sl[i]-sl[i-1]) for i in range(1, len(sl)))
    losses = sum(max(0, sl[i-1]-sl[i]) for i in range(1, len(sl)))
    rs = (gains/p) / (1 if losses == 0 else losses/p)
    return f"{100 - (100/(1+rs)):.2f}"


def calculate_rsi_series(closes, period=14):
    if period < 1:
        raise ValueError("RSI period must be positive.")
    values = [None] * len(closes)
    if len(closes) <= period:
        return values
    changes = [closes[index] - closes[index - 1] for index in range(1, len(closes))]
    average_gain = sum(max(change, 0) for change in changes[:period]) / period
    average_loss = sum(max(-change, 0) for change in changes[:period]) / period

    def rsi_value(gain, loss):
        if gain == 0 and loss == 0:
            return 50.0
        if loss == 0:
            return 100.0
        return 100 - 100 / (1 + gain / loss)

    values[period] = rsi_value(average_gain, average_loss)
    for index in range(period + 1, len(closes)):
        change = changes[index - 1]
        average_gain = (average_gain * (period - 1) + max(change, 0)) / period
        average_loss = (average_loss * (period - 1) + max(-change, 0)) / period
        values[index] = rsi_value(average_gain, average_loss)
    return values


def calculate_sma_series(closes, period):
    values = [None] * len(closes)
    if period < 1:
        raise ValueError("SMA period must be positive.")
    running_total = 0.0
    for index, close in enumerate(closes):
        running_total += close
        if index >= period:
            running_total -= closes[index - period]
        if index >= period - 1:
            values[index] = running_total / period
    return values


def calculate_market_structure(history, spot_price, as_of_date):
    if not history:
        raise ValueError("Daily history is required for market-structure analysis.")
    closes = [row["close"] for row in history]
    last_90_days = [
        row for row in history
        if as_of_date - timedelta(days=90) < row["date"] <= as_of_date
    ]
    last_30_days = [
        row for row in history
        if as_of_date - timedelta(days=30) < row["date"] <= as_of_date
    ]
    if not last_90_days or not last_30_days or len(closes) < 200:
        raise ValueError("Insufficient fresh daily history for technical indicators.")

    swing_high = max(last_90_days, key=lambda row: row["high"])
    if spot_price > swing_high["high"]:
        peak_price = spot_price
        peak_date = as_of_date
    else:
        peak_price = swing_high["high"]
        peak_date = swing_high["date"]

    running_peak = 0.0
    maximum_drawdown = 0.0
    drawdown_peak_date = None
    drawdown_trough_date = None
    for row in last_90_days:
        if row["high"] >= running_peak:
            running_peak = row["high"]
            drawdown_peak_date = row["date"]
        drawdown = row["low"] / running_peak - 1
        if drawdown < maximum_drawdown:
            maximum_drawdown = drawdown
            drawdown_trough_date = row["date"]

    sma_100 = sum(closes[-100:]) / 100
    sma_200 = sum(closes[-200:]) / 200
    return {
        "spot_price": spot_price,
        "swing_high": peak_price,
        "swing_high_date": peak_date,
        "days_since_high": max(0, (as_of_date - peak_date).days),
        "current_drawdown_pct": min(0.0, (spot_price / peak_price - 1) * 100),
        "maximum_drawdown_pct": maximum_drawdown * 100,
        "maximum_drawdown_peak_date": drawdown_peak_date,
        "maximum_drawdown_trough_date": drawdown_trough_date,
        "support": min(row["low"] for row in last_30_days),
        "resistance": max(row["high"] for row in last_30_days),
        "sma_100": sma_100,
        "sma_200": sma_200,
        "sma_100_deviation_pct": (spot_price / sma_100 - 1) * 100,
        "sma_200_deviation_pct": (spot_price / sma_200 - 1) * 100,
        "rsi_series": calculate_rsi_series(closes),
    }


def find_rsi_oversold_events(history, rsi_series, as_of_date, threshold=30):
    cutoff_date = as_of_date - timedelta(days=180)
    events = []
    active_event = None
    for row, rsi_value in zip(history, rsi_series):
        if rsi_value is None:
            continue
        if rsi_value < threshold:
            if active_event is None:
                active_event = {
                    "start_date": row["date"],
                    "low_date": row["date"],
                    "low_rsi": rsi_value,
                }
            elif rsi_value < active_event["low_rsi"]:
                active_event["low_date"] = row["date"]
                active_event["low_rsi"] = rsi_value
        elif active_event is not None:
            active_event["end_date"] = row["date"]
            events.append(active_event)
            active_event = None
    if active_event is not None:
        active_event["end_date"] = history[-1]["date"]
        events.append(active_event)
    return [
        event for event in events
        if cutoff_date <= event["start_date"] <= as_of_date
    ]


# ── 大戶散戶籌碼動向與鏈上數據 ──────────────────────────────────────────
