import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.narration_rules import find_internal_terms, find_internal_terms_in_episode


def test_internal_terms_detected():
    # 2026-12-30 台電防詐集實際外露樣本
    assert find_internal_terms("冷笑話：我家電表不催繳") == ["冷笑話"]
    assert find_internal_terms("說個冷笑話，我家電表最有禮貌") == ["冷笑話"]
    assert find_internal_terms("鬥嘴：比特汪算節電獎勵") == ["鬥嘴"]
    assert find_internal_terms("衝突開場 Hook [[笑話梗]] CTA")
    assert find_internal_terms("我家電表不催繳") == []
    assert find_internal_terms("台電簡訊不會附連結，有連結就是假的，認明111") == []


def test_episode_scan_covers_headline_text_and_shorts():
    ep = {"title": "正常標題",
          "lines": [{"headline": "鬥嘴：誰的冷氣比較乖", "text": "正常旁白"},
                    {"headline": "正常", "text": "說個冷笑話"}],
          "shorts_lines": [{"text": "鉤子在這"}],
          "thumbnail_lines": ["假冒台電"]}
    hits = find_internal_terms_in_episode(ep)
    fields = {h[0] for h in hits}
    assert fields == {"lines[0].headline", "lines[1].text",
                      "shorts_lines[0].text"}
    clean = {"title": "我差點點下去", "lines": [
        {"headline": "我家電表不催繳", "text": "我家電表最有禮貌"}],
        "shorts_lines": [{"text": "認明111"}]}
    assert find_internal_terms_in_episode(clean) == []
