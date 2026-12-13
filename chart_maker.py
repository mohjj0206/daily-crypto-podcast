import hashlib
import os
import tempfile
import calendar
from datetime import datetime
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.font_manager import FontProperties
import market_data
import presentation


def _latest_value_label(dataset, latest_text, latest_date):
    """Latest-point annotation for an editorial chart.

    同一幀兩種價格（run 49131675876：圖內「最新 $47,796」vs 疊層「現價
    $47,758」）：圖內最後一點是日線收盤價，不是即時現價，標註必須寫明
    「收盤」＋日期，否則觀眾以為現價有兩個數字。RSI／市值／鏈上數據
    不是價格，沿用「最新 ＋數值」。
    """
    if dataset in {"btc_price", "eth_price"}:
        return f"最新收盤 {latest_text}（{latest_date.strftime('%m/%d')}）"
    return f"最新 {latest_text}"


def get_chart_font():
    font_paths = (
        r"C:\Windows\Fonts\msjh.ttc",
        r"C:\Windows\Fonts\mingliu.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    )
    font_path = next((path for path in font_paths if os.path.isfile(path)), None)
    if font_path is None:
        raise RuntimeError("No supported Traditional Chinese chart font is installed.")
    return FontProperties(fname=font_path)


TECH_CHART_TITLE_FONT_SIZE = 24
TECH_CHART_TICK_FONT_SIZE = 18
TECH_CHART_ANNOTATION_FONT_SIZE = 26
TECH_CHART_LEGEND_FONT_SIZE = 18
EDITORIAL_CHART_TITLE_FONT_SIZE = 26
EDITORIAL_CHART_TICK_FONT_SIZE = 18
# Revideo reserves the bottom 20% of every 16:9 scene for subtitles and host avatars.
EDITORIAL_CHART_CONTENT_RECT = (0.04, 0.22, 0.98, 0.96)
EDITORIAL_CHART_VALUE_FONT_SIZE = 20
EDITORIAL_CHART_FOOTNOTE_FONT_SIZE = 14

# 淺底圖表（Daily 第六輪亮度修復，項目 1）：深色圖表是亮度連三輪下跌的主因
# （run 49131675876 獨立實測 28.40；圖表段幀亮度僅 23–27；第五輪自報 53.3
# 只是解析填色估算，實測只有 28.40——估算不可信）。全片幾乎都是全幅圖表，
# 圖表底色 #0B0F19（亮度約 11）直接決定成片亮度。改為淺底＋深色文字＋深色
# 數據色：圖面平均亮度約 200+，成片實測亮度回到 40 以上。所有數據色都選
# 在白底上對比 ≥4.5 的深色版（原霓虹色只適合深底）。
LIGHT_CHART_FIG_BG = "#F2F5F9"
LIGHT_CHART_AXES_BG = "#FFFFFF"
LIGHT_CHART_INK = "#0F1E33"
LIGHT_CHART_MUTED = "#44576E"
LIGHT_CHART_GRID = "#C9D4E0"
LIGHT_CHART_SPINE = "#8CA0B5"
LIGHT_CHART_UP = "#0E7490"
LIGHT_CHART_DOWN = "#DC2626"
LIGHT_CHART_GOLD = "#B45309"
LIGHT_CHART_PURPLE = "#7C3AED"
LIGHT_CHART_GREEN = "#15803D"
LIGHT_CHART_BAR_UP = "#16A34A"
LIGHT_CHART_BAR_DOWN = "#DC2626"
# 數值標註用白底小 pill：即使標註貼近座標軸或列標籤，也不會糊成一團
# （run 49131675876：ADA 列被長條蓋成「AD1.64%」就是無底標註疊上列標籤）。
LIGHT_CHART_LABEL_BBOX = {"boxstyle": "round,pad=0.25", "fc": "#FFFFFF", "ec": "#C9D4E0", "alpha": 0.95}

def generate_technical_charts(btc_history, btc_metrics, oversold_events):
    chart_dir = tempfile.TemporaryDirectory(prefix="crypto_technical_charts_")
    try:
        font = get_chart_font()
        legend_font = font.copy()
        legend_font.set_size(TECH_CHART_LEGEND_FONT_SIZE)
        closes = [row["close"] for row in btc_history]
        sma_100 = market_data.calculate_sma_series(closes, 100)
        sma_200 = market_data.calculate_sma_series(closes, 200)
        rsi_series = btc_metrics["rsi_series"]
        chart_color = LIGHT_CHART_FIG_BG
        panel_color = LIGHT_CHART_AXES_BG
        grid_color = LIGHT_CHART_GRID
        price_path = os.path.join(chart_dir.name, "btc_price_structure.png")
        rsi_path = os.path.join(chart_dir.name, "btc_rsi_oversold.png")

        visible_start = max(0, len(btc_history) - 90)
        visible = btc_history[visible_start:]
        dates = [
            datetime.fromisoformat(row["date"].replace("Z", "+00:00"))
            if isinstance(row["date"], str) else row["date"]
            for row in visible
        ]
        fig, ax = plt.subplots(figsize=(13, 7.5), dpi=300)
        fig.patch.set_facecolor(chart_color)
        ax.set_facecolor(panel_color)
        visible_closes = closes[visible_start:]
        price_trend_color = (
            LIGHT_CHART_DOWN if len(visible_closes) > 1 and visible_closes[-1] < visible_closes[0]
            else LIGHT_CHART_UP
        )
        ax.plot(
            dates, visible_closes, color=price_trend_color, linewidth=3.6,
            label="BTC 收盤價",
        )
        ax.scatter([dates[-1]], [visible_closes[-1]], s=96, color=price_trend_color,
                   edgecolors=LIGHT_CHART_INK, linewidths=1.0, zorder=7)
        ax.annotate(
            f"最新 {presentation.format_usd(visible_closes[-1])}",
            xy=(dates[-1], visible_closes[-1]), xytext=(-10, 16),
            textcoords="offset points", ha="right", color=LIGHT_CHART_INK,
            fontsize=TECH_CHART_ANNOTATION_FONT_SIZE, fontproperties=font,
            fontweight="bold", bbox=dict(LIGHT_CHART_LABEL_BBOX),
        )
        ax.plot(
            dates, sma_100[visible_start:], color=LIGHT_CHART_GOLD, linewidth=2.4,
            label="100 日線",
        )
        ax.plot(
            dates, sma_200[visible_start:], color=LIGHT_CHART_PURPLE, linewidth=2.4,
            label="200 日線",
        )
        ax.axhline(
            btc_metrics["resistance"], color=LIGHT_CHART_DOWN, linestyle="--",
            linewidth=2.0, label=f"30 日壓力 {presentation.format_usd(btc_metrics['resistance'])}",
        )
        ax.axhline(
            btc_metrics["support"], color=LIGHT_CHART_GREEN, linestyle="--",
            linewidth=2.0, label=f"30 日支撐 {presentation.format_usd(btc_metrics['support'])}",
        )
        ax.set_title(
            "BTC 價格結構與關鍵多空攻防圖", color=LIGHT_CHART_INK,
            fontsize=TECH_CHART_TITLE_FONT_SIZE, fontweight="bold", fontproperties=font, pad=16,
        )
        ax.text(
            0.015, 0.97,
            f"現價 {presentation.format_usd(btc_metrics['spot_price'])}"
            f"  |  距 90 日高點 {btc_metrics['days_since_high']} 天"
            f"  |  回撤 {btc_metrics['current_drawdown_pct']:.2f}%"
            f"  |  最大回撤 {btc_metrics['maximum_drawdown_pct']:.2f}%",
            transform=ax.transAxes, va="top", color=LIGHT_CHART_INK, fontsize=TECH_CHART_ANNOTATION_FONT_SIZE,
            fontproperties=font,
        )
        # 90-day BTC chart: keep 4–6 evenly spaced ticks so date labels never collide.
        ax.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=4, maxticks=6))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%m/%d"))
        ax.tick_params(axis="x", labelrotation=0, pad=8)
        ax.yaxis.set_major_formatter(
            plt.FuncFormatter(lambda value, _: presentation.format_usd(value))
        )
        ax.tick_params(colors=LIGHT_CHART_MUTED, labelsize=TECH_CHART_TICK_FONT_SIZE)
        ax.grid(color=grid_color, linewidth=0.9)
        for spine in ax.spines.values():
            spine.set_color(LIGHT_CHART_SPINE)
        ax.legend(
            loc="upper left", bbox_to_anchor=(0, 0.90), ncol=2,
            facecolor=panel_color, edgecolor=LIGHT_CHART_GRID, labelcolor=LIGHT_CHART_INK,
            prop=legend_font,
        )
        fig.tight_layout()
        fig.savefig(price_path, facecolor=chart_color, dpi=300)
        plt.close(fig)

        visible_start = max(0, len(btc_history) - 180)
        visible_history = btc_history[visible_start:]
        visible_rsi = rsi_series[visible_start:]
        rsi_dates = [
            datetime.fromisoformat(row["date"].replace("Z", "+00:00"))
            if isinstance(row["date"], str) else row["date"]
            for row, value in zip(visible_history, visible_rsi)
            if value is not None
        ]
        rsi_values = [value for value in visible_rsi if value is not None]
        fig, ax = plt.subplots(figsize=(13, 7.5), dpi=300)
        fig.patch.set_facecolor(chart_color)
        ax.set_facecolor(panel_color)
        ax.axhspan(70, 100, color=LIGHT_CHART_DOWN, alpha=0.10)
        ax.axhspan(0, 30, color=LIGHT_CHART_GREEN, alpha=0.10)
        ax.plot(rsi_dates, rsi_values, color=LIGHT_CHART_UP, linewidth=2.6, label="14 日 RSI")
        ax.axhline(70, color=LIGHT_CHART_DOWN, linestyle="--", linewidth=1.6, label="70 超買")
        ax.axhline(30, color=LIGHT_CHART_GREEN, linestyle="--", linewidth=1.6, label="30 超賣")
        for index, event in enumerate(oversold_events):
            ax.scatter(
                datetime.fromisoformat(event["low_date"].replace("Z", "+00:00"))
                if isinstance(event["low_date"], str) else event["low_date"],
                event["low_rsi"], s=62,
                color=LIGHT_CHART_GOLD, edgecolors=LIGHT_CHART_INK, linewidths=1.0,
                zorder=5, label="歷史超賣區段低點" if index == 0 else None,
            )
        latest_rsi = next(
            (value for value in reversed(rsi_series) if value is not None), None
        )
        if latest_rsi is not None:
            ax.scatter(
                datetime.fromisoformat(btc_history[-1]["date"].replace("Z", "+00:00"))
                if isinstance(btc_history[-1]["date"], str) else btc_history[-1]["date"],
                latest_rsi, s=84, marker="D",
                color=LIGHT_CHART_DOWN, edgecolors=LIGHT_CHART_INK, linewidths=0.8,
                zorder=6, label=f"最新 RSI {latest_rsi:.1f}",
            )
        ax.set_ylim(0, 100)
        ax.set_title(
            "BTC 14 日 RSI 歷史超賣與底部對比圖", color=LIGHT_CHART_INK,
            fontsize=24, fontweight="bold", fontproperties=font, pad=16,
        )
        ax.text(
            0.015, 0.97,
            f"近 180 日超賣區段 {len(oversold_events)} 次；"
            "歷史低點不代表未來價格底部",
            transform=ax.transAxes, va="top", color=LIGHT_CHART_INK, fontsize=14,
            fontproperties=font,
        )
        ax.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=4, maxticks=6))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%m/%d"))
        ax.tick_params(axis="x", labelrotation=0, pad=7)
        ax.tick_params(colors=LIGHT_CHART_MUTED, labelsize=16)
        ax.grid(color=grid_color, linewidth=0.9)
        for spine in ax.spines.values():
            spine.set_color(LIGHT_CHART_SPINE)
        ax.legend(
            loc="upper right", facecolor=panel_color, edgecolor=LIGHT_CHART_GRID,
            labelcolor=LIGHT_CHART_INK, prop=font, fontsize=9,
        )
        fig.tight_layout()
        fig.savefig(rsi_path, facecolor=chart_color, dpi=300)
        plt.close(fig)
        return {"price": price_path, "rsi": rsi_path}, chart_dir
    except Exception:
        chart_dir.cleanup()
        raise


