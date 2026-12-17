"""老莫下一版優化回歸測試（Mo 2026-12-17，v4 不改、下一版生效）。

四項：1) 動作流暢（交叉淡化＋相位連續）2) 手圖層最高
3) 電視字放大（字級下限＋量測不溢出）4) 圖卡多樣化
（25 種技巧子集自動選型、同集不重複、資料不足不硬上、範圍條）。
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import build_laomo_segment as seg

try:
    import numpy as np
    from PIL import Image, ImageDraw
    HAS_PIL = True
except ImportError:
    HAS_PIL = False


def data_card(title="數據卡", values=(-7.8, 4.66, 4.2)):
    return {"title": title, "kind": "", "highlight": 0,
            "technique": None, "indicator": None,
            "spec": {"series": [
                {"label": f"項目{i}", "value": v, "display": str(v)}
                for i, v in enumerate(values)]},
            "lines": [{"text": "一行字", "color": "white"}]}


class CrossfadeTest(unittest.TestCase):
    def test_alpha_monotonic_endpoints(self):
        alphas = [seg.crossfade_alpha(k, 8) for k in range(8)]
        self.assertEqual(alphas[0], 0.0)
        self.assertEqual(alphas[-1], 1.0)
        self.assertEqual(alphas, sorted(alphas))  # 單調，不跳針

    def test_smoothstep_clamped(self):
        self.assertEqual(seg.smoothstep(-1), 0.0)
        self.assertEqual(seg.smoothstep(2), 1.0)
        self.assertAlmostEqual(seg.smoothstep(0.5), 0.5)


class ClipPhaseTest(unittest.TestCase):
    def _segs(self, gestures, dur=2.0):
        return [(i * dur, (i + 1) * dur, g, {"text": "x", "card": 0})
                for i, g in enumerate(gestures)]

    def test_same_clip_continues_without_jump(self):
        # explain_left -> open_hands 同支 explain-grey：接續播放
        plans = seg.plan_clip_positions(
            self._segs(["explain_left", "open_hands"]), "grey")
        self.assertEqual(plans[0][0], plans[1][0])
        self.assertAlmostEqual(plans[1][1], plans[0][1] + 2.0)

    def test_tap_phone_fixed_window_and_no_continuity_pollution(self):
        plans = seg.plan_clip_positions(
            self._segs(["explain_left", "tap_phone", "open_hands"]),
            "grey")
        self.assertEqual(plans[1][1], seg.GESTURES["tap_phone"][1])
        # 滑手機不更新講述位置：open_hands 接 explain 之後
        self.assertAlmostEqual(plans[2][1], plans[0][1] + 2.0)

    def test_wrap_only_when_window_exhausted(self):
        plans = seg.plan_clip_positions(
            self._segs(["explain_left"] * 3, dur=4.0), "grey")
        cs, ce = seg.GESTURES["explain_left"][1:3]
        for _clip, pos, _speed in plans:
            self.assertGreaterEqual(pos, cs)
            self.assertLess(pos, ce)


@unittest.skipUnless(HAS_PIL, "需要 PIL/numpy")
class HandLayerTest(unittest.TestCase):
    def test_layer_order_person_above_tv(self):
        self.assertLess(seg.LAYER_ORDER.index("tv_card"),
                        seg.LAYER_ORDER.index("person"))
        self.assertLess(seg.LAYER_ORDER.index("person"),
                        seg.LAYER_ORDER.index("subtitle"))

    def test_shadowed_hand_is_person_tv_is_not(self):
        rgb = np.zeros((10, 10, 3), dtype=np.uint8)
        rgb[:] = (8, 18, 70)          # 電視深藍
        rgb[2:5, 2:5] = (38, 28, 18)  # 陰影中的手（舊版被當電視吃掉）
        rgb[7, 7] = (5, 5, 5)         # 電視框近黑
        rgb[7, 2] = (210, 160, 130)   # 明亮皮膚
        quad = np.full((10, 10), 255, dtype=np.uint8)
        mask = seg.person_mask_array(rgb, quad)
        self.assertTrue(mask[3, 3])    # 陰影手是人物
        self.assertTrue(mask[7, 2])    # 皮膚是人物
        self.assertFalse(mask[7, 7])   # 電視框不是人物（卡可蓋框）
        self.assertFalse(mask[0, 9])   # 電視螢幕不是人物

    def test_hand_pixels_not_covered_by_card(self):
        # 合成：電視卡已貼滿螢幕區，手伸進螢幕區 -> 手像素原樣保留
        frame = Image.new("RGB", (seg.W, seg.H), (22, 42, 82))
        original = Image.new("RGB", (seg.W, seg.H), (8, 18, 70))
        d = ImageDraw.Draw(original)
        hand = (205, 155, 125)
        d.rectangle([1150, 400, 1330, 560], fill=hand)  # 手壓在電視上
        d.rectangle([1200, 600, 1280, 660], fill=(38, 28, 18))  # 陰影手
        mask = Image.new("L", (seg.W, seg.H), 0)
        ImageDraw.Draw(mask).polygon(seg.SCREEN_QUAD, fill=255)
        out = seg._person_over_screen(frame, original, mask)
        self.assertEqual(out.getpixel((1240, 480)), hand)
        shadow = out.getpixel((1240, 630))
        self.assertGreater(shadow[0], shadow[2])  # 陰影手未被卡蓋掉
        self.assertEqual(out.getpixel((1700, 300)), (22, 42, 82))


class CardFontTest(unittest.TestCase):
    def test_fit_font_size_floor(self):
        measure = lambda text, size: len(text) * size  # noqa: E731
        self.assertEqual(seg.fit_font_size("短", 500, 60, 48, measure), 60)
        self.assertEqual(
            seg.fit_font_size("很長很長很長很長的標題文字啊啊啊",
                              500, 60, 48, measure), 48)

    @unittest.skipUnless(HAS_PIL, "需要 PIL 字型")
    def test_card_fonts_enlarged_and_fit(self):
        card = {"title": "第一圈｜幣圈自己", "kind": "rings",
                "highlight": 0, "technique": None, "spec": {},
                "indicator": None,
                "lines": [{"text": "交易所一週淨流出46,600顆",
                           "color": "green"},
                          {"text": "穩定幣七天止跌回升", "color": "white"}]}
        sizes = seg.card_font_sizes(card)
        self.assertGreaterEqual(sizes["title"], seg.CARD_TITLE_FONT_MIN)
        self.assertGreaterEqual(sizes["line"], seg.CARD_LINE_FONT_MIN)
        self.assertGreater(sizes["line"], 40)  # 比舊版 40px 大
        for ln in card["lines"]:
            self.assertLessEqual(
                seg._measure(ln["text"], sizes["line"]), seg.SW - 150)
        img = seg.screen_card_image(card)
        self.assertEqual(img.size, (seg.SW, seg.SH))

    def test_too_many_lines_rejected(self):
        spec = {"lines": [{"text": "一", "card": 0},
                          {"text": "下次見", "card": 0}],
                "screen_cards": [{"title": "t",
                                  "lines": [f"行{i}" for i in range(6)]}]}
        with self.assertRaises(ValueError):
            seg.normalize_spec(spec)


class CardDiversityTest(unittest.TestCase):
    def test_data_cards_auto_technique_no_repeat(self):
        from media.presentation_capability import line_techniques
        cards = [data_card("卡一"), data_card("卡二", (1.0, 2.0, 3.0)),
                 data_card("卡三", (5.0, 3.0, 8.0))]
        seg.assign_card_techniques(cards)
        techs = [c["technique"] for c in cards]
        self.assertTrue(all(techs))
        self.assertEqual(len(set(techs)), 3)  # 同集卡型不重複
        for t in techs:
            self.assertIn(t, line_techniques("laomo"))  # 25 種子集內

    def test_insufficient_data_not_forced(self):
        card = data_card(values=(3.0,))  # 只有一個數據點
        seg.assign_card_techniques([card])
        self.assertIsNone(card["technique"])

    def test_explicit_duplicate_reassigned(self):
        a, b = data_card("甲"), data_card("乙", (1.0, 2.0))
        a["technique"] = b["technique"] = "bar_compare"
        seg.assign_card_techniques([a, b])
        self.assertNotEqual(a["technique"], b["technique"])

    def test_indicator_card_kept_and_range_bar_drawn(self):
        spec = {"lines": [{"text": "恐懼指數低檔", "card": 0},
                          {"text": "下次見", "card": 0}],
                "screen_cards": [{
                    "title": "情緒", "indicator":
                    {"key": "fear_greed", "value": 18},
                    "lines": ["恐懼貪婪指數 18"]}]}
        plan = seg.normalize_spec(spec)
        card = plan["screen_cards"][0]
        self.assertEqual(card["indicator"]["key"], "fear_greed")
        if HAS_PIL:
            img = seg.screen_card_image(card)
            # 範圍條帶（底部）有非底色像素：色帶/標記真的畫了
            band = np.asarray(img)[seg.SH - 120:seg.SH - 20, 100:1100]
            self.assertGreater((band.max(2) > 120).sum(), 500)


if __name__ == "__main__":
    unittest.main()
