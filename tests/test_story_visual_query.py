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


if __name__ == "__main__":
    unittest.main()
