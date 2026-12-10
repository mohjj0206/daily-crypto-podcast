import unittest

from scripts.book_deep_dive_paragraph_assets import _covered, _paragraphs


class BookDeepDiveParagraphAssetTests(unittest.TestCase):
    def test_each_dialogue_line_is_a_separate_visual_requirement(self):
        package = {"story": {"slides": [
            {"visual_query": "bitcoin mining facility", "dialogue": [
                {"speaker": "A", "text": "第一段，介紹比特幣挖礦。"},
                {"speaker": "B", "text": "第二段，說明礦工如何驗證交易。"},
            ]}
        ]}}
        paragraphs = _paragraphs(package)
        self.assertEqual(len(paragraphs), 2)
        self.assertEqual([item["paragraph_index"] for item in paragraphs], [0, 1])
        self.assertEqual([item["chapter"] for item in paragraphs], [0, 0])

    def test_existing_anchor_substring_counts_as_paragraph_coverage(self):
        paragraph = {"chapter": 2, "text": "比特幣的總量上限是兩千一百萬枚，規則寫在程式碼裡。"}
        entries = [{"chapter": 2, "anchor_text": "總量上限是兩千一百萬枚"}]
        self.assertTrue(_covered(entries, paragraph))
        self.assertFalse(_covered(entries, {"chapter": 3, "text": paragraph["text"]}))