def generate_dca_chart(portfolio, now_tw):
    today = now_tw.date()
    start_date = datetime.fromisoformat(portfolio["start_date"]).date()
    chart_font_path = next(
        (
            path for path in (
                "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
                "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
                "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
                "C:\\Windows\\Fonts\\msyhbd.ttc",
                "C:\\Windows\\Fonts\\msyh.ttc",
            )
            if os.path.exists(path)
        ),
        None,
    )
    chart_font = (
        FontProperties(fname=chart_font_path, size=14, weight="bold")
        if chart_font_path
        else FontProperties(size=14, weight="bold")
    )
    btc_history = market_data.fetch_yahoo_daily_closes("BTC-USD", start_date, today)

    month_ends = []
    year, month = start_date.year, start_date.month
    while (year, month) <= (today.year, today.month):
        month_end = datetime(
            year, month, calendar.monthrange(year, month)[1]
        ).date()
        month_ends.append((f"{year}-{month:02d}", min(month_end, today)))
        if month == 12:
            year, month = year + 1, 1
        else:
            month += 1

    records = portfolio["records"]
    invested_values = []
    market_values = []
    for month_key, valuation_date in month_ends:
        cumulative_records = [
            record for record in records if record["date"] <= valuation_date.isoformat()
        ]
        invested = sum(
            float(record["twd_invested"]) / float(record["twd_rate"])
            for record in cumulative_records
            if float(record.get("twd_rate") or 0) > 0
        )
        accumulated_btc = sum(float(record["btc_bought"]) for record in cumulative_records)
        if month_key == today.strftime("%Y-%m"):
            btc_price = float(portfolio["current_btc_usd"])
        else:
            btc_price = market_data.latest_close_on_or_before(btc_history, valuation_date)
            if btc_price is None or btc_price <= 0:
                raise RuntimeError(
                    f"Missing BTC-USD month-end price for {valuation_date.isoformat()}."
                )
        invested_values.append(invested)
        market_values.append(accumulated_btc * btc_price)

    months = [m for m, _ in month_ends]
    fig, axis = plt.subplots(figsize=(7.2, 5.2), dpi=300)
    fig.patch.set_facecolor("#111827")
    axis.set_facecolor("#0f172a")
    bar_colors = [
        "#f87171" if value >= cost else "#4ade80"
        for value, cost in zip(market_values, invested_values)
    ]
    axis.bar(months, market_values, color=bar_colors, alpha=0.58, label="月底資產總市值")
    axis.plot(
        months, invested_values, color="#fbbf24", marker="o",
        linewidth=2.8, markersize=4, label="累計投入美元成本",
    )
    axis.set_title(
        "每月投入美元與資產市值",
        color="white", fontsize=18, fontweight="bold",
        fontproperties=chart_font, pad=12,
    )
    axis.set_ylabel(
        "USD", color="#cbd5e1", fontsize=14, fontweight="bold",
        fontproperties=chart_font,
    )
    axis.tick_params(axis="x", colors="#cbd5e1", labelrotation=45, labelsize=14, pad=6)
    axis.yaxis.set_major_formatter(
        plt.FuncFormatter(lambda value, _: presentation.format_usd(value))
    )
    axis.tick_params(axis="y", colors="#cbd5e1", labelsize=14)
    for tick_label in axis.get_xticklabels() + axis.get_yticklabels():
        tick_label.set_fontproperties(chart_font)
    axis.grid(axis="y", color="#475569", linewidth=0.9, alpha=0.8)
    for spine in ("top", "right"):
        axis.spines[spine].set_visible(False)
    for spine in ("bottom", "left"):
        axis.spines[spine].set_color("#475569")
    axis.legend(
        loc="upper left", facecolor="#1e293b", edgecolor="none",
        labelcolor="white", ncol=2, prop=chart_font,
    )
    fig.tight_layout()
    output_path = "chart_dca.png"
    fig.savefig(output_path, facecolor="#111827")
    plt.close(fig)
    return output_path


