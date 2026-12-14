"""Daily 第六輪視覺修復（項目 1 亮度＋項目 2 動態基本盤）回歸測試。

- 亮度：圖表改淺底後，實測 PNG 平均亮度必須 ≥180（舊深色模板約 21–32；
  成片目標 ≥40，以真實渲染幀驗收——見 scripts/r6 探針，非本檔估算）。
- 動態：相鄰投影片不得用同一張圖——同一 chart_spec 連放兩頁時，
  generate_editorial_chart_deduped 必須以 variant 重繪出不同圖片。
- 附帶：長條圖數值標註不再疊上列標籤；圖內最新價標明「收盤」＋日期，
  不再與疊層「現價」混淆成同一幀兩種價格。
All chart fixtures use explicit source datasets; no network or upload.
"""
import hashlib
import os
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

from matplotlib.font_manager import FontProperties

from chart_maker import (
    _latest_value_label,
    generate_bars_chart,
    generate_dual_chart,
    generate_editorial_chart,
    generate_technical_charts,
)
from PIL import Image


def _fixture_mdata():
    dates = [f"2026-11-{day:02d}" for day in range(1, 16)] + \
            [f"2026-12-{day:02d}" for day in range(1, 14)]
    closes = [92000 - index * 1600 for index in range(len(dates))]
    closes[-1] = 47796
    rsi = [55 - index * 1.6 for index in range(len(dates))]
    rsi[-1] = 11.35
    return {
        "daily_histories": {
            "BTC": [{"date": date, "close": close} for date, close in zip(dates, closes)],
            "ETH": [{"date": date, "close": 3200 - index * 40} for index, date in enumerate(dates)],
        },
        "btc_metrics": {"rsi_series": rsi},
        "cdata": {
            "BTC": (47758, -0.76),
            "ETH": (1580, 1.64),
            "SOL": (95.0, 2.10),
            "XRP": (1.90, -1.20),
            "ADA": (0.42, 1.64),
            "ZEC": (320.0, -3.20),
        },
        "stablecoin_changes": {"history": [
            {"date": date, "total_usd": 250_000_000_000 + index * 1_000_000_000}
            for index, date in enumerate(dates)
        ]},
    }


def _mean_luma(path):
    image = Image.open(path).convert("RGB").resize((160, 90))
    pixels = list(image.getdata())
    return sum(0.2126 * r + 0.7152 * g + 0.0722 * b for r, g, b in pixels) / len(pixels)


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        digest.update(handle.read())
    return digest.hexdigest()


