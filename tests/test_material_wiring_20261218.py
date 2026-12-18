import pathlib, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
def read(p): return (ROOT/p).read_text(encoding="utf-8")
class WiringTests(unittest.TestCase):
    def test_vault_in_production_actions(self):
        prep = read(".github/actions/prepare-production-environment/action.yml")
        pers = read(".github/actions/persist-production-media/action.yml")
        self.assertIn("media_library_vault.py download", prep)
        self.assertIn("media_library_vault.py upload", pers)
        self.assertIn("asset_usage_ledger.json", prep)
        self.assertIn("asset_usage_ledger.json", pers)
        self.assertIn("video_registry.json", pers)
        self.assertIn("register_video", prep)
    def test_workflows_video_type(self):
        for f in ["render.yml","book_deep_dive.yml","minimal_story.yml",
                  "special_topic.yml","daily_laomo_assemble.yml"]:
            self.assertIn("video-type:", read(f".github/workflows/{f}"), f)
    def test_shorts_layout_wired(self):
        s = read("media/short_renderer.py")
        self.assertIn("choose_shorts_layout", s)
        self.assertIn("layout-{shorts_layout_variant}", s)
    def test_book_hard_exclude(self):
        s = read("scripts/book_deep_dive_asset_curation.py")
        self.assertIn("fresh = [r for r in candidates", s)
if __name__ == "__main__": unittest.main()
