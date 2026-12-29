import importlib.util, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
EP = json.loads((ROOT/"assets/anti_scam/cathay_2026-12-28/episode.json")
                .read_text("utf-8"))
spec = importlib.util.spec_from_file_location(
    "anti_scam_rules", ROOT/"scripts/anti_scam_rules.py")
rules = importlib.util.module_from_spec(spec); spec.loader.exec_module(rules)

def test_episode_content_rules():
    script = "".join(l["text"] for l in EP["lines"])
    assert "不用慌" in script and "判別真偽" in script
    assert EP["one_line_verdict"] in script
    assert "EP" not in EP["title"] and "老莫" not in script
    sections = [l["section"] for l in EP["lines"]]
    assert sections == sorted(sections, key=rules.SECTIONS.index)
    for s in rules.SECTIONS:
        assert any(l["section"] == s and l["visual"] in
                   ("steps","shot1","shot3","shot4","verdict")
                   for l in EP["lines"]), s
    assert sum(1 for l in EP["lines"]
               if l["visual"] in ("shot1","shot3","shot4")) >= 2
    assert 2400 <= len(script) <= 3400
    assert sum(len(l["text"]) for l in EP["shorts_lines"]) <= 220
    cta = script.count("訂閱")
    assert 2 <= cta <= 3