def generate_dual_chart(cdata, output_path="chart_dual.png"):
    plot_tick_font = FontProperties(size=14, weight="bold")
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 7.5), dpi=220)
    fig.patch.set_facecolor(LIGHT_CHART_FIG_BG)
    for ax, name, col in [(ax1, "BTC", "#0E7490"), (ax2, "ETH", "#7C3AED")]:
        cl = cdata[name][0][-100:]
        ma = [sum(cl[max(0, i-19):i+1])/len(cl[max(0, i-19):i+1]) for i in range(len(cl))]
        ax.set_facecolor(LIGHT_CHART_AXES_BG)
        ax.plot(cl, color=col, linewidth=2.8, label=f"{name} Close")
        ax.plot(ma, color=LIGHT_CHART_GOLD, linewidth=2.0, linestyle="--", label="20D MA")
        ax.set_title(
            f"{name} 100D Trend", color=LIGHT_CHART_INK, fontsize=18,
            fontweight="bold",
        )
        ax.yaxis.set_major_formatter(
            plt.FuncFormatter(lambda value, _: presentation.format_usd(value))
        )
        ax.tick_params(colors=LIGHT_CHART_MUTED, labelsize=14)
        for tick_label in ax.get_xticklabels() + ax.get_yticklabels():
            tick_label.set_fontproperties(plot_tick_font)
        ax.grid(color=LIGHT_CHART_GRID, linewidth=0.9)
        ax.legend(
            facecolor=LIGHT_CHART_AXES_BG, edgecolor=LIGHT_CHART_GRID,
            labelcolor=LIGHT_CHART_INK,
            prop=plot_tick_font,
        )
        for sp in ["top", "right"]:
            ax.spines[sp].set_visible(False)
        for sp in ["bottom", "left"]:
            ax.spines[sp].set_color(LIGHT_CHART_SPINE)
    plt.tight_layout(rect=EDITORIAL_CHART_CONTENT_RECT)
    plt.savefig(output_path, facecolor=LIGHT_CHART_FIG_BG)
    plt.close()
    return output_path


