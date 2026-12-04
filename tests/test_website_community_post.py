import json
import unittest
from unittest.mock import patch
import website_community_post as app

class DraftTests(unittest.TestCase):
    def test_rejects_http(self):
        with self.assertRaises(ValueError): app.validate_url("http://example.com")
    def test_rejects_localhost(self):
        with self.assertRaises(ValueError): app.validate_url("https://localhost/")
    def test_draft_has_source_and_is_not_published(self):
        with patch.object(app,"call_gemini",return_value=json.dumps({"summary":"這是摘要。","keywords":["比特幣","量子威脅","密碼學"]})):
            d=app.make_draft("來源標題","文章正文","https://example.com/a")
        self.assertIn("來源：來源標題",d["text"]); self.assertFalse(d["published"])
        self.assertLessEqual(d["character_count"],500); self.assertEqual(d["limit"],500)
        self.assertEqual(d["character_count"],len("這是摘要。來源：來源標題搜尋關鍵字：比特幣、量子威脅、密碼學文章連結："))
    def test_500_character_limit_is_enforced(self):
        with patch.object(app,"call_gemini",return_value=json.dumps({"summary":"測試"*260,"keywords":["比特幣","量子威脅","密碼學"]})):
            with self.assertRaises(ValueError): app.make_draft("標題","正文","https://example.com")
if __name__=="__main__": unittest.main()
