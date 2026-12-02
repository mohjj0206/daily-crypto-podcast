"""DCA ledger scheduling, valuation, and persistence.

Network access is injected by the market-data facade so this module can be
unit-tested without external APIs.
"""

import json
import math
import os
from datetime import datetime, timedelta


def latest_close_on_or_before(closes, target_date, max_age_days=7):
    available_dates = [date for date in closes if date <= target_date]
    if not available_dates:
        return None
    latest_date = max(available_dates)
    if (target_date - latest_date).days > max_age_days:
        return None
    return closes[latest_date]


def scheduled_dca_dates(start_date, end_date):
    dates = []
    year, month = start_date.year, start_date.month
    while (year, month) <= (end_date.year, end_date.month):
        for day in (25,):
            try:
                scheduled_date = datetime(year, month, day).date()
            except ValueError:
                continue
            if start_date <= scheduled_date <= end_date:
                dates.append(scheduled_date)
        if month == 12:
            year, month = year + 1, 1
        else:
            month += 1
    return dates


def update_dca_portfolio(
    current_btc_usd,
    now_tw,
    *,
    fetch_yahoo_daily_closes,
    fetch_historical_btc_close,
    ledger_path="dca_portfolio.json",
):
    current_btc_usd = float(current_btc_usd)
    if not math.isfinite(current_btc_usd) or current_btc_usd <= 0:
        raise ValueError("current_btc_usd must be a positive finite price.")
    today = now_tw.date()
    start_date = datetime(2025, 10, 25).date()
    schedule_dates = scheduled_dca_dates(start_date, today)

    if os.path.exists(ledger_path):
        with open(ledger_path, encoding="utf-8") as ledger_file:
            portfolio = json.load(ledger_file)
        if not isinstance(portfolio, dict) or not isinstance(portfolio.get("records"), list):
            raise ValueError(f"{ledger_path} must contain a JSON object with a records list.")
    else:
        portfolio = {"records": []}

    records = portfolio["records"]
    if any(not isinstance(record, dict) or not record.get("date") for record in records):
        raise ValueError(f"{ledger_path} contains a record without a date.")
    record_dates = []
    for record in records:
        try:
            record_dates.append(datetime.fromisoformat(record["date"]).date())
        except (TypeError, ValueError) as error:
            raise ValueError(f"{ledger_path} contains an invalid DCA date.") from error
    expected_record_fields = {
        "date", "twd_invested", "btc_price_usd", "btc_price_twd",
        "twd_rate", "btc_bought",
    }
    if records and (
        portfolio.get("start_date") != start_date.isoformat()
        or portfolio.get("schedule_days") != [25]
        or any(
            date.day != 25 or date < start_date or date not in schedule_dates
            or record["date"] != date.isoformat()
            for record, date in zip(records, record_dates)
        )
        or any(not expected_record_fields.issubset(record) for record in records)
        or any(record.get("twd_invested") != 10000 for record in records)
    ):
        print("Resetting legacy DCA records to the monthly 25th-only schedule.")
        portfolio = {"records": []}
        records = portfolio["records"]
    existing_dates = {record["date"] for record in records}
    if len(existing_dates) != len(records):
        raise ValueError(f"{ledger_path} contains duplicate DCA dates.")
    missing_dates = [date for date in schedule_dates if date.isoformat() not in existing_dates]
    historical_fx = {}
    historical_fx_failed = False
    if missing_dates:
        first_missing = min(missing_dates)
        try:
            historical_fx = fetch_yahoo_daily_closes(
                "USDTWD=X", first_missing - timedelta(days=7), today
            )
        except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
            historical_fx_failed = True
            print(f"Historical USDTWD rate lookup failed; using 32.5 where unavailable: {error}")

        historical_btc = {}
        try:
            historical_btc = fetch_yahoo_daily_closes("BTC-USD", min(missing_dates), today)
        except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
            print(f"[DCA] Yahoo 批次 BTC 歷史價失敗，改走逐日備援：{error}")
        for deposit_date in missing_dates:
            btc_price = historical_btc.get(deposit_date)
            if btc_price is None or btc_price <= 0:
                btc_price = fetch_historical_btc_close(
                    deposit_date.isoformat(), current_btc_usd
                )
            if btc_price is None or btc_price <= 0:
                print(f"[DCA] 略過 {deposit_date.isoformat()}，沒有可用的 BTC 成交價。")
                continue
            twd_rate = latest_close_on_or_before(historical_fx, deposit_date)
            if twd_rate is None or twd_rate <= 0:
                if not historical_fx_failed:
                    print(
                        f"No recent USDTWD close for {deposit_date.isoformat()}; "
                        "using the fallback rate 32.5."
                    )
                twd_rate = 32.5
            usd_invested = 10000 / twd_rate
            btc_bought = round(usd_invested / btc_price, 8)
            records.append({
                "date": deposit_date.isoformat(),
                "twd_invested": 10000,
                "usd_invested": round(usd_invested, 2),
                "btc_price_usd": round(btc_price, 2),
                "btc_price_twd": round(btc_price * twd_rate, 2),
                "twd_rate": round(twd_rate, 4),
                "btc_bought": btc_bought,
            })

    records.sort(key=lambda record: record["date"])
    current_fx = {}
    try:
        current_fx = fetch_yahoo_daily_closes(
            "USDTWD=X", today - timedelta(days=7), today
        )
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        raise RuntimeError(
            f"Unable to obtain a fresh USDTWD rate for current DCA valuation: {error}"
        ) from error
    current_twd_rate = latest_close_on_or_before(
        current_fx, today, max_age_days=4
    )
    if current_twd_rate is None or current_twd_rate <= 0:
        raise RuntimeError(
            "No USDTWD close from the last 4 days; refusing stale DCA valuation."
        )

    monthly_totals = {}
    total_twd = 0
    total_usd_invested = 0.0
    total_btc = 0.0
    for record in records:
        record_month = record["date"][:7]
        month = monthly_totals.setdefault(
            record_month, {"twd_invested": 0, "btc_bought": 0.0}
        )
        twd_invested = float(record["twd_invested"])
        twd_rate = float(record["twd_rate"])
        btc_bought = float(record["btc_bought"])
        month["twd_invested"] += twd_invested
        month["btc_bought"] += btc_bought
        usd_invested = round(twd_invested / twd_rate, 2)
        record["usd_invested"] = usd_invested
        total_twd += twd_invested
        total_usd_invested += usd_invested
        total_btc += btc_bought

    if total_btc <= 0:
        raise RuntimeError("The DCA portfolio has no valid accumulated BTC.")
    current_market_value_usd = total_btc * float(current_btc_usd)
    current_market_value_twd = current_market_value_usd * current_twd_rate
    unrealized_pnl_usd = current_market_value_usd - total_usd_invested
    unrealized_pnl_twd = current_market_value_twd - total_twd
    monthly_summary = {
        month: {
            "twd_invested": totals["twd_invested"],
            "btc_bought": f"{totals['btc_bought']:.8f}",
        }
        for month, totals in sorted(monthly_totals.items())
    }
    portfolio.update({
        "start_date": start_date.isoformat(),
        "monthly_contribution_twd": 10000,
        "schedule_days": [25],
        "contribution_note": (
            f"自 {start_date.isoformat()} 起，每月 25 日固定投入 NT$10,000"
            "（依當日 USD/TWD 匯率換算為美元買進 BTC）。"
        ),
        "records": records,
        "monthly_summary": monthly_summary,
        "total_twd": total_twd,
        "total_btc": f"{total_btc:.8f}",
        "avg_buy_price_twd": round(total_twd / total_btc, 2),
        "avg_buy_price_usd": round(total_usd_invested / total_btc, 2),
        "current_btc_usd": round(float(current_btc_usd), 2),
        "current_twd_rate": round(current_twd_rate, 4),
        "current_market_value_usd": round(current_market_value_usd, 2),
        "current_market_value_twd": round(current_market_value_twd, 2),
        "unrealized_pnl_usd": round(unrealized_pnl_usd, 2),
        "unrealized_pnl_twd": round(unrealized_pnl_twd, 2),
        "total_invested_usd": round(total_usd_invested, 2),
        "current_value_usd": round(current_market_value_usd, 2),
        "roi_pct": round((current_market_value_usd / total_usd_invested - 1) * 100, 2),
        "total_return_pct": round(
            (current_market_value_twd / total_twd - 1) * 100, 2
        ),
    })
    with open(ledger_path, "w", encoding="utf-8") as ledger_file:
        json.dump(portfolio, ledger_file, ensure_ascii=False, indent=2)
        ledger_file.write("\n")
    return portfolio


