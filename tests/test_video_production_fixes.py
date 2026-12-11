"""驗證 TTS 數字唸法、字幕斷行、移除局部變色、視覺版面與無空框機制、維基百科實體素材採集。"""
import inspect
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import media_engine
from media import main_renderer, short_renderer, slide_overlay_plan, story_slides
from media.story_subtitles import split_ass_subtitle
from media.subtitles import (
    build_caption_lines,
    clean_caption_text,
    split_caption_by_pixel_width,
    split_caption_sentences,
    split_short_subtitle_text,
)
from scripts import book_deep_dive_asset_curation, voice_text, wiki_entity_assets


class _FixedWidthDraw:
    def __init__(self, char_px=10):
        self.char_px = char_px

    def textbbox(self, _xy, value, font=None):
        return (0, 0, len(value) * self.char_px, 20)


class TtsNumeralPreservationTests(unittest.TestCase):
    def test_decimals_and_percentages_are_spoken_and_never_dropped_by_ssml(self):
        samples = [
            ("總共0.99億元", "零點九九"),
            ("大約45.35%", "百分之四十五點三五"),
            ("回撤-12.5%，淨流入0.08億美元", "負百分之十二點五"),
            ("總額9,425.74萬元", "九千四百二十五點七四"),
        ]
        for raw, expected in samples:
            spoken = voice_text.pronounce_for_tts(raw)
            self.assertIn(expected, spoken, raw)
            # 模擬 media/tts.py：先 pronounce_for_tts，再 build_ssml_inner
            ssml = voice_text.build_ssml_inner(spoken)
            self.assertIn(expected, ssml, raw)
            self.assertNotIn('interpret-as="cardinal"', ssml, raw)
            # 直接呼叫 build_ssml_inner 也應保留完整數字唸法
            direct_ssml = voice_text.build_ssml_inner(raw)
            self.assertIn(expected, direct_ssml, raw)
            self.assertNotIn('interpret-as="cardinal"', direct_ssml, raw)

    def test_zero_point_ninety_nine_and_forty_five_point_thirty_five_exact(self):
        self.assertEqual(voice_text.pronounce_for_tts("總共0.99億元"), "總共零點九九億元")
        self.assertEqual(voice_text.pronounce_for_tts("大約45.35%"), "大約百分之四十五點三五")


class SubtitleWrappingAndCoherenceTests(unittest.TestCase):
    def test_grouped_number_with_unit_is_never_split_across_lines(self):
        text = "市場今日總成交金額達到9,425,74萬元以上"
        draw = _FixedWidthDraw(char_px=10)
        lines = split_caption_by_pixel_width(draw, text, None, 130)
        self.assertTrue(any("9,425,74萬元" in line for line in lines), lines)
        self.assertFalse(any(line.startswith(",74") for line in lines), lines)

        short_lines = split_short_subtitle_text(text, max_width=12)
        self.assertTrue(
            any("9，425，74萬元" in line_text or "9,425,74萬元" in line_text for line_text, _scale in short_lines),
            short_lines,
        )

        kept_lines = voice_text.split_keeping_numbers(text, limit=14)
        self.assertTrue(any("9,425,74萬元" in line for line in kept_lines), kept_lines)

        sentences = split_caption_sentences(text)
        self.assertEqual(sentences, [text])

        self.assertEqual(clean_caption_text("9,425,74萬元"), "9,425,74萬元")

    def test_story_ass_subtitle_keeps_grouped_number_intact(self):
        text = "市場今日總成交金額達到9,425,74萬元以上"
        # 使用固定寬度的假字型，避免 CI runner 是否安裝 CJK 系統字型影響純切行邏輯測試。
        class FixedFont:
            def getlength(self, value):
                return len(value) * 24

        with (
            mock.patch("media.story_subtitles.ImageFont.truetype", return_value=FixedFont()),
            mock.patch.object(media_engine, "get_system_font_path", return_value="ci-test-font"),
        ):
            chunks = split_ass_subtitle(text, 760, media_engine, font_size=54)
        self.assertTrue(any("9,425,74萬元" in chunk for chunk in chunks), chunks)

    def test_complete_sentence_stays_on_one_line_when_it_fits(self):
        text = "今天市場量能溫和放大，總共0.99億元，大約45.35%。"
        draw = _FixedWidthDraw(char_px=10)
        measure = lambda val: draw.textbbox((0, 0), val)[2]
        lines = build_caption_lines(
            text,
            measure,
            320,
            wrap_fn=lambda chunk: split_caption_by_pixel_width(draw, chunk, None, 320),
        )
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("0.99億元", lines[0])
        self.assertIn("45.35%", lines[0])