def generate_bars_chart(cdata, output_path="chart_bars.png"):
    plot_tick_font = FontProperties(size=14, weight="bold")
    # 13×7.5 與 editorial 圖同尺寸、同 bottom 22% 保留區：舊版 8.4×5.0
    # 把最底列標籤（ZEC）與 x 軸數字推到底部 20% 字幕／頭像區，被貓頭像蓋到
    # 只剩「Z」、x 軸數字被字幕蓋住（run 49131675876）。
    fig, ax = plt.subplots(figsize=(13, 7.5), dpi=220)
    fig.patch.set_facecolor(LIGHT_CHART_FIG_BG)
    ax.set_facecolor(LIGHT_CHART_AXES_BG)
    names = list(cdata.keys())
    pcts = [cdata[n][1] for n in names]
    bars = ax.barh(
        names[::-1], pcts[::-1],
        color=[LIGHT_CHART_BAR_UP if p >= 0 else LIGHT_CHART_BAR_DOWN for p in pcts][::-1],
        height=0.55,
    )
    for bar, pct in zip(bars, pcts[::-1]):
        ax.annotate(
            f"{pct:+.2f}%",
            xy=(bar.get_width(), bar.get_y() + bar.get_height() / 2),
            xytext=(6 if pct >= 0 else -6, 0),
            textcoords="offset points",
            ha="left" if pct >= 0 else "right",
            va="center",
            color=LIGHT_CHART_INK,
            fontsize=14,
            fontweight="bold",
            # 白底 pill：數值標註貼近列標籤時也不會糊成「AD1.64%」
            #（run 49131675876）；xlim 下方另留 35% 邊距，標註不出軸。
            bbox=dict(LIGHT_CHART_LABEL_BBOX),
        )
    spread = max(max(pcts) - min(pcts), 1)
    ax.set_xlim(min(0, min(pcts)) - spread * 0.35, max(0, max(pcts)) + spread * 0.35)
    ax.axvline(0, color=LIGHT_CHART_MUTED, linewidth=1.5)
    ax.set_title(
        "24H Price Change (%)", color=LIGHT_CHART_INK, fontsize=18,
        fontweight="bold",
    )
    ax.tick_params(colors=LIGHT_CHART_INK, labelsize=14)
    for tick_label in ax.get_xticklabels() + ax.get_yticklabels():
        tick_label.set_fontproperties(plot_tick_font)
    ax.grid(axis="x", color=LIGHT_CHART_GRID, linewidth=0.6)
    for sp in ["top", "right"]:
        ax.spines[sp].set_visible(False)
    for sp in ["bottom", "left"]:
        ax.spines[sp].set_color(LIGHT_CHART_SPINE)
    plt.tight_layout(rect=EDITORIAL_CHART_CONTENT_RECT)
    plt.savefig(output_path, facecolor=LIGHT_CHART_FIG_BG)
    plt.close()
    return output_path