class Round6VisualChartTests(unittest.TestCase):
    def test_editorial_charts_are_light_not_dark(self):
        """淺底圖表：平均亮度 ≥180（舊深底約 21–32），圖面四角皆為淺色。"""
        cases = [
            ({"dataset": "btc_price", "chart_type": "line", "title": "BTC 價格走勢"},
             {"title": "BTC 價格走勢"}),
            ({"dataset": "btc_rsi", "chart_type": "line", "title": "BTC 14 日 RSI"},
             {"title": "BTC 14 日 RSI"}),
            ({"dataset": "major_coin_24h", "chart_type": "bar", "title": "六大主流幣 24H 漲跌幅"},
             {"title": "六大主流幣 24H 漲跌幅"}),
            ({"dataset": "stablecoin_mcap", "chart_type": "line", "title": "穩定幣總市值走勢"},
             {"title": "穩定幣總市值走勢"}),
        ]
        with tempfile.TemporaryDirectory() as directory:
            for index, (spec, slide) in enumerate(cases):
                with self.subTest(dataset=spec["dataset"]):
                    output = os.path.join(directory, f"chart_{index}.png")
                    with patch("chart_maker.get_chart_font", return_value=FontProperties()):
                        result = generate_editorial_chart(spec, slide, _fixture_mdata(), output)
                    self.assertEqual(result, output)
                    self.assertGreaterEqual(_mean_luma(output), 180)
                    corners = Image.open(output).convert("RGB").resize((160, 90))
                    for point in ((0, 0), (159, 0), (0, 89), (159, 89)):
                        pixel = corners.getpixel(point)
                        self.assertGreater(
                            0.2126 * pixel[0] + 0.7152 * pixel[1] + 0.0722 * pixel[2],
                            180, f"corner {point} still dark: {pixel}")

    def test_technical_charts_are_light(self):
        """技術圖（價格結構＋RSI）同樣改淺底。"""
        mdata = _fixture_mdata()
        history = mdata["daily_histories"]["BTC"]
        metrics = {
            "rsi_series": mdata["btc_metrics"]["rsi_series"],
            "resistance": 60000,
            "support": 40000,
            "spot_price": 47758,
            "days_since_high": 12,
            "current_drawdown_pct": 27.20,
            "maximum_drawdown_pct": 30.10,
        }
        with patch("chart_maker.get_chart_font", return_value=FontProperties()):
            paths, chart_dir = generate_technical_charts(history, metrics, [])
        try:
            for name, path in paths.items():
                with self.subTest(chart=name):
                    self.assertTrue(os.path.isfile(path))
                    self.assertGreaterEqual(_mean_luma(path), 180)
        finally:
            chart_dir.cleanup()

    def test_legacy_bars_and_dual_charts_are_light_and_reserve_footer(self):
        """舊版長條／雙線圖同樣淺底，且改用 13×7.5＋bottom 22% 保留區，
        最底列標籤與 x 軸數字不再落入底部 20% 字幕／頭像區。"""
        mdata = _fixture_mdata()
        with tempfile.TemporaryDirectory() as directory:
            bars = os.path.join(directory, "bars.png")
            with patch("chart_maker.get_chart_font", return_value=FontProperties()):
                generate_bars_chart(mdata["cdata"], bars)
            self.assertGreaterEqual(_mean_luma(bars), 180)
            bottom = Image.open(bars).convert("RGB").resize((160, 90)).crop((0, 72, 160, 90))
            pixels = list(bottom.getdata())
            self.assertGreater(
                sum(0.2126 * r + 0.7152 * g + 0.0722 * b for r, g, b in pixels) / len(pixels),
                200, "bottom 20% must stay blank light background, not chart content")
            dual_cdata = {
                "BTC": ([90000 - index * 1600 for index in range(100)], -0.76),
                "ETH": ([3200 - index * 40 for index in range(100)], 1.64),
            }
            dual = os.path.join(directory, "dual.png")
            with patch("chart_maker.get_chart_font", return_value=FontProperties()):
                generate_dual_chart(dual_cdata, dual)
            self.assertGreaterEqual(_mean_luma(dual), 180)

    def test_bar_value_annotations_keep_clearance_from_row_labels(self):
        """ADA 列教訓：數值標註必須有白底 pill 且 xlim 兩側留 35% 邊距，
        小長條的標註不再伸出軸外疊上列標籤（「AD1.64%」）。"""
        mdata = _fixture_mdata()
        with tempfile.TemporaryDirectory() as directory:
            output = os.path.join(directory, "bars.png")
            with patch("chart_maker.get_chart_font", return_value=FontProperties()):
                generate_bars_chart(mdata["cdata"], output)
            self.assertTrue(os.path.isfile(output))
        # 直接量測 PNG 文字位置需 OCR；改為驗證產生程式的幾何不變量。
        import chart_maker
        source = __import__("inspect").getsource(chart_maker.generate_bars_chart)
        self.assertIn("bbox=dict(LIGHT_CHART_LABEL_BBOX)", source)
        self.assertIn("spread * 0.35", source)
        self.assertIn("EDITORIAL_CHART_CONTENT_RECT", source)
        source = __import__("inspect").getsource(chart_maker.generate_editorial_chart)
        self.assertIn("bbox=dict(LIGHT_CHART_LABEL_BBOX)", source)
        self.assertIn("value_spread * 0.35", source)

    def test_latest_value_label_marks_close_price_with_date(self):
        """圖內最新價必須寫明「收盤」＋日期，不再與疊層「現價」混淆。"""
        label = _latest_value_label("btc_price", "$47,796", datetime(2026, 12, 13))
        self.assertEqual(label, "最新收盤 $47,796（12/13）")
        self.assertEqual(
            _latest_value_label("eth_price", "$1,580", datetime(2026, 12, 13)),
            "最新收盤 $1,580（12/13）")
        self.assertEqual(
            _latest_value_label("btc_rsi", "11.4", datetime(2026, 12, 13)),
            "最新 11.4")
        self.assertEqual(
            _latest_value_label("stablecoin_mcap", "$250,000,000,000", datetime(2026, 12, 13)),
            "最新 $250,000,000,000")

    def test_editorial_chart_variants_differ_and_are_deterministic(self):
        """variant=1／2 必須產出與 variant=0 不同的圖片，且同一 variant
        可重現（雜湊去重才有意義）。"""
        mdata = _fixture_mdata()
        cases = [
            ({"dataset": "btc_rsi", "chart_type": "line", "title": "BTC 14 日 RSI"},
             {"title": "BTC 14 日 RSI"}),
            ({"dataset": "major_coin_24h", "chart_type": "bar", "title": "六大主流幣 24H 漲跌幅"},
             {"title": "六大主流幣 24H 漲跌幅"}),
            ({"dataset": "stablecoin_mcap", "chart_type": "line", "title": "穩定幣總市值走勢"},
             {"title": "穩定幣總市值走勢"}),
        ]
        with tempfile.TemporaryDirectory() as directory:
            for index, (spec, slide) in enumerate(cases):
                with self.subTest(dataset=spec["dataset"]):
                    hashes = {}
                    for variant in (0, 1, 2):
                        output = os.path.join(directory, f"{index}_v{variant}.png")
                        with patch("chart_maker.get_chart_font", return_value=FontProperties()):
                            generate_editorial_chart(spec, slide, mdata, output, variant=variant)
                        hashes[variant] = _sha256(output)
                    self.assertNotEqual(hashes[0], hashes[1])
                    self.assertNotEqual(hashes[0], hashes[2])
                    self.assertNotEqual(hashes[1], hashes[2])
                    repeat = os.path.join(directory, f"{index}_v1_repeat.png")
                    with patch("chart_maker.get_chart_font", return_value=FontProperties()):
                        generate_editorial_chart(spec, slide, mdata, repeat, variant=1)
                    self.assertEqual(hashes[1], _sha256(repeat))

    def test_deduped_chart_regenerates_on_adjacent_duplicate(self):
        """同一 chart_spec 連放兩頁：第二頁必須以 variant 重繪出不同圖片；
        不同 spec 則不重繪。"""
        from chart_maker import generate_editorial_chart_deduped

        mdata = _fixture_mdata()
        spec = {"dataset": "btc_rsi", "chart_type": "line", "title": "BTC 14 日 RSI"}
        slide = {"title": "BTC 14 日 RSI"}
        with tempfile.TemporaryDirectory() as directory:
            first_path = os.path.join(directory, "s1.png")
            with patch("chart_maker.get_chart_font", return_value=FontProperties()):
                first, first_sha = generate_editorial_chart_deduped(
                    spec, slide, mdata, first_path, prev_sha256=None)
            self.assertTrue(os.path.isfile(first))
            self.assertIsNotNone(first_sha)
            second_path = os.path.join(directory, "s2.png")
            with patch("chart_maker.get_chart_font", return_value=FontProperties()):
                second, second_sha = generate_editorial_chart_deduped(
                    spec, slide, mdata, second_path, prev_sha256=first_sha)
            self.assertTrue(os.path.isfile(second))
            self.assertNotEqual(first_sha, second_sha)
            self.assertNotEqual(_sha256(first), _sha256(second))
            # 不同 dataset 不觸發重繪：variant=0 的原圖即被採用。
            other_spec = {"dataset": "stablecoin_mcap", "chart_type": "line",
                          "title": "穩定幣總市值走勢"}
            other_path = os.path.join(directory, "s3.png")
            with patch("chart_maker.get_chart_font", return_value=FontProperties()):
                third, third_sha = generate_editorial_chart_deduped(
                    other_spec, {"title": "穩定幣總市值走勢"}, mdata, other_path,
                    prev_sha256=second_sha)
            self.assertNotEqual(second_sha, third_sha)
            with patch("chart_maker.get_chart_font", return_value=FontProperties()):
                plain = os.path.join(directory, "s3_plain.png")
                generate_editorial_chart(other_spec, {"title": "穩定幣總市值走勢"},
                                         mdata, plain, variant=0)
            self.assertEqual(third_sha, _sha256(plain))

    def test_chart_scene_has_camera_motion_and_flash_pulse(self):
        """圖表場景必須有鏡頭運動與強調脈衝（episode.tsx）：chart／notebooklm
        不再是 static，且 pulse job 接進最終 all()。"""
        from pathlib import Path

        source = Path("revideo_engine/src/scenes/episode.tsx").read_text(encoding="utf-8")
        self.assertIn(
            "(scene.mediaRole === 'chart' || scene.mediaRole === 'notebooklm') ? chartMotion",
            source)
        self.assertIn("(scene.mediaRole === 'broll' || isChartMedia)", source)
        self.assertIn("chartPulseJob", source)
        # 淺底圖表白閃看不見，強調閃光改深青色 0.16。
        self.assertIn("chartFlashRef().opacity(0.16", source)
        self.assertIn("fill={'#0E7490'}", source)
        self.assertIn("chartPulseJob,\n    waitFor(duration + 0.05),", source)
        # 恆速來回漂移：純推鏡實測像素差 1.62 不過近靜止門檻 2.0，
        # 圖表場景必須有恆速 ping-pong 漂移（長場景也不減速）。
        self.assertIn("const chartDriftAmp = 18;", source)
        self.assertIn("const chartDriftSpeed = 3.5;", source)
        self.assertIn("if (cameraTarget && isChartMedia)", source)
        self.assertIn("x={mediaInitialX}", source)
        # 圖表場景不再加暗化層（淺底圖表不需要 0.08 暗化吃亮度）。
        self.assertIn("scene.mediaRole === 'chart' ? 0 : 0.18", source)

    def test_visual_qa_thresholds_unchanged(self):
        """本輪不動驗收門檻：亮度下限仍是 40、近靜止定義不變。"""
        from scripts.production_rules import visual_qa_rules

        rules = visual_qa_rules()
        self.assertEqual(rules["luma_average_floor"], 40)
        self.assertEqual(rules["near_static_difference_threshold"], 2.0)
        self.assertEqual(rules["near_static_min_seconds"], 9.0)


if __name__ == "__main__":
    unittest.main()