def dca_usd_view(portfolio, current_btc_usd):
    """歷史 JSON 仍保留台幣入帳欄位；播報只使用這裡換算後的美元視圖。

    週末或非 25 日沒有新成交時，沿用 records 裡最近有效部位，
    再用當下 BTC 美元現價重算市值與報酬，不因平假日把報酬打成 0。
    """
    records = [row for row in portfolio.get("records", []) if isinstance(row, dict)]
    if not records:
        return None
    total_usd = 0.0
    total_btc = 0.0
    for record in records:
        stored_usd = record.get("usd_invested")
        if stored_usd not in (None, ""):
            total_usd += float(stored_usd)
        else:
            rate = float(record.get("twd_rate") or 0)
            invested_twd = float(record.get("twd_invested") or 0)
            if rate <= 0:
                continue
            total_usd += invested_twd / rate
        total_btc += float(record.get("btc_bought") or 0)
    price = float(current_btc_usd)
    if total_btc <= 0 or total_usd <= 0 or price <= 0:
        return None
    current_value = total_btc * price
    roi_pct = (current_value / total_usd - 1) * 100
    latest = max(records, key=lambda row: str(row.get("date") or ""))
    return {
        "total_invested": round(total_usd, 2),
        "current_value": round(current_value, 2),
        "total_btc": f"{total_btc:.8f}",
        "roi_pct": round(roi_pct, 2),
        "avg_buy_price_usd": round(total_usd / total_btc, 2),
        "latest_date": latest.get("date"),
        "latest_price_usd": float(latest.get("btc_price_usd") or 0),
        "monthly_usd": round(float(latest.get("twd_invested") or 0) / float(latest.get("twd_rate") or 1), 2),
    }


def load_dca_usd_snapshot(current_btc_usd, ledger_path="dca_portfolio.json"):
    if not os.path.exists(ledger_path):
        return None
    with open(ledger_path, encoding="utf-8") as ledger_file:
        portfolio = json.load(ledger_file)
    if not isinstance(portfolio, dict):
        return None
    return dca_usd_view(portfolio, current_btc_usd)