def generate_editorial_chart(chart_spec, slide, mdata, output_path, *, variant=0):
    """Render an editorial chart only from existing, verified market time-series.

    variant: 相鄰投影片不得用同一張圖（Daily 第六輪，項目 2）。同一 dataset
    連放兩張時，呼叫端以 variant=1／2 重繪：折線↔面積互換、長條按數值重排、
    variant=2 再把時間窗減半——數據不變，只換呈現，圖片必然不同。
    """
    import math

    spec = chart_spec if isinstance(chart_spec, dict) else {}
    dataset = str(spec.get("dataset") or "").strip().lower()
    chart_type = str(spec.get("chart_type") or "line").strip().lower()
    if dataset not in {
        "btc_price", "eth_price", "btc_rsi", "major_coin_24h", "btc_eth_relative",
        "stablecoin_mcap", "btc_spot_volume", "onchain_transfer_volume", "onchain_transactions",
    }:
        raise ValueError(f"Unsupported editorial chart dataset: {dataset}")
    if chart_type not in {"line", "bar", "area"}:
        raise ValueError(f"Unsupported editorial chart type: {chart_type}")
    histories = (mdata or {}).get("daily_histories") or {}
    cdata = (mdata or {}).get("cdata") or {}
    series = []
    if dataset in {"btc_price", "eth_price"}:
        coin = "BTC" if dataset == "btc_price" else "ETH"
        rows = (histories.get(coin) or [])[-120:]
        if len(rows) < 8:
            return None
        series = [(coin, [row["date"] for row in rows], [float(row["close"]) for row in rows])]
        period_label = f"最近 {len(rows)} 筆日線"
        y_label = "USD"
        chart_type = "line" if chart_type == "bar" else chart_type
    elif dataset == "btc_rsi":
        rows = (histories.get("BTC") or [])[-180:]
        rsi = ((mdata or {}).get("btc_metrics") or {}).get("rsi_series") or []
        aligned = [(row, float(value)) for row, value in zip(rows, rsi[-len(rows):]) if value is not None]
        if len(aligned) < 8:
            return None
        series = [("BTC RSI", [row["date"] for row, _ in aligned], [value for _, value in aligned])]
        period_label = f"最近 {len(aligned)} 筆 RSI 日線"
        y_label = "RSI"
        chart_type = "line" if chart_type == "bar" else chart_type
    elif dataset == "major_coin_24h":
        rows = [
            (name, float(values[1])) for name, values in cdata.items()
            if isinstance(values, (tuple, list)) and len(values) > 1
            and isinstance(values[1], (int, float)) and math.isfinite(float(values[1]))
        ]
        if len(rows) < 2:
            return None
        period_label = "24H 漲跌幅"
        y_label = "%"
        chart_type = "bar"
    elif dataset == "stablecoin_mcap":
        history = ((mdata or {}).get("stablecoin_changes") or {}).get("history") or []
        if len(history) < 8:
            return None
        series = [("穩定幣總市值", [row["date"] for row in history], [float(row["total_usd"]) for row in history])]
        period_label, y_label = f"最近 {len(history)} 個資料日", "USD"
        chart_type = "line" if chart_type == "bar" else chart_type
    elif dataset == "btc_spot_volume":
        metrics = (mdata or {}).get("okx_spot_volume_metrics") or {}
        history = metrics.get("daily_history") or []
        if len(history) < 8:
            return None
        series = [("BTC 現貨成交額", [row["date"] for row in history], [float(row["quote_volume"]) for row in history])]
        period_label, y_label = f"最近 {len(history)} 個資料日", "USDT"
        chart_type = "line" if chart_type == "bar" else chart_type
    elif dataset in {"onchain_transfer_volume", "onchain_transactions"}:
        metrics = (mdata or {}).get("onchain_activity_metrics") or {}
        metric_key = "estimated_transfer_volume" if dataset == "onchain_transfer_volume" else "transaction_count"
        metric = metrics.get(metric_key) or {}
        history = metric.get("history") or []
        if len(history) < 8:
            return None
        series = [(
            metric.get("label") or ("估算鏈上交易量" if dataset == "onchain_transfer_volume" else "鏈上交易筆數"),
            [row["date"] for row in history], [float(row["value"]) for row in history],
        )]
        period_label = f"最近 {len(history)} 個資料日"
        y_label = "USD" if dataset == "onchain_transfer_volume" else "筆數"
        chart_type = "line" if chart_type == "bar" else chart_type
    else:
        btc = {str(row["date"]): float(row["close"]) for row in (histories.get("BTC") or [])[-120:]}
        eth = {str(row["date"]): float(row["close"]) for row in (histories.get("ETH") or [])[-120:]}
        common = sorted(set(btc) & set(eth))
        if len(common) < 8:
            return None
        first_btc, first_eth = btc[common[0]], eth[common[0]]
        if first_btc <= 0 or first_eth <= 0:
            return None
        series = [
            ("BTC 指數", common, [btc[key] / first_btc * 100 for key in common]),
            ("ETH 指數", common, [eth[key] / first_eth * 100 for key in common]),
        ]
        period_label = f"最近 {len(common)} 個共同交易日"
        y_label = "指數化價格（起點 = 100）"
        chart_type = "line" if chart_type == "bar" else chart_type

    # 相鄰重複圖表的變體（variant）：數據不變，只換呈現，圖片必然不同。
    try:
        variant = int(variant or 0)
    except (TypeError, ValueError):
        variant = 0
    if variant:
        if dataset == "major_coin_24h":
            rows = sorted(rows, key=lambda row: row[1], reverse=(variant == 1))
        else:
            if chart_type == "line":
                chart_type = "area"
            elif chart_type == "area":
                chart_type = "line"
            if variant >= 2 and series:
                series = [
                    (label, x_values[len(x_values) // 2:], y_values[len(y_values) // 2:])
                    for label, x_values, y_values in series
                ]
                period_label = f"最近 {len(series[0][1])} 筆"

    font = get_chart_font()
    fig, axis = plt.subplots(figsize=(13, 7.5), dpi=220)
    fig.patch.set_facecolor(LIGHT_CHART_FIG_BG)
    axis.set_facecolor(LIGHT_CHART_AXES_BG)
    if dataset == "major_coin_24h":
        labels, values = [row[0] for row in rows], [row[1] for row in rows]
        colors = [LIGHT_CHART_BAR_UP if value >= 0 else LIGHT_CHART_BAR_DOWN for value in values]
        bars = axis.barh(labels[::-1], values[::-1], color=colors[::-1], height=0.58)
        for bar, value in zip(bars, values[::-1]):
            axis.annotate(
                f"{value:+.2f}%", (bar.get_width(), bar.get_y() + bar.get_height() / 2),
                xytext=(6 if value >= 0 else -6, 0), textcoords="offset points",
                ha="left" if value >= 0 else "right", va="center",
                color=LIGHT_CHART_INK, fontsize=EDITORIAL_CHART_VALUE_FONT_SIZE, fontproperties=font,
                # 白底 pill＋xlim 留邊：數值標註不再疊上列標籤
                #（run 49131675876：ADA 列被蓋成「AD1.64%」）。
                bbox=dict(LIGHT_CHART_LABEL_BBOX),
            )
        # 標註要留在軸內：兩側各留 35% 跨度，負值小長條的標註也不會伸出軸外、
        # 蓋住左側列標籤。
        value_spread = max(max(values) - min(values), 1)
        axis.set_xlim(min(0, min(values)) - value_spread * 0.35,
                      max(0, max(values)) + value_spread * 0.35)
        axis.axvline(0, color=LIGHT_CHART_MUTED, linewidth=1)
        axis.set_xlabel("% / 24H", color=LIGHT_CHART_MUTED, fontproperties=font)
    else:
        from datetime import datetime as _datetime
        for label, x_values, y_values in series:
            plotted_x = [
                _datetime.fromisoformat(value.replace("Z", "+00:00"))
                if isinstance(value, str) else value
                for value in x_values
            ]
            trend_color = (
                LIGHT_CHART_DOWN
                if dataset in {"btc_price", "eth_price"} and len(y_values) > 1 and float(y_values[-1]) < float(y_values[0])
                else LIGHT_CHART_UP if dataset in {"btc_price", "eth_price", "btc_spot_volume"}
                else None
            )
            if chart_type == "area":
                axis.fill_between(plotted_x, y_values, alpha=0.12, color=trend_color)
            axis.plot(plotted_x, y_values, linewidth=3.6, label=label, color=trend_color)
            if dataset in {"btc_price", "eth_price"} and len(y_values) > 1 and float(y_values[-1]) < float(y_values[0]):
                axis.fill_between(plotted_x, y_values, min(y_values), color=LIGHT_CHART_DOWN, alpha=0.08)
            axis.scatter([plotted_x[-1]], [y_values[-1]], s=72, color=trend_color or LIGHT_CHART_GOLD,
                         edgecolors=LIGHT_CHART_INK, linewidths=0.8, zorder=6)
        legend_font = font.copy()
        legend_font.set_size(EDITORIAL_CHART_TICK_FONT_SIZE)
        axis.legend(facecolor=LIGHT_CHART_AXES_BG, edgecolor=LIGHT_CHART_GRID, labelcolor=LIGHT_CHART_INK, prop=legend_font)
        axis.set_ylabel(y_label, color=LIGHT_CHART_MUTED, fontproperties=font)
    title = str(spec.get("title") or (slide or {}).get("title") or "市場數據統計")
    axis.set_title(title, color=LIGHT_CHART_INK, fontsize=EDITORIAL_CHART_TITLE_FONT_SIZE, fontweight="bold", fontproperties=font, pad=18)
    # Date axes are density-aware: never render every daily date label on a 16:9 slide.
    if dataset in {"btc_price", "eth_price", "btc_rsi", "stablecoin_mcap", "btc_spot_volume", "onchain_transfer_volume", "onchain_transactions", "btc_eth_relative"}:
        axis.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=4, maxticks=6))
        axis.xaxis.set_major_formatter(mdates.DateFormatter("%m/%d"))
        axis.tick_params(axis="x", labelrotation=0, pad=7)
    # Give viewers an immediate anchor: latest value, and the strongest recent volume day.
    if dataset in {"btc_price", "eth_price", "btc_rsi", "stablecoin_mcap", "btc_spot_volume", "onchain_transfer_volume", "onchain_transactions"} and series:
        _label, _x_values, _y_values = series[0]
        if _y_values:
            _latest = float(_y_values[-1])
            _latest_x = plotted_x[-1]
            _latest_text = (
                f"{_latest:,.1f}" if dataset == "btc_rsi"
                else f"{_latest:,.0f}" if dataset == "onchain_transactions"
                else presentation.format_usd(_latest)
            )
            # 同一幀兩種價格（run 49131675876）：圖內最後一點是日線收盤價，
            # 不是即時現價，見 _latest_value_label。
            _latest_label = _latest_value_label(dataset, _latest_text, _latest_x)
            axis.annotate(
                _latest_label, xy=(_latest_x, _latest),
                xytext=(-8, 14), textcoords="offset points", ha="right",
                color=LIGHT_CHART_INK, fontsize=EDITORIAL_CHART_VALUE_FONT_SIZE,
                fontproperties=font, fontweight="bold",
                bbox={"boxstyle": "round,pad=0.35", "fc": "#FFFFFF", "ec": LIGHT_CHART_GOLD, "alpha": 0.95},
            )
        if dataset == "btc_spot_volume" and len(_y_values) >= 5:
            _peak_index = max(range(len(_y_values)), key=lambda index: float(_y_values[index]))
            _peak_value = float(_y_values[_peak_index])
            axis.scatter([_x_values[_peak_index]], [_peak_value], s=90, color=LIGHT_CHART_GOLD, edgecolors=LIGHT_CHART_INK, zorder=7)
            axis.annotate(
                f"成交額峰值 {presentation.format_usd(_peak_value)}",
                xy=(plotted_x[_peak_index], _peak_value), xytext=(8, 18),
                textcoords="offset points", color=LIGHT_CHART_GOLD,
                fontsize=EDITORIAL_CHART_VALUE_FONT_SIZE, fontproperties=font,
                fontweight="bold",
            )
    axis.tick_params(colors=LIGHT_CHART_MUTED, labelsize=EDITORIAL_CHART_TICK_FONT_SIZE)
    axis.grid(color=LIGHT_CHART_GRID, linewidth=0.65, alpha=0.85)
    tick_font = font.copy()
    tick_font.set_size(EDITORIAL_CHART_TICK_FONT_SIZE)
    for label in axis.get_xticklabels() + axis.get_yticklabels():
        label.set_fontproperties(tick_font)
    for spine in axis.spines.values():
        spine.set_color(LIGHT_CHART_SPINE)
    # Keep all chart labels and axes above the subtitle/host safe zone.
    # Data provenance and period remain in the production audit, not as tiny
    # footer text burned into the bottom of the video frame.
    fig.tight_layout(rect=EDITORIAL_CHART_CONTENT_RECT)
    fig.savefig(output_path, facecolor=LIGHT_CHART_FIG_BG)
    plt.close(fig)
    return output_path


