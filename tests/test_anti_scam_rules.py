"""防詐騙宣導閘門測試（Mo 2026-12-28）。"""
import copy
import importlib.util
import unittest
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "anti_scam_rules", Path(__file__).resolve().parents[1] / "scripts" / "anti_scam_rules.py")
rules = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rules)


def good_plan():
    plan = copy.deepcopy(rules.EPISODE_TEMPLATE)
    plan.update({
        "topic_key": "假交易所客服 LINE",
        "category": "fake_investment",
        "title": "交易所客服要你加 LINE？先判別真偽再行動",
        "script_text": "收到詐騙不用慌，先判別真偽再行動。Apple 沒有 LINE 客服帳號，不要點連結。",
        "one_line_verdict": "Apple 沒有 LINE 客服帳號",
        "visual_explanation": {"annotated_screenshots": 3, "step_by_step_visual_scenes": 8,
                               "text_only_scenes": 2, "total_scenes": 40},
        "sections": {k: f"{rules.SECTION_TITLES[k]}內容" for k in rules.SECTIONS},
        "screenshots": [{"source": "165 打詐儀錶板", "kind": "real_screenshot",
                         "file": f"s{i}.jpg", "content_hash": f"h{i}", "is_real": True,
                         "fabricated": False, "contains_personal_info": True,
                         "masked": True, "annotated": True, "red_box_width_px": 4,
                         "badge_radius_px": 20,
                         "boxes": [[0.1, 0.2, 0.5, 0.3, "破綻文字"]]} for i in range(3)],
        "material_ids": ["a1", "a2", "a3"],
        "dynamic_ratio": 0.8,
        "duration_sec": 600,
        "shorts_duration_sec": 40,
        "shorts_related_video_is_main": True,
        "shorts_description_first_line_is_main_link": True,
        "cta_count": 2,
        "self_score": 95,
        "impersonated_subjects": ["Apple"],
    })
    plan["thumbnail"]["headline"]["text_lines"] = ["假冒Apple客服", "要你加LINE？", "先別點！這是假的"]
    return plan