class PodcastKeywordHighlightRemovalTests(unittest.TestCase):
    def test_render_and_upload_podcast_removes_ass_keyword_color_highlighting(self):
        self.assertNotIn("highlight_ass_keywords(", inspect.getsource(main_renderer.render_main_video))
        self.assertNotIn("highlight_ass_keywords(", inspect.getsource(short_renderer.render_short_video))


class VisualLayoutAndNoEmptyMediaFrameTests(unittest.TestCase):
    def test_overlay_plan_extracts_hero_metric_and_ambient_focal(self):
        plan = slide_overlay_plan.build_overlay_plan(
            title="比特幣現貨 ETF 單日淨流入 0.99億元",
            points=["機構占比大約45.35%", "鏈上長期持有籌碼持續鎖定"],
            duration=18.0,
            media_role="book_manual",
            manual_position="right",
            role="data",
        )
        self.assertEqual(plan["findings"], [])
        self.assertIsNotNone(plan["heroMetric"])
        self.assertIn("0.99億元", plan["heroMetric"]["value"])
        self.assertIsNotNone(plan["ambientFocal"])
        self.assertEqual(plan["ambientFocal"]["metricValue"], plan["heroMetric"]["value"])

    def test_revideo_scene_syncs_manual_brackets_and_ambient_idle_stage(self):
        tsx = Path("revideo_engine/src/scenes/episode.tsx").read_text(encoding="utf-8")
        self.assertIn("const manualBracketRefs", tsx)
        self.assertIn("manualBracketRefs.map(ref => ref().opacity(0, 0.25, easeOutCubic))", tsx)
        self.assertIn("manualIdleRefs.map(ref => ref().opacity(1, 0.32, easeOutCubic))", tsx)
        self.assertIn("overlay.heroMetric?.value", tsx)

    def test_story_slides_collapses_empty_manual_media_frame_when_idle(self):
        html_src = inspect.getsource(story_slides)
        self.assertIn("story-composition--media-idle", html_src)
        self.assertIn("data-window-start", html_src)
        self.assertIn("data-window-end", html_src)


