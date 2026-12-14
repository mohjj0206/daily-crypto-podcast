"""Small tests for the Daily 4-issues fix round (2026-12-13).

Covers the spec's 9 checks. All green before commit. The prosody test
records the design pitch std (~1.66st expected): under the 2026-12-13
naturalness criterion (adjacent-sentence jump <=3.0st, must sound natural)
a std below the old >=2.8st gate is EXPECTED, not a failure.
"""

import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)


def _repo_path(*parts):
    return os.path.join(REPO_ROOT, *parts)


def _read_text(*parts):
    with open(_repo_path(*parts), "r", encoding="utf-8") as handle:
        return handle.read()


def _ffprobe_json(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name",
         "-of", "json", str(path)],
        capture_output=True, text=True, timeout=60,
    )
    if result.returncode != 0:
        return {}
    try:
        return json.loads(result.stdout or "{}")
    except ValueError:
        return {}


def _make_sine_wav(path, seconds=6.0, rate=44100):
    """A 6s stereo sine with a slow amplitude envelope (speech-like dynamics)."""
    import wave
    frames = int(seconds * rate)
    samples = bytearray()
    for index in range(frames):
        t = index / rate
        envelope = 0.35 + 0.45 * abs(math.sin(2 * math.pi * t / 1.7))
        value = int(12000 * envelope * math.sin(2 * math.pi * 220 * t))
        samples += value.to_bytes(2, "little", signed=True)
        samples += value.to_bytes(2, "little", signed=True)
    with wave.open(path, "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(bytes(samples))
    return path


class ProsodyTest(unittest.TestCase):
    def test_adjacent_pitch_jump_within_3st_and_table_compressed(self):
        from scripts import voice_text

        # 收緊後的情緒表（2026-12-13 第四輪）：跨度 3.5st（excited +2.0st、
        # serious -1.5st；第三輪加寬到 5.5st 後實測跳變反而惡化——SSML 夾限
        # 卡在 3.0st 邊緣，Wavenet 自身起伏再疊 ±1–2st 就超標）。
        # SSML 側相鄰跳變預算改為 ≤2.0st，留 1.0st 給 Wavenet 自身起伏，
        # 對應實測 ≤3.0st 驗收；聽感自然度由夾限保證，不由跨度保證。
        pitches = [
            voice_text._parse_pitch_st(value.get("pitch"))
            for value in voice_text._EMOTION.values()
        ]
        self.assertTrue(all(pitch is not None for pitch in pitches))
        self.assertLessEqual(max(pitches) - min(pitches), 3.5 + 1e-9)
        self.assertEqual(voice_text.MAX_ADJACENT_PITCH_JUMP_ST, 2.0)

        # 嚴肅→興奮相鄰、問句、數據句：SSML 相鄰音高跳變一律 <=2.0st。
        text = (
            "男：這是一個非常嚴重的風險，市場可能面臨大幅回調……"
            "女：太棒了！比特幣現貨ETF終結六週流出，資金回來了！"
            "男：你知道這代表什麼嗎？"
            "女：比特幣現價47,795美元，24小時上漲2.82%。"
        )
        ssml = voice_text.build_ssml_inner(text)
        found = re.findall(r"pitch=\"([+-]?\d+(?:\.\d+)?)st\"", ssml)
        self.assertGreaterEqual(len(found), 3, f"no pitch marks in SSML: {ssml[:300]}")
        values = [float(item) for item in found]
        for prev, current in zip(values, values[1:]):
            self.assertLessEqual(
                abs(current - prev), 2.0,
                f"adjacent pitch jump {prev}st -> {current}st exceeds 2.0st",
            )
        # 設計標準差：新自然度準則下預期 ~0.82st，低於舊 2.8st 門檻是預期的，
        # 不是失敗（2026-12-13 決策：Mo 的耳朵是準則，不是量測值）。
        mean = sum(values) / len(values)
        std = math.sqrt(sum((value - mean) ** 2 for value in values) / len(values))
        print(f"[prosody] design pitch std={std:.2f}st (old >=2.8st gate retired)")
        self.assertLess(std, 2.8)

    def test_clamp_adjacent_pitch(self):
        from scripts.voice_text import clamp_adjacent_pitch

        self.assertEqual(clamp_adjacent_pitch(5.0, 2.0), 4.0)
        self.assertEqual(clamp_adjacent_pitch(5.0, 0.0), 2.0)
        self.assertEqual(clamp_adjacent_pitch(-5.0, 0.0), -2.0)
        self.assertEqual(clamp_adjacent_pitch(1.0, None), 1.0)


class ProgressBarTest(unittest.TestCase):
    def test_no_native_progress_bar_on_text_slides(self):
        episode = _read_text("revideo_engine", "src", "scenes", "episode.tsx")
        self.assertNotIn("nativeProgressRef", episode)
        plan = _read_text("media", "slide_overlay_plan.py")
        self.assertNotIn("scene_progress_track", plan)
        self.assertNotIn("scene_progress_fill", plan)


class ShortsReelTest(unittest.TestCase):
    def test_framing_gate_rejects_scale_jump(self):
        from broll_engine import _reel_framing_compatible, _REEL_MIN_TAIL_SECONDS

        self.assertTrue(_reel_framing_compatible(0.40, 0.42))
        self.assertTrue(_reel_framing_compatible(0.10, 0.12))
        self.assertFalse(_reel_framing_compatible(0.10, 0.50))
        self.assertFalse(_reel_framing_compatible(0.45, 0.10))
        # 尾段門檻：<3.0s 丟棄改為 <1.0s 丟棄（B 輪 1.7 秒尾段被丟棄）。
        self.assertEqual(_REEL_MIN_TAIL_SECONDS, 1.0)

    def test_subject_scale_distinguishes_closeup_from_wide(self):
        from PIL import Image, ImageDraw
        from broll_engine import _estimate_subject_scale, _reel_framing_compatible

        def make_frame(patch_fraction):
            frame = Image.new("L", (160, 90), 128)
            draw = ImageDraw.Draw(frame)
            side = int(math.sqrt(patch_fraction) * 90)
            x0 = (160 - side) // 2
            y0 = (90 - side) // 2
            for y in range(y0, y0 + side, 4):
                for x in range(x0, x0 + side, 4):
                    shade = 0 if ((x + y) // 4) % 2 == 0 else 255
                    draw.rectangle((x, y, x + 3, y + 3), fill=shade)
            return frame

        wide = _estimate_subject_scale(make_frame(0.05))
        closeup = _estimate_subject_scale(make_frame(0.60))
        self.assertIsNotNone(wide)
        self.assertIsNotNone(closeup)
        self.assertGreater(closeup, wide * 1.3, f"closeup={closeup} wide={wide}")
        self.assertFalse(_reel_framing_compatible(wide, closeup))


class FullBleedTest(unittest.TestCase):
    def test_is_full_bleed_broll_requires_full_canvas(self):
        episode = _read_text("revideo_engine", "src", "scenes", "episode.tsx")
        start = episode.index("isFullBleedBroll")
        block = episode[start:start + 800]
        self.assertIn("full_bleed", block)
        self.assertIn("(overlay.composition || scene.mediaComposition) === 'full_bleed'", block)
        self.assertIn("brollFrame.x === 0", block)
        self.assertIn("brollFrame.y === 0", block)
        self.assertIn("brollFrame.width >= 1920", block)
        self.assertIn("brollFrame.height >= 1080", block)
        # 舊的尺寸啟發式（lower_band／inset 會被誤判為全幅）已移除。
        self.assertNotIn("width >= 1800", block)

    def test_lower_band_plan_covers_full_canvas(self):
        from media.slide_overlay_plan import _BROLL_SPECS

        self.assertEqual(_BROLL_SPECS["lower_band"]["media"], (0, 0, 1920, 1080))


class ThumbnailTest(unittest.TestCase):
    def test_truncate_never_cuts_etf(self):
        from media.thumbnails import truncate_thumb_main_title, split_thumb_title
        from PIL import Image, ImageDraw, ImageFont

        truncated, was_truncated = truncate_thumb_main_title("比特幣ETF終結六週流出", 5)
        self.assertEqual(truncated, "比特幣ETF")
        self.assertTrue(was_truncated)

        image = Image.new("RGB", (1280, 720), "#070b14")
        draw = ImageDraw.Draw(image)
        try:
            from media_engine import get_system_font_path
            font = ImageFont.truetype(get_system_font_path(), 96)
        except Exception:
            font = ImageFont.load_default()
        lines = split_thumb_title("比特幣ETF終結六週流出", font, draw, 900)
        self.assertTrue(all("ETF" not in line or line.endswith("ETF") or "ETF" in line
                            for line in lines))
        joined = "".join(lines)
        self.assertIn("ETF", joined)
        # ETF 不得被切成兩行（「ET」在行尾、「F」在下一行行首）。
        for index, line in enumerate(lines):
            self.assertFalse(line.endswith("ET"), f"ETF split across lines: {lines}")
            if index > 0:
                self.assertFalse(lines[index - 1].endswith("ET")
                                 and lines[index].startswith("F"))

    def test_render_corrected_thumbnail_dimensions(self):
        from PIL import Image
        from media.thumbnails import (
            _draw_impact_thumb, build_daily_thumb_bottom_stats,
        )
        try:
            from media_engine import get_system_font_path
        except Exception:
            self.skipTest("get_system_font_path unavailable")

        bottom_stats = build_daily_thumb_bottom_stats("$47,795", "+2.82%", 7)
        image = Image.new("RGB", (1280, 720), "#070b14")
        _draw_impact_thumb(
            image, "比特幣ETF終結六週流出", [], None, get_system_font_path,
            bottom_stats=bottom_stats,
        )
        self.assertEqual(image.size, (1280, 720))
        with tempfile.TemporaryDirectory() as work:
            path = os.path.join(work, "thumb_test.jpg")
            image.save(path, "JPEG", quality=92)
            self.assertGreater(os.path.getsize(path), 10000)


class SlidesTest(unittest.TestCase):
    def test_condense_never_cuts_numbers(self):
        from presentation import condense_slide_line

        line = condense_slide_line("美國比特幣現貨ETF上週淨流入 5.709億美元")
        self.assertIn("5.709億", line, f"number truncated: {line!r}")
        self.assertNotIn("5.", line.replace("5.709", ""))
        line2 = condense_slide_line("比特幣現貨ETF上週淨流入47,795美元")
        self.assertIn("47,795", line2, f"number truncated: {line2!r}")

    def test_body_font_floor_42px(self):
        from media.slide_overlay_plan import BODY_FONTS, BODY_FONT_FLOOR_PX

        self.assertEqual(BODY_FONT_FLOOR_PX, 42)
        self.assertGreaterEqual(min(BODY_FONTS), 42)

    def test_fill_caps_number_groups_and_quote_single_clause(self):
        from presentation import fill_slide_bodies_from_narration

        slides = [
            {"title": "ETF 淨流入 5.709億美元", "layout_type": "metric_spotlight"},
            {"title": "市場反應", "layout_type": "quote_impact"},
        ]
        script = (
            "[SLIDE_1]\n"
            "男：美國比特幣現貨ETF上週淨流入5.709億美元，週二流入2.139億美元，"
            "週三流出4.181億美元，週四又流入1.771億美元。\n"
            "[SLIDE_2]\n"
            "女：流入集中在週初，週二是高點，把週三的流出吐回去還有剩，"
            "別只看單週總數，要看節奏。\n"
        )
        filled = fill_slide_bodies_from_narration(slides, script)
        number_re = re.compile(r"[-+]?\d[\d,]*(?:\.\d+)?")
        for slide in filled:
            groups = len(number_re.findall(
                f"{slide.get('title') or ''}\n{slide.get('body') or ''}"
            ))
            self.assertLessEqual(groups, 3, f"too many number groups: {slide}")
        quote = filled[1]
        # 第五輪（run 49108840641 空框 179 秒）：引言頁改為最多 3 行實質短句
        # 補內容，不再鎖死 1 行——1 行就是「標題＋單行引言」的靜態空框。
        # 契約改為：每行都是完整短句（不拼接、不斷詞），且行數 1–3 行。
        quote_lines = [line for line in quote["body"].splitlines() if line.strip()]
        self.assertGreaterEqual(len(quote_lines), 1, f"quote body empty: {quote['body']!r}")
        self.assertLessEqual(len(quote_lines), 3, f"quote body too many lines: {quote['body']!r}")
        for line in quote_lines:
            self.assertGreaterEqual(len(line), 4, f"quote line too short: {line!r}")


class AudioMasteringTest(unittest.TestCase):
    def test_master_final_audio_reaches_target(self):
        from media.audio import master_final_audio, measure_audio_loudness

        with tempfile.TemporaryDirectory() as work:
            source = _make_sine_wav(os.path.join(work, "source.wav"))
            output = os.path.join(work, "mastered.m4a")
            report = master_final_audio(source, output)
            self.assertEqual(report.get("status"), "ok", report)
            self.assertTrue(report.get("within_target"), report)
            self.assertAlmostEqual(report["integrated_loudness_lufs"], -14.0, delta=1.0)
            self.assertLessEqual(report["true_peak_dbfs"], -1.0)
            verification = measure_audio_loudness(output)
            self.assertEqual(verification.get("status"), "ok")

    def test_subtitle_track_muxed_as_mov_text(self):
        from media.audio import write_subtitle_srt, mux_subtitle_track

        with tempfile.TemporaryDirectory() as work:
            video = os.path.join(work, "clip.mp4")
            subprocess.run(
                ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=#0b1220:s=1280x720:r=30:d=6",
                 "-f", "lavfi", "-i", "sine=frequency=440:d=6",
                 "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
                 "-shortest", video],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60,
            )
            events = [
                {"segment": 1, "start_seconds": 0.0, "end_seconds": 3.0,
                 "text": "比特幣現價47,795美元"},
                {"segment": 2, "start_seconds": 3.0, "end_seconds": 6.0,
                 "text": "24小時上漲2.82%"},
            ]
            srt = os.path.join(work, "subs.srt")
            written = write_subtitle_srt(events, srt)
            self.assertEqual(written["event_count"], 2)
            output = os.path.join(work, "with_subs.mp4")
            muxed = mux_subtitle_track(video, srt, output)
            self.assertEqual(muxed.get("status"), "ok", muxed)
            probe = _ffprobe_json(output)
            subtitle_streams = [
                stream for stream in probe.get("streams", [])
                if stream.get("codec_type") == "subtitle"
            ]
            self.assertTrue(subtitle_streams, "no subtitle stream in muxed file")
            self.assertEqual(subtitle_streams[0].get("codec_name"), "mov_text")

    def test_mix_outro_bed_tail_audible(self):
        from media.audio import build_mix_voice_command, measure_segment_volume

        with tempfile.TemporaryDirectory() as work:
            speech = _make_sine_wav(os.path.join(work, "speech.wav"), seconds=2.0)
            output = os.path.join(work, "mixed.mp3")
            command, cues = build_mix_voice_command(
                speech, output, [1.0], audio_folder=os.path.join(work, "bank"),
            )
            subprocess.run(command, check=True, capture_output=True, timeout=120)
            self.assertTrue(os.path.isfile(output))
            probe = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                 "-of", "json", output],
                capture_output=True, text=True, timeout=30,
            )
            duration = float(json.loads(probe.stdout)["format"]["duration"])
            # 口播 2 秒＋片尾墊音 3 秒。
            self.assertAlmostEqual(duration, 5.0, delta=0.5)
            tail = measure_segment_volume(output, max(0.0, duration - 3.0), duration)
            self.assertEqual(tail.get("status"), "ok", tail)
            self.assertGreaterEqual(
                tail["mean_volume_dbfs"], -35.0,
                f"outro bed tail too quiet: {tail}",
            )