class AntiScamRulesTest(unittest.TestCase):
    def test_good_plan_passes(self):
        self.assertEqual(rules.validate_episode_plan(good_plan(), ["假蝦皮 iMessage"]), [])

    def test_score_below_95_blocked(self):
        # Mo 2026-12-31：門檻 95，90 分也不過
        for score in (89, 90, 94):
            plan = good_plan(); plan["self_score"] = score
            self.assertTrue(any("95" in e for e in rules.validate_episode_plan(plan)))

    def test_fabricated_screenshot_blocked(self):
        plan = good_plan(); plan["screenshots"][0]["fabricated"] = True
        self.assertTrue(any("偽造" in e for e in rules.validate_episode_plan(plan)))

    def test_unmasked_personal_info_blocked(self):
        plan = good_plan(); plan["screenshots"][0]["masked"] = False
        self.assertTrue(any("遮罩" in e for e in rules.validate_episode_plan(plan)))

    def test_missing_section_and_core_message_blocked(self):
        plan = good_plan(); plan["sections"]["damage_control_sop"] = ""; plan["script_text"] = "快點處理"
        errs = rules.validate_episode_plan(plan)
        self.assertTrue(any("止血" in e for e in errs))
        self.assertTrue(any("核心訊息" in e for e in errs))

    def test_duplicate_topic_blocked_refresh_needs_diff(self):
        plan = good_plan()
        self.assertTrue(any("重複" in e for e in
                            rules.validate_episode_plan(plan, ["假交易所客服LINE"])))
        plan["is_refresh"] = True
        self.assertTrue(any("哪裡不一樣" in e for e in
                            rules.validate_episode_plan(plan, ["假交易所客服LINE"])))
        plan["refresh_diff"] = "這次冒充品牌與引流模板更新"
        self.assertEqual(rules.validate_episode_plan(plan, ["假交易所客服LINE"]), [])

    def test_shorts_and_duration_and_ep_title_blocked(self):
        plan = good_plan()
        plan["shorts_related_video_is_main"] = False
        plan["duration_sec"] = 300
        plan["title"] = "EP01 防詐騙"
        errs = rules.validate_episode_plan(plan)
        self.assertTrue(any("相關影片" in e for e in errs))
        self.assertTrue(any("10 分鐘" in e for e in errs))
        self.assertTrue(any("EP" in e for e in errs))

    def test_one_line_verdict_required(self):
        plan = good_plan(); plan["one_line_verdict"] = ""
        self.assertTrue(any("一句話" in e for e in rules.validate_episode_plan(plan)))
        plan = good_plan(); plan["one_line_verdict"] = "官方不會用 LINE 客服"
        self.assertTrue(any("旁白" in e for e in rules.validate_episode_plan(plan)))

    def test_visual_explanation_required(self):
        plan = good_plan()
        plan["visual_explanation"] = {"annotated_screenshots": 0,
                                      "step_by_step_visual_scenes": 1,
                                      "text_only_scenes": 30, "total_scenes": 40}
        plan["screenshots"][0]["annotated"] = False
        errs = rules.validate_episode_plan(plan)
        self.assertTrue(any("圖文解說不足" in e for e in errs))
        self.assertTrue(any("純文字" in e for e in errs))
        self.assertTrue(any("標註" in e for e in errs))

    def test_thumbnail_grok_format_required(self):
        # 照 GROK 首集格式的規格通過
        self.assertEqual(rules.validate_thumbnail(copy.deepcopy(rules.THUMBNAIL_SPEC)), [])
        # 缺縮圖擋下
        plan = good_plan(); plan.pop("thumbnail", None)
        self.assertTrue(any("縮圖" in e for e in rules.validate_episode_plan(plan)))
        # 尺寸/標籤/手機框/頭像任一不符擋下（中華電信集初版教訓）
        for mutate in (
            lambda th: th.update(width=1080),
            lambda th: th["label"].update(position="top_right"),
            lambda th: th["headline"].update(min_font_px=40),
            lambda th: th["screenshot_phone_frame"].update(red_border=False),
            lambda th: th["screenshot_phone_frame"].update(is_real=False),
            lambda th: th["host_avatars"].update(hosts=["以太喵"]),
            lambda th: th.update(dark_background=False),
        ):
            plan = good_plan(); mutate(plan["thumbnail"])
            self.assertTrue(any("縮圖" in e for e in rules.validate_episode_plan(plan)))

    def test_red_box_thin_precise_gate(self):
        # 細線精確通過；粗線/大徽章/大框/無標籤擋下（筆電集教訓）
        self.assertEqual(rules.validate_annotations(good_plan()["screenshots"]), [])
        for mutate in (
            lambda sh: sh[0].update(red_box_width_px=18),
            lambda sh: sh[0].update(badge_radius_px=55),
            lambda sh: sh[0].update(boxes=[[0.05, 0.05, 0.95, 0.9, "整張"]]),
            lambda sh: sh[0].update(boxes=[[0.1, 0.2, 0.5, 0.3, ""]]),
            lambda sh: sh[0].update(boxes=[]),
        ):
            plan = good_plan(); mutate(plan["screenshots"])
            self.assertTrue(rules.validate_episode_plan(plan))

    def test_real_screenshots_no_icon_repeat_gate(self):
        # 圖示/示意圖、重複hash、不足3張擋下（LINE集教訓）
        for mutate in (
            lambda sh: sh[0].update(kind="icon"),
            lambda sh: sh[1].update(content_hash=sh[0]["content_hash"]),
            lambda sh: sh[1].update(file=sh[0]["file"]),
            lambda sh: sh.pop(),
        ):
            plan = good_plan(); mutate(plan["screenshots"])
            self.assertTrue(any("截圖" in e for e in rules.validate_episode_plan(plan)))

    def test_thumbnail_must_name_impersonated_subject(self):
        # 筆電集教訓：只寫「當選送筆電」沒寫冒用誰，擋下
        plan = good_plan()
        plan["impersonated_subjects"] = ["蔣萬安", "何欣純"]
        plan["thumbnail"]["headline"]["text_lines"] = ["當選送筆電", "實名認證？", "先別轉！這是假的"]
        errs = rules.validate_episode_plan(plan)
        self.assertTrue(any("蔣萬安" in e for e in errs))
        self.assertTrue(any("何欣純" in e for e in errs))
        # 大字逐位寫明被冒用主體才通過
        plan["thumbnail"]["headline"]["text_lines"] = ["假冒蔣萬安、何欣純", "送30／60台筆電？", "先別轉！這是假的"]
        self.assertEqual(rules.validate_episode_plan(plan), [])
        # 缺主體、泛稱、缺大字原文都擋下
        for subjects, lines in (([], ["假冒Apple客服"]), (["候選人"], ["假冒候選人"]),
                                (["Apple"], []), (None, ["假冒Apple客服"])):
            plan = good_plan()
            plan["impersonated_subjects"] = subjects
            plan["thumbnail"]["headline"]["text_lines"] = lines
            self.assertTrue(any("被冒用主體" in e or "泛稱" in e or "大字原文" in e
                                for e in rules.validate_episode_plan(plan)), (subjects, lines))

    def test_patrol_decision(self):
        self.assertTrue(rules.patrol_decision(
            {"topic_key": "假空投釣魚", "category": "fake_investment",
             "has_real_screenshot": True}, [])["produce"])
        silent = rules.patrol_decision({}, [])
        self.assertFalse(silent["produce"]); self.assertTrue(silent["silent"])
        self.assertFalse(rules.patrol_decision(
            {"topic_key": "假空投釣魚", "category": "fake_investment",
             "has_real_screenshot": False}, [])["produce"])

    def test_large_scam_category_gate(self):
        # Mo 2026-12-28：只做大型詐欺，單一產品/小額擋下（假藥局集教訓）
        for category in rules.LARGE_SCAM_CATEGORIES:
            plan = good_plan(); plan["category"] = category
            self.assertEqual(rules.validate_episode_plan(plan), [], category)
            self.assertTrue(rules.patrol_decision(
                {"topic_key": "大型題材", "category": category,
                 "has_real_screenshot": True}, [])["produce"], category)
        for mutate in (
            lambda plan: plan.pop("category"),
            lambda plan: plan.update(category="single_product"),
            lambda plan: plan.update(category="small_amount"),
            lambda plan: plan.update(category="daily_life"),
            lambda plan: plan.update(is_single_product=True),
            lambda plan: plan.update(is_small_amount=True),
        ):
            plan = good_plan(); mutate(plan)
            self.assertTrue(any("大型" in e or "單一產品" in e
                                for e in rules.validate_episode_plan(plan)))
        dec = rules.patrol_decision(
            {"topic_key": "假藥局粉專賣去疣筆", "category": "single_product",
             "is_single_product": True, "has_real_screenshot": True}, [])
        self.assertFalse(dec["produce"]); self.assertTrue(dec["silent"])


if __name__ == "__main__":
    unittest.main()
