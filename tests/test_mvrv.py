"""MVRV Z-Score 離線測試：CapRealUSD 403 後改用 CapMVRVCur 推實現市值（不打網路）。"""
import os
import statistics
import sys
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import data.mvrv as mvrv_mod


def _fake_rows(days=400, market_cap=2.0e12, mvrv_ratio=2.0):
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    rows = []
    for i in range(days):
        day = today - timedelta(days=days - 1 - i)
        # 市值線性成長，讓歷史標準差非零且可手算驗證
        cap = market_cap * (0.5 + 0.5 * i / (days - 1))
        rows.append({
            "time": day.strftime("%Y-%m-%dT00:00:00.000000000Z"),
            "CapMrktCurUSD": str(cap),
            "CapMVRVCur": str(mvrv_ratio),
        })
    return rows


def test_mvrv_zscore_derives_realized_cap_from_mvrv_ratio(tmp_path=None):
    rows = _fake_rows()
    captured = {}

    def fake_fetch_json(url, **kwargs):
        captured["url"] = url
        return {"data": rows}

    with mock.patch.object(mvrv_mod, "fetch_json", fake_fetch_json):
        result = mvrv_mod.fetch_btc_mvrv()

    assert result is not None
    # 不再請求已 403 的 CapRealUSD，改抓 CapMVRVCur
    assert "CapRealUSD" not in captured["url"]
    assert "CapMVRVCur" in captured["url"]
    # 實現市值 = 最新市值 / MVRV = 2e12 / 2
    assert result["market_cap"] == 2.0e12
    assert result["realized_cap"] == 1.0e12
    caps = [float(r["CapMrktCurUSD"]) for r in rows]
    expected_z = (2.0e12 - 1.0e12) / statistics.pstdev(caps)
    assert abs(result["value"] - round(expected_z, 2)) < 0.01
    assert result["mvrv_type"] == "z_score"
    assert result["is_estimate"] is False


def test_mvrv_zscore_skips_rows_without_valid_mvrv():
    rows = _fake_rows()
    for row in rows[-2:]:
        row["CapMVRVCur"] = None  # 最新 2 天無 MVRV，應退回更早的有效列（仍在 3 天新鮮度內）
    with mock.patch.object(mvrv_mod, "fetch_json", lambda url, **kw: {"data": rows}):
        result = mvrv_mod.fetch_btc_mvrv()
    assert result is not None
    assert result["realized_cap"] == result["market_cap"] / 2.0
