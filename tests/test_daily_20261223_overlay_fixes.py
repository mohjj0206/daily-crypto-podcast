"""2026-12-23 日報嚴格審查缺陷回歸測試。"""
import unittest

from PIL import Image

from media.short_strategy import build_short_beats, extract_conflict_number
from media.thumbnails import _daily_thumb_hook
from media.v2_overlay import apply_v2_overlay_image, changed_pixel_count
from scripts.voice_text import display_text


def _base():
    return Image.new("RGB", (1920, 1080), (80, 100, 120))


class TestDaily20261223Fixes(unittest.TestCase):
    def test_presentation_base_accent_only(self):
        scene = {"presentation": {"chart_type": "number_impact"},
                 "slide_title": "9家機構聯手防量子",
                 "numbers": [{"value": 5610000, "label": "",
                              "display": "561 萬顆"}]}
        out = apply_v2_overlay_image(_base(), "number_landing_ritual", scene)
        self.assertGreater(changed_pixel_count(_base(), out), 200)
        # accent 只在安全帶：中央內容區不被大卡覆蓋
        center = out.crop((700, 400, 1220, 680))
        self.assertEqual(center.tobytes(),
                         _base().crop((700, 400, 1220, 680)).tobytes())

    def test_single_value_bars_not_full_width(self):
        scene = {"slide_title": "後量子機構聯盟", "text": "9家一起換鎖",
                 "numbers": [{"value": 9, "label": "", "display": "9 家"}]}
        out = apply_v2_overlay_image(_base(), "chart_emphasis_trio", scene)
        # 面板外左側不應被藍柱填滿
        self.assertEqual(out.getpixel((300, 600)), (80, 100, 120))

    def test_storyboard_boxes_distinct(self):
        # Mo 2026-12-24 13:21：旁白碎片三框禁止，降級單卡；
        # 完整意義 rows 才畫三框且內容相異。
        frag = {"slide_title": "聯盟不是升級本身",
                "text": "以太幣核心開發者12月22日選了名為PQ Orbit的設計，"
                        "準備用在之後的升級上，可是那次升級同樣還沒有日期。",
                "numbers": []}
        out = apply_v2_overlay_image(_base(), "storyboard_alignment", frag)
        # 降級單卡：原三框位置不應有黃色中框
        self.assertNotEqual(out.getpixel((960, 432)), (250, 204, 21, 255))
        scene = {"slide_title": "到期占比",
                 "numbers": [{"label": "Deribit", "value": 76,
                              "display": "76%"},
                             {"label": "OKX", "value": 13.5,
                              "display": "13.5億"},
                             {"label": "Bybit", "value": 7,
                              "display": "7億多"}]}
        out = apply_v2_overlay_image(_base(), "storyboard_alignment", scene)
        boxes = [out.crop((int(1920 * (0.14 + 0.25 * i)), int(1080 * 0.32),
                           int(1920 * (0.36 + 0.25 * i)), int(1080 * 0.48)))
                 for i in range(3)]
        self.assertNotEqual(boxes[0].tobytes(), boxes[2].tobytes())

    def test_count_up_missing_value_keeps_text(self):
        from media.scene_engine.presentation import _count_up
        self.assertEqual(_count_up("561萬顆是什麼意思", 0, 0.5),
                         "561萬顆是什麼意思")

    def test_display_text_keeps_platform_names(self):
        self.assertIn("Coinbase", display_text("包括Coinbase、Kraken"))
        self.assertNotIn("公開資訊", display_text("包括Coinbase、Kraken"))

    def test_conflict_number_compound_unit_and_priority(self):
        self.assertEqual(
            extract_conflict_number("561萬顆BTC暴露", "9家機構組聯盟",
                                    "減少160萬顆，流出2.17億美元"),
            "561萬顆")

    def test_short_beats_no_title_repeat(self):
        beats = build_short_beats(
            "9家機構組後量子聯盟",
            "利多：9家機構組後量子聯盟、暴露量減少160萬顆",
            "風險：ETF單日流出約2.17億美元",
            "想看完整推演，請看今天的正片，順手訂閱",
            total_duration=28, cta_seconds=6)
        texts = [b["text"] for b in beats]
        self.assertEqual(len(texts), len(set(texts)))
        self.assertIn("順手訂閱", texts[-1])

    def test_thumb_hook_conflict_pair(self):
        sdata = {"video_title": "9家機構聯手防量子！以太幣先換鎖，比特幣呢？",
                 "slide_news_details": [{"slide_title": "561萬顆BTC暴露"}]}
        hook = _daily_thumb_hook({}, sdata)
        self.assertIn("561萬顆", hook)


if __name__ == "__main__":
    unittest.main()