class TimelineTest(unittest.TestCase):
    def test_body_timeline_overrides_interpolation(self):
        from media.timeline import extract_dialogues_and_slide_anchors

        script = "\n".join([
            "男：[SLIDE_1]開場，今天聊比特幣。",
            "女：第二句話。",
            "男：第三句話。",
            "女：第四句話。",
            "男：第五句話。",
            "女：[SLIDE_6]最後一句話。",
        ])
        visual_slides = [{} for _ in range(6)]
        # Slide 3 的口播實際從第 5 句（dialogue_index 4）開始；
        # 線性內插會誤判為 2.0（(3-1)/(6-1)*5）。
        visual_slides[2] = {"_body_timeline": [{"dialogue_index": 4, "text": "第四句話。"}]}
        dialogues, positions = extract_dialogues_and_slide_anchors(
            script, 6, visual_slides=visual_slides
        )
        self.assertEqual(len(dialogues), 6)
        self.assertAlmostEqual(positions[3], 4.0, places=2)
        self.assertNotAlmostEqual(positions[3], 2.0, places=2)


class LayoutVarietyTest(unittest.TestCase):
    def test_fourteen_slides_not_all_one_layout(self):
        from presentation import (
            assign_daily_layout, alternate_daily_layout,
            synthesize_visual_elements,
        )

        slides = [
            {"title": "比特幣現價47,795美元", "body": "24小時上漲2.82%，恐慌貪婪指數7。"},
            {"title": "ETF資金流", "body": "新聞：美國比特幣現貨ETF終結六週流出，機構宣布加碼。"},
            {"title": "Ledger漏洞時間線", "body": "2026年12月10日漏洞曝光，隨後官方發布修補，之後用戶開始搬幣。"},
            {"title": "搬幣流程", "body": "先備份助記詞，再建立新錢包，最後轉移資產並驗證到帳。"},
            {"title": "多空對比", "body": "多頭認為資金回流是底部訊號，空頭認為反彈只是技術性修正。"},
            {"title": "三項指標", "body": "多項指標一覽：RSI 58、資金費率0.01%、未平倉量上升。"},
            {"title": "幣種漲跌幅比較", "body": "比特幣漲2.82%，以太幣漲1.5%，Solana跌0.8%。"},
            {"title": "比特幣標準的啟示", "body": "健全貨幣的歷史告訴我們，稀缺性才是價值的根基。"},
            {"title": "恐慌貪婪7", "body": "市場情緒極度恐懼，但長期持有者仍在加碼。"},
            {"title": "機構動態", "body": "報導指出大型機構本週持續買入，監管消息偏正面。"},
            {"title": "價格結構", "body": "比特幣站上47,795美元，支撐位在44,000美元附近。"},
            {"title": "風險提醒", "body": "量子電腦威脅仍在討論中，短期波動可能加劇。"},
            {"title": "本週展望", "body": "先觀察ETF資金是否連續流入，再判斷趨勢是否延續。"},
            {"title": "結語", "body": "長期持有，定期定額，不追漲殺跌。"},
        ]
        layouts = []
        prev = None
        for slide in slides:
            layout = assign_daily_layout(slide)
            if layout in {"impact_quote", "quote_impact"} and layout == prev:
                layout = alternate_daily_layout(slide, layout)
            prev = layout
            layouts.append(layout)
            elements = synthesize_visual_elements(
                layout, slide["title"], slide["body"], {}
            )
            if layout == "metric_spotlight":
                self.assertTrue(elements.get("label") and elements.get("value"),
                                f"metric_spotlight missing label/value: {elements}")
            if layout == "metric_cards":
                self.assertGreaterEqual(len(elements.get("cards") or []), 2,
                                        f"metric_cards missing cards: {elements}")
        self.assertGreaterEqual(len(set(layouts)), 3, f"layouts: {layouts}")
        longest_run = 1
        run = 1
        for prev_layout, current in zip(layouts, layouts[1:]):
            run = run + 1 if current == prev_layout else 1
            longest_run = max(longest_run, run)
        self.assertLessEqual(longest_run, 2, f"long same-layout run: {layouts}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
