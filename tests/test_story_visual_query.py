import unittest

from media.story_visual_query import resolve_story_broll_query, story_query_tokens, story_visual_query_is_specific


class StoryVisualQueryTests(unittest.TestCase):
    def test_generic_crypto_search_is_not_specific(self):
        self.assertFalse(story_visual_query_is_specific("bitcoin crypto blockchain market"))
        self.assertTrue(story_visual_query_is_specific("bitcoin mining hardware facility"))

    def test_query_tokens_exclude_generic_asset_labels(self):
        self.assertEqual(story_query_tokens("Bitcoin mining hardware research footage"), {"mining", "hardware"})

    def test_authored_query_requires_multiple_terms_matching_scene_mapper(self):
        calls = []
        def mapper(scene):
            calls.append(scene)
            return "bitcoin mining rigs hash calculation" if not scene["body"] else "bitcoin mining hardware facility"
        page = {"big": "比特幣礦機如何計算雜湊", "lines": ["ASIC 晶片持續執行 SHA-256"], "dialogue": [{"role": "男", "text": "礦工調整 nonce。"}], "visual_query": "luxury yacht ocean sunset"}
        result = resolve_story_broll_query(page, mapper)
        self.assertEqual(result, "bitcoin mining rigs hash calculation")
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0]["body"], "")
        self.assertIn("nonce", calls[1]["body"])

    def test_authored_query_is_kept_when_two_scene_terms_match(self):
        self.assertEqual(resolve_story_broll_query({"big": "穩定幣支付", "visual_query": "stablecoin payment wallet"}, lambda _scene: "stablecoin payment wallet terminal"), "stablecoin payment wallet")

    def test_unmapped_specific_authored_query_remains_fallback(self):
        self.assertEqual(resolve_story_broll_query({"visual_query": "quantum computer laboratory security"}, lambda _scene: ""), "quantum computer laboratory security")

    def test_overview_scene_with_thermometer_title_derives_a_searchable_query(self):
        # MVRV S1 總覽頁：標題沒有幣種與事件詞，舊版查詢為空、整幕 0 秒 B-roll。
        # 標題含「溫度計」時應從標題衍生出具體查詢。
        # M-R4（2026-12-12）：溫度計規則的回傳查詢已換成比特幣價錢圖——
        # thermometer／gauge／temperature 等詞會誤 match 醫療體溫計與
        # 工業儀表（I 輪車諾比、L 輪 48 筆醫療誤判的根源），所以查詢
        # 不再含 thermometer；「可搜尋、夠具體」才是本測試的意圖。
        import presentation

        page = {
            "big": "MVRV 估值溫度計：市值除以實現市值，到底在量什麼？",
            "lines": ["以 2026-12-11 前可查證的公開資料", "拆解 MVRV 估值溫度計：市值除以實現市值"],
            "dialogue": [{"role": "男", "text": "MVRV 低於 1，只代表全市場平均起來處於虧損狀態。"}],
        }
        result = resolve_story_broll_query(page, presentation.assign_broll_query)
        self.assertTrue(result)
        self.assertTrue(story_visual_query_is_specific(result))
        self.assertEqual(result, "bitcoin price chart on screen")

    def test_empty_query_falls_back_to_editor_keywords_from_the_title(self):
        # 標題沒有主題規則可對應、也沒有作者查詢時，用編輯器建議詞衍生查詢，
        # 不讓場景完全沒有可搜尋的查詢；完全無關鍵詞時仍回空字串。
        self.assertEqual(
            resolve_story_broll_query({"big": "今天價格怎麼走", "visual_query": ""}, lambda _scene: ""),
            "cryptocurrency price chart",
        )
        self.assertEqual(
            resolve_story_broll_query({"big": "隨便聊聊", "visual_query": ""}, lambda _scene: ""),
            "",
        )


if __name__ == "__main__":
    unittest.main()