class WikiEntityAssetsTests(unittest.TestCase):
    def test_extracts_people_books_and_specific_buildings(self):
        text = (
            "維塔利克（Vitalik Buterin）與巴菲特在紐約證券交易所討論《比特幣標準》，"
            "同時提到台北101、United States Capitol 以及納西姆·塔雷伯的《黑天鵝效應》。"
        )
        entities = wiki_entity_assets.extract_named_entities(text, max_entities=16)
        by_type = {}
        for ent in entities:
            by_type.setdefault(ent["entity_type"], []).append(ent["name"])
        self.assertIn("Vitalik Buterin", by_type.get("person", []))
        self.assertIn("Warren Buffett", by_type.get("person", []))
        self.assertIn("The Bitcoin Standard", by_type.get("book", []))
        self.assertIn("New York Stock Exchange Building", by_type.get("building", []))
        self.assertIn("Taipei 101", by_type.get("building", []))
        self.assertIn("United States Capitol", by_type.get("building", []))

    def test_resolve_wikipedia_verifies_commercial_license_and_rejects_noncommercial(self):
        def fake_fetch(url, params=None, timeout=20):
            params = params or {}
            if "wikipedia.org" in url and params.get("prop") == "pageimages|pageprops|info":
                title = params.get("titles", "")
                if title == "Vitalik Buterin":
                    return {
                        "query": {
                            "pages": [{
                                "title": "Vitalik Buterin",
                                "fullurl": "https://en.wikipedia.org/wiki/Vitalik_Buterin",
                                "pageimage": "Vitalik_Buterin_TechCrunch.jpg",
                                "pageprops": {"wikibase_item": "Q19668247"},
                            }]
                        }
                    }
                if title == "Taipei 101":
                    return {
                        "query": {
                            "pages": [{
                                "title": "Taipei 101",
                                "fullurl": "https://en.wikipedia.org/wiki/Taipei_101",
                                "pageprops": {"wikibase_item": "Q84160"},
                            }]
                        }
                    }
                if title == "NonCommercial Book":
                    return {
                        "query": {
                            "pages": [{
                                "title": "NonCommercial Book",
                                "pageimage": "NonCommercial_Cover.jpg",
                                "pageprops": {},
                            }]
                        }
                    }
            if "wikidata.org" in url:
                return {
                    "entities": {
                        "Q84160": {
                            "claims": {
                                "P18": [{"mainsnak": {"datavalue": {"value": "Taipei_101_exterior.jpg"}}}]
                            }
                        }
                    }
                }
            if "openlibrary.org" in url:
                return {"docs": [{"title": "NonCommercial Book", "author_name": ["Test Author"]}]}
            if "commons.wikimedia.org" in url:
                titles = params.get("titles", "")
                if "Vitalik_Buterin_TechCrunch.jpg" in titles:
                    return {
                        "query": {
                            "pages": [{
                                "pageid": 1001,
                                "title": "File:Vitalik Buterin TechCrunch.jpg",
                                "imageinfo": [{
                                    "thumburl": "https://upload.wikimedia.org/vitalik.jpg",
                                    "width": 1200,
                                    "height": 800,
                                    "extmetadata": {
                                        "LicenseShortName": {"value": "CC BY-SA 4.0"},
                                        "Artist": {"value": "TechCrunch"},
                                    },
                                }],
                            }]
                        }
                    }
                if "Taipei_101_exterior.jpg" in titles:
                    return {
                        "query": {
                            "pages": [{
                                "pageid": 1002,
                                "title": "File:Taipei 101 exterior.jpg",
                                "imageinfo": [{
                                    "thumburl": "https://upload.wikimedia.org/taipei101.jpg",
                                    "width": 1600,
                                    "height": 1066,
                                    "extmetadata": {
                                        "LicenseShortName": {"value": "Public domain"},
                                        "Artist": {"value": "Wikimedia Contributor"},
                                    },
                                }],
                            }]
                        }
                    }
                if "NonCommercial_Cover.jpg" in titles:
                    return {
                        "query": {
                            "pages": [{
                                "pageid": 1003,
                                "title": "File:NonCommercial Cover.jpg",
                                "imageinfo": [{
                                    "thumburl": "https://upload.wikimedia.org/nc.jpg",
                                    "width": 1000,
                                    "height": 1400,
                                    "extmetadata": {
                                        "LicenseShortName": {"value": "CC BY-NC-SA 4.0"},
                                    },
                                }],
                            }]
                        }
                    }
            return {"query": {"pages": []}}

        person = wiki_entity_assets.resolve_wikipedia_entity_image(
            {"entity_type": "person", "name": "Vitalik Buterin", "zh_name": "維塔利克", "wiki_titles": ["Vitalik Buterin"]},
            fetch_json=fake_fetch,
        )
        self.assertIsNotNone(person)
        self.assertEqual(person["license_name"], "CC BY-SA 4.0")
        self.assertEqual(person["source_id"], "commons:1001")

        # 驗證 Wikidata P18 fallback（當 Wikipedia 無 pageimage 時）
        building = wiki_entity_assets.resolve_wikipedia_entity_image(
            {"entity_type": "building", "name": "Taipei 101", "zh_name": "台北101", "wiki_titles": ["Taipei 101"]},
            fetch_json=fake_fetch,
        )
        self.assertIsNotNone(building)
        self.assertEqual(building["license_name"], "Public domain")
        self.assertEqual(building["wikidata_id"], "Q84160")

        # 驗證嚴格拒絕 CC BY-NC 非商用圖片
        rejected = wiki_entity_assets.resolve_wikipedia_entity_image(
            {"entity_type": "book", "name": "NonCommercial Book", "wiki_titles": ["NonCommercial Book"]},
            fetch_json=fake_fetch,
        )
        self.assertIsNone(rejected)

    def test_book_deep_dive_plan_attaches_named_entities(self):
        parsed = (
            [{"role": "男", "text": "歡迎來到幣看深潛。"}],
            [{"role": "男", "text": "今天導讀《數位黃金》，探討中本聰與紐約證券交易所的金融變革。"}],
            [{"role": "男", "text": "感謝收看。"}],
            [{"title": "第一幕：緣起", "dialogue": [
                {"role": "女", "text": "布萊恩·阿姆斯壯在矽谷推動交易所合規化。"}
            ]}],
            "數位黃金",
        )
        with mock.patch.object(book_deep_dive_asset_curation, "_parse_script", return_value=parsed):
            plan = book_deep_dive_asset_curation._generate_plan(
                "ep_test",
                "mock-script",
                "deadbeef",
                episode_meta={"title_zh": "數位黃金", "title_original": "Digital Gold", "author": "Nathaniel Popper"},
            )
        records = plan["records"]
        self.assertGreaterEqual(len(records), 2)
        self.assertEqual(records[0]["chapter_title"], "開場")
        self.assertEqual(records[1]["chapter_title"], "書本簡介")
        first_entities = {item["name"] for item in records[1]["named_entities"]}
        self.assertIn("Digital Gold", first_entities)
        self.assertIn("Satoshi Nakamoto", first_entities)
        self.assertIn("New York Stock Exchange Building", first_entities)
        second_entities = {item["name"] for item in records[2]["named_entities"]}
        self.assertIn("Brian Armstrong (businessman)", second_entities)


if __name__ == "__main__":
    unittest.main()
