"""第六輪 Hook 卡修正回歸測試：標題句中截斷在源頭、免責末行被金框切掉、
導讀卡孤字換行。全部走真實呼叫路徑（Hook 卡 PNG 實際生成、intro 合成、
導讀卡影格生成），餵入本輪真實超長標題。

本輪真實標題（run 49131675876，transcript 總編輯核心主軸）：
「在比特幣下探 11.35 歷史超賣極端值並於 47,758 美元震盪之際，……」
舊程式：hook_card_title 硬切 14 字 → 「在比特幣下探 11.35 歷」；
導讀卡把「47,758」拆成「47,7／758」三行、孤字獨佔末行；
免責末行「《幣看深潛》｜以太喵 × 比特汪」下半截被金框底線切掉。
"""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image, ImageDraw, ImageFont

from media.branding import (
    HOOK_CARD_SECONDS,
    _wrap_text_balanced,
    create_hook_card_frame,
    create_topic_bridge_video,
    hook_card_title,
    render_intro_with_hook_card,
)

DEJAVU = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
NOTO_BOLD = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
NOTO_REGULAR = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"

# run 49131675876 的真實總編輯主軸（transcript.txt 第 5 行）；main_renderer
# 取 [:30] 當 intro_topic，舊程式再經 hook_card_title 硬切成 14 字。
REAL_EDITORIAL_LEAD = (
    "在比特幣下探 11.35 歷史超賣極端值並於 47,758 美元震盪之際，市場交織著 "
    "38 美元二手礦機的成本壓力、XRPL 借貸漏洞暫緩，以及 ETF 指數調整時差，"
    "本集透過波動與清算風險實驗室，深度拆解極度恐慌（FNG=7）與放量成交"
    "背後的真實籌碼換手與流動性傳導。"
)
REAL_INTRO_TOPIC = REAL_EDITORIAL_LEAD[:30]
REAL_STAT_LINE = "BTC $47,758（+52.65%）・恐慌貪婪 7"


def _test_font():
    """測試字型：優先用正式流程的 Noto CJK 粗體，否則退回 DejaVu。"""
    for candidate in (NOTO_BOLD, NOTO_REGULAR, DEJAVU):
        if os.path.isfile(candidate):
            return candidate
    return None


class HookTitleRewriteTests(unittest.TestCase):
    def test_real_round_title_rewrites_without_mid_sentence_cut(self):
        title = hook_card_title(REAL_INTRO_TOPIC)
        self.assertEqual(title, "比特幣下探 RSI 11.35 超賣")
        # 完整短句、不是句中切斷：結尾是完整詞「超賣」，不是殘字「歷」。
        self.assertNotEqual(title, "在比特幣下探 11.35 歷")
        self.assertTrue(title.endswith("超賣"))
        self.assertIn("RSI", title)
        self.assertIn("11.35", title)
        # 價格 47,758 已被整句刪減（不是 RSI，不得出現在標題裡誤導）。
        self.assertNotIn("47,758", title)
        self.assertNotIn("47", title)

    def test_full_editorial_lead_rewrites_the_same_way(self):
        # 不經 [:30] 也一樣：改寫規則本身處理長句，不靠上游先切。
        self.assertEqual(
            hook_card_title(REAL_EDITORIAL_LEAD), "比特幣下探 RSI 11.35 超賣"
        )

    def test_rsi_value_is_labelled_and_price_is_not(self):
        self.assertEqual(
            hook_card_title("比特幣下探 11.35 歷史超賣極端值"),
            "比特幣下探 RSI 11.35 超賣",
        )
        # 已有 RSI 不重複標示；方向動詞在寬度預算內時保留。
        self.assertEqual(
            hook_card_title("比特幣 RSI 跌至 11.35 歷史超賣"),
            "比特幣 RSI 跌至 11.35 超賣",
        )
        self.assertNotIn("RSI RSI", hook_card_title("比特幣 RSI 跌至 11.35 歷史超賣"))
        # 千分位價格絕不標成 RSI。
        self.assertNotIn("RSI", hook_card_title("BTC 衝上 47,758 美元，市場情緒回暖"))
        # 數字離超賣語境太遠（超過 8 字）不標示。
        self.assertNotIn(
            "RSI",
            hook_card_title("比特幣下探 11.35，隨後市場出現超賣訊號"),
        )

    def test_short_titles_unchanged(self):
        self.assertEqual(
            hook_card_title("FNG 5 極度恐慌，BTC 近 30 日現貨走勢轉弱"),
            "FNG 5 極度恐慌",
        )
        self.assertEqual(hook_card_title(""), "今日加密貨幣市場深度解析")
        self.assertLessEqual(
            len(hook_card_title("量子電腦逼近，BTC 抗量子準備好了嗎？")), 14
        )