def generate_editorial_chart_deduped(chart_spec, slide, mdata, output_path, *, prev_sha256=None):
    """Generate one editorial chart, re-rendering with a variant when the result
    would be byte-identical to the previous slide's chart.

    相鄰投影片不得用同一張圖（Daily 第六輪，項目 2）：同一 dataset 的
    chart_spec 在相鄰兩頁會算出位元組相同的 PNG（run 49131675876：RSI 圖
    連放 44.8s、穩定幣圖連放 34.2s）。偵測到就以 variant=1／2 重繪
    （折線↔面積／長條重排／時間窗減半），數據不變、圖片必然不同。
    回傳 (chart_path 或 None, sha256 或 None)。
    """
    chart_path = None
    chart_sha256 = None
    for variant in (0, 1, 2):
        candidate = generate_editorial_chart(
            chart_spec, slide, mdata, output_path, variant=variant,
        )
        if not candidate:
            break
        with open(candidate, "rb") as chart_file:
            candidate_sha256 = hashlib.sha256(chart_file.read()).hexdigest()
        chart_path, chart_sha256 = candidate, candidate_sha256
        # 沒有上一張圖、或與上一張不同，就採用；相同才試下一個 variant。
        if prev_sha256 is None or candidate_sha256 != prev_sha256:
            break
        print(
            "與上一頁同一張圖（variant={}），改用下一個 variant 重繪：{} / {}".format(
                variant, chart_spec.get("dataset"), chart_spec.get("chart_type")
            )
        )
    return chart_path, chart_sha256


