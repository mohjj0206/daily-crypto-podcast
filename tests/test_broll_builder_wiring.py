"""Hub §31：全部上 GitHub＋builder 引用 B-roll skill 接線測試。"""
import pathlib
ROOT = pathlib.Path(__file__).resolve().parent.parent

def test_skills_synced_to_repo():
    d = ROOT / "docs" / "custom-skills"
    names = sorted(p.name for p in d.iterdir() if p.is_dir())
    assert "broll-precision" in names and len(names) >= 8
    for n in names:
        assert (d / n / "SKILL.md").exists(), n

def test_hub_section31_and_crossrefs():
    hub = (ROOT / "docs" / "CHANNEL_SOUL_RULES_HUB.md").read_text(encoding="utf-8")
    assert "§31 全部上 GitHub" in hub and "docs/custom-skills" in hub
    assert hub.count("§31") >= 4  # §4.2/4.3/§26 交叉引用＋本節

def test_builders_reference_broll_skill():
    for p in ("video_engine_v2/build_shorts_grok.py",
              "video_engine_v2/series_video_builder.py"):
        src = (ROOT / p).read_text(encoding="utf-8")
        assert "validate_broll_declaration" in src and "declare_broll" in src, p

if __name__ == "__main__":
    test_skills_synced_to_repo(); test_hub_section31_and_crossrefs()
    test_builders_reference_broll_skill(); print("ok")