class HookCardFrameTests(unittest.TestCase):
    def test_real_title_renders_with_clean_geometry(self):
        font_path = _test_font()
        if font_path is None:
            self.skipTest("no test font available")
        title = hook_card_title(REAL_INTRO_TOPIC)
        with tempfile.TemporaryDirectory() as directory:
            output = os.path.join(directory, "hook.png")
            _, audit = create_hook_card_frame(
                1920, 1080, lambda: font_path,
                title=title, stat_line=REAL_STAT_LINE,
                output_path=output,
            )
            self.assertTrue(os.path.isfile(output))
            # 標題一字不少、單行、沒有縮字級。
            self.assertEqual(audit["title"], title)
            self.assertEqual(audit["title_lines"], [title])
            self.assertTrue(audit["title_fits_one_line"])
            self.assertFalse(audit["title_font_shrunk"])
            self.assertEqual(audit["title_font_size"], 130)
            self.assertGreaterEqual(audit["title_height_ratio"], 0.12)
            self.assertGreater(audit["avatar_group_width_ratio"], 1 / 3)
            # 免責末行完整在金框內側：實測 bbox＋像素雙重驗證。
            self.assertTrue(audit["geometry_ok"], audit["geometry_issues"])
            self.assertTrue(audit["brand_line_clear_of_frame"])
            self.assertTrue(audit["no_text_overlap"])
            self.assertEqual(audit["geometry_issues"], [])
            image = Image.open(output)
            pixels = image.load()
            # 金框底線所在的列：只掃下半部（上半部是金框頂線）。
            gold_rows = [
                y for y in range(image.height // 2, image.height)
                if pixels[960, y][:3] == (251, 191, 36)
            ]
            self.assertTrue(gold_rows, "gold frame bottom stroke not found")
            brand_bottom = audit["brand_line_bbox"][3]
            self.assertLessEqual(brand_bottom + 8, min(gold_rows))
            # 品牌行真的有畫出來（非空白），且在金框上方。
            brand_left, brand_top, brand_right, _ = audit["brand_line_bbox"]
            ink = sum(
                1
                for x in range(brand_left, brand_right, 4)
                for y in range(brand_top, brand_bottom, 2)
                if pixels[x, y][:3] != (9, 13, 22)
            )
            self.assertGreater(ink, 50)

    def test_long_mini_story_title_reflows_without_overlap(self):
        font_path = _test_font()
        if font_path is None:
            self.skipTest("no test font available")
        with tempfile.TemporaryDirectory() as directory:
            output = os.path.join(directory, "hook.png")
            _, audit = create_hook_card_frame(
                1920, 1080, lambda: font_path,
                title="先分清楚：MVRV 是溫度計，不是水晶球",
                stat_line="MVRV 估值溫度計：市值除以實現市值，到底在量什麼？",
                output_path=output,
            )
            self.assertTrue(os.path.isfile(output))
            # 兩行標題仍維持 130px，間距壓縮後 stat 行不撞免責行。
            self.assertEqual(len(audit["title_lines"]), 2)
            self.assertEqual(audit["title_font_size"], 130)
            self.assertTrue(audit["geometry_ok"], audit["geometry_issues"])
            self.assertGreater(audit["avatar_group_width_ratio"], 1 / 3)

    def test_oversized_single_token_shrinks_font_instead_of_clipping(self):
        font_path = _test_font()
        if font_path is None:
            self.skipTest("no test font available")
        with tempfile.TemporaryDirectory() as directory:
            output = os.path.join(directory, "hook.png")
            _, audit = create_hook_card_frame(
                1920, 1080, lambda: font_path,
                title="ABCDEFGHIJKLMNOPQRSTUVWX",
                stat_line="BTC $47,758・恐慌貪婪 7",
                output_path=output,
            )
            self.assertTrue(audit["title_font_shrunk"])
            self.assertLess(audit["title_font_size"], 130)
            self.assertGreaterEqual(audit["title_font_size"], 96)
            self.assertTrue(audit["title_fits_one_line"])
            self.assertTrue(audit["geometry_ok"], audit["geometry_issues"])


class IntroWithHookCardTests(unittest.TestCase):
    def test_real_title_full_intro_path(self):
        font_path = _test_font()
        if font_path is None:
            self.skipTest("no test font available")
        with tempfile.TemporaryDirectory() as directory:
            previous = os.getcwd()
            os.chdir(directory)
            try:
                with mock.patch("media.branding.subprocess.run") as run:
                    run.return_value = mock.Mock(returncode=0)
                    path, audit = render_intro_with_hook_card(
                        width=1920, height=1080,
                        get_system_font_path=lambda: font_path,
                        hook_title=hook_card_title(REAL_INTRO_TOPIC),
                        stat_line=REAL_STAT_LINE,
                        intro_input_args=[
                            "-loop", "1", "-i", "intro_frame.png", "-i", "info.mp4",
                        ],
                        intro_filter="[0:v]format=yuv420p[output]",
                        duration=15.0, fps=24, crf="18", preset="medium",
                    )
                    calls = [call.args[0] for call in run.call_args_list]
                self.assertEqual(path, "intro.mp4")
                self.assertTrue(os.path.isfile("hook_card.png"))
                self.assertEqual(audit["duration_seconds"], HOOK_CARD_SECONDS)
                self.assertTrue(audit["geometry_ok"], audit["geometry_issues"])
                self.assertEqual(audit["title"], "比特幣下探 RSI 11.35 超賣")
                # Mo 2026-12-16 定版 Hook 卡 4 秒，舊 3 秒期待過時。
                self.assertEqual(HOOK_CARD_SECONDS, 4.0)
                self.assertTrue(any(
                    isinstance(args, list) and "-t" in args
                    and f"{HOOK_CARD_SECONDS:.3f}" in args
                    for args in calls
                ))
            finally:
                os.chdir(previous)

    def test_bad_geometry_fails_loud_instead_of_silent_clip(self):
        font_path = _test_font()
        if font_path is None:
            self.skipTest("no test font available")
        with tempfile.TemporaryDirectory() as directory:
            previous = os.getcwd()
            os.chdir(directory)
            try:
                with mock.patch("media.branding.subprocess.run") as run:
                    run.return_value = mock.Mock(returncode=0)
                    with self.assertRaises(RuntimeError) as caught:
                        render_intro_with_hook_card(
                            width=1920, height=1080,
                            get_system_font_path=lambda: font_path,
                            hook_title="比特幣下探 RSI 11.35 超賣",
                            stat_line="X" * 200,
                            intro_input_args=["-loop", "1", "-i", "intro_frame.png"],
                            intro_filter="[0:v]format=yuv420p[output]",
                            duration=15.0, fps=24, crf="18", preset="medium",
                        )
                self.assertIn("Hook 卡版型驗收失敗", str(caught.exception))
                self.assertIn("stat_line_overflows_frame", str(caught.exception))
                # 幾何失敗時不應繼續叫 ffmpeg 合成。
                run.assert_not_called()
            finally:
                os.chdir(previous)


class TopicBridgeWrapTests(unittest.TestCase):
    def test_real_title_wrap_has_no_orphan_or_split_number(self):
        font_path = _test_font()
        if font_path is None:
            self.skipTest("no test font available")
        image = Image.new("RGB", (1920, 1080), "#071426")
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype(font_path, int(1080 * 0.075))
        lines = _wrap_text_balanced(draw, REAL_INTRO_TOPIC, font, int(1920 * 0.43))
        # 不丟字、不拆數字、末行不是孤字／數字殘片。
        self.assertEqual("".join(lines), REAL_INTRO_TOPIC)
        self.assertEqual(sum("47,758" in line for line in lines), 1)
        self.assertNotIn("47,7", lines)
        last_content = [token for token in lines[-1] if token.strip()]
        self.assertGreaterEqual(len(last_content), 2)
        self.assertNotEqual(lines[-1].strip(), "758")

    def test_bridge_video_real_path_renders_short_title(self):
        font_path = _test_font()
        if font_path is None:
            self.skipTest("no test font available")
        with tempfile.TemporaryDirectory() as directory:
            previous = os.getcwd()
            os.chdir(directory)
            try:
                with mock.patch("media.branding.subprocess.run") as run:
                    run.return_value = mock.Mock(returncode=0)
                    output = create_topic_bridge_video(
                        hook_card_title(REAL_INTRO_TOPIC),
                        "以太喵 × 比特汪｜先抓住本集最重要的問題，再一起拆解證據",
                        lambda: font_path,
                        output_path="topic_bridge.mp4",
                        frame_path="topic_bridge.png",
                        width=1920, height=1080, duration=4.5, fps=24, crf="18",
                    )
                self.assertEqual(output, "topic_bridge.mp4")
                self.assertTrue(os.path.isfile("topic_bridge.png"))
                run.assert_called_once()
            finally:
                os.chdir(previous)


class HookAuditWiringTests(unittest.TestCase):
    def test_main_renderer_shares_rewritten_title_and_records_hook_audit(self):
        renderer_source = Path("media/main_renderer.py").read_text(encoding="utf-8")
        # Hook 標題優先取劇本 hook_title、缺了退回 intro_topic，經
        # hook_card_title 改寫後傳入片頭；導讀卡已依 Mo 定版移除
        # （導讀不再佔卡），不得再呼叫 create_topic_bridge_video。
        self.assertIn(
            'hook_title = hook_card_title(str(sdata.get("hook_title") or intro_topic))',
            renderer_source,
        )
        self.assertIn("hook_title=hook_title", renderer_source)
        self.assertNotIn("create_topic_bridge_video(", renderer_source)
        # Hook 卡 audit 寫進逐頁 layout audit（slide 0，不計入投影片數）。
        self.assertIn('"kind": "hook_card"', renderer_source)
        self.assertIn('"slide": 0', renderer_source)
        self.assertIn("daily_slide_layout_audit.jsonl", renderer_source)

    def test_geometry_gate_lives_in_shared_intro_path(self):
        branding_source = Path("media/branding.py").read_text(encoding="utf-8")
        self.assertIn("Hook 卡版型驗收失敗", branding_source)
        self.assertIn('hook_audit.get("geometry_ok")', branding_source)


if __name__ == "__main__":
    unittest.main()