def _tutorial_canvas(title, footnote):
    font = get_chart_font()
    fig, axis = plt.subplots(figsize=(13, 7.5), dpi=300)
    fig.patch.set_facecolor("#0B0F19")
    axis.set_facecolor("#101827")
    axis.set_title(title, color="#F8FAFC", fontsize=20, fontweight="bold", fontproperties=font, pad=16)
    fig.text(0.02, 0.02, footnote, color="#94A3B8", fontsize=11, fontproperties=font)
    return fig, axis, font


def _save_tutorial(fig, output_path):
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(output_path, facecolor="#0B0F19", dpi=300)
    plt.close(fig)
    return output_path


def generate_tutorial_chart(lesson, output_path="tutorial_chart.png"):
    """教學示意圖。價格帶是課綱區間，不是即時持倉普查。"""
    chart_type = lesson.get("chart_type") or "concept_bars"
    if chart_type == "urpd_bands":
        fig, axis, font = _tutorial_canvas(
            "鏈上籌碼成本分布結構示意",
            "結構示意，不是即時 URPD 普查。低於 $1 的量級沿用公開研究常引用的約 170 萬顆說法。",
        )
        labels = [
            f"遠古沉睡\n成本低於 {presentation.format_usd(1)}",
            f"早期持有\n{presentation.format_usd(100)} 到 {presentation.format_usd(10000)}",
            f"現代換手\n{presentation.format_usd(30000)} 到 {presentation.format_usd(90000)}+",
        ]
        weights = [2, 5, 8]
        colors = ["#64748B", "#38BDF8", "#F59E0B"]
        bars = axis.barh(labels, weights, color=colors, height=0.62)
        axis.set_xlabel("分布密度示意（非即時顆數）", color="#CBD5E1", fontproperties=font)
        for bar, note in zip(bars, ["約 170 萬顆量級（示意）", "多輪換手前的舊成本帶", "活躍流通盤成本墊高區"]):
            axis.text(
                bar.get_width() + 0.15, bar.get_y() + bar.get_height() / 2,
                note, va="center", color="#F8FAFC", fontsize=12, fontproperties=font,
            )
        axis.set_xlim(0, 12)
    elif chart_type == "mvrv_zones":
        fig, axis, font = _tutorial_canvas(
            "MVRV 估值溫度帶示意",
            "區間定義沿用節目規則。沒有接入當日即時 MVRV 時，不畫今日位置。",
        )
        labels = ["低於 1 底部區", "1 到 2.4 健康區", "2.4 到 3.5 過熱區", "高於 3.5 泡沫區"]
        axis.barh(labels, [1, 2.4, 3.5, 4.2], color=["#34D399", "#38BDF8", "#F59E0B", "#F87171"])
        axis.set_xlabel("MVRV 區間上緣示意", color="#CBD5E1", fontproperties=font)
    elif chart_type == "dca_vs_lump":
        fig, axis, font = _tutorial_canvas(
            "定期定額與單筆追高的教學模擬",
            "指數從 100 起算的教材曲線，不是任何人的真實成交，也不是收益保證。",
        )
        months = list(range(1, 13))
        lump = [100, 130, 90, 150, 110, 80, 70, 120, 160, 140, 100, 180]
        dca = [100, 104, 101, 108, 106, 103, 102, 109, 114, 116, 113, 121]
        axis.plot(months, lump, color="#F87171", linewidth=2.4, marker="o", label="單筆追高模擬")
        axis.plot(months, dca, color="#F59E0B", linewidth=2.4, marker="o", label="定期定額模擬")
        axis.legend(facecolor="#1e293b", edgecolor="none", labelcolor="white", prop=font)
        axis.set_ylabel("教材指數", color="#CBD5E1", fontproperties=font)
    elif chart_type == "security_checklist":
        fig, axis, font = _tutorial_canvas(
            "私鑰與防詐必做項目",
            "這張圖是行動清單，不是風險評分，也不代表做完就不會虧損。",
        )
        labels = ["離線備份助記詞", "先看清授權對象", "拒絕代操與保證獲利"]
        axis.barh(labels, [1, 1, 1], color="#F59E0B")
        axis.set_xlabel("必做（示意）", color="#CBD5E1", fontproperties=font)
    else:
        fig, axis, font = _tutorial_canvas(
            str(lesson.get("title", "教學概念對照"))[:28],
            "概念對照示意，不是即時報價，也不是投資評級。",
        )
        concepts = list(lesson.get("core_concepts") or ["原理", "歷史", "行動"])[:4]
        axis.barh(concepts[::-1], list(range(1, len(concepts) + 1)), color="#38BDF8")
        axis.set_xlabel("教學推進順序（示意）", color="#CBD5E1", fontproperties=font)
    for tick in axis.get_xticklabels() + axis.get_yticklabels():
        tick.set_fontproperties(font)
        tick.set_color("#E2E8F0")
    axis.tick_params(colors="#CBD5E1")
    axis.grid(axis="x", color="#263244", linewidth=0.6)
    for spine in ("top", "right"):
        axis.spines[spine].set_visible(False)
    for spine in ("bottom", "left"):
        axis.spines[spine].set_color("#334155")
    return _save_tutorial(fig, output_path)
