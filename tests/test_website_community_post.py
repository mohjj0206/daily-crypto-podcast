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
    def test_draft_generation_can_skip_history_until_publish_succeeds(self):
        import hashlib
        import os
        import tempfile
        from pathlib import Path

        article_url = "https://example.com/article"
        digest = hashlib.sha256(article_url.encode()).hexdigest()
        with tempfile.TemporaryDirectory() as directory:
            history = Path(directory) / "published-history.json"
            output = Path(directory) / "draft.json"
            with patch.dict(os.environ, {
                "ARTICLE_URL": article_url,
                "COMMUNITY_POST_HISTORY": str(history),
                "COMMUNITY_POST_OUTPUT": str(output),
                "COMMUNITY_POST_RECORD_HISTORY": "false",
                "GITHUB_STEP_SUMMARY": str(Path(directory) / "summary.md"),
            }), patch.object(app, "OUTPUT", output), patch.object(app, "HISTORY", history), patch.object(
                app, "fetch_article", return_value=("標題", "文章正文" * 200, article_url)
            ), patch.object(
                app, "make_draft", return_value={"text": "草稿", "character_count": 2, "published": False}
            ):
                app.main()
            self.assertTrue(output.exists())
            self.assertFalse(history.exists())
            self.assertEqual(json.loads(output.read_text(encoding="utf-8"))["source_hash"], digest)

    def test_community_post_requests_reasonable_generation_budget(self):
        with patch.object(app, "call_gemini", return_value=json.dumps({
            "summary": "這是摘要。",
            "keywords": ["比特幣", "量子威脅", "密碼學"],
        })) as mocked:
            app.make_draft("標題", "正文", "https://example.com")
        self.assertEqual(mocked.call_args.kwargs["max_output_tokens"], 3600)
        self.assertTrue(mocked.call_args.kwargs["json_mode"])

    def test_500_character_limit_is_enforced(self):
        with patch.object(app,"call_gemini",return_value=json.dumps({"summary":"測試"*260,"keywords":["比特幣","量子威脅","密碼學"]})):
            with self.assertRaises(ValueError): app.make_draft("標題","正文","https://example.com")
if __name__=="__main__": unittest.main()
