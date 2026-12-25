"""素材視覺多樣性（Mo 2026-12-25）。

證據：2026-12-25 日報 41 幕 25 幕素材含 bitcoin、19/20 幕同
標題 coins bitcoin magnifying glass。規則：同視覺主體 <=25%、
相鄰不重複主體、具體對象優先於泛 bitcoin、比特幣圓圖只准
旁白明確講比特幣本身且無更具體素材時用。
"""
import unittest

from media.asset_tags import enrich_record
from media.material_system import (
    bitcoin_coin_allowed, diversity_gate_reasons,
    preferred_subjects_for_narration, subject_cap,
    visual_subject_for_asset,
)
from media.scene_engine.library import Library, LibraryItem
from media.scene_engine.planner import plan_episode


def _item(item_id, title, keywords, categories=None, item_type="video"):
    return LibraryItem(
        id=item_id, type=item_type, file=f"{item_id}.mp4",
        title_zh=title, keywords=keywords,
        categories=categories or ["collected_library"])


def _coin(i):
    return _item(f"coin_{i}", "coins bitcoin magnifying glass",
                 ["比特幣", "硬幣", "bitcoin", "coins"],
                 ["collected_library", "bitcoin"])


# 具體對象素材：標題/關鍵字帶明確場景，不含比特幣圖案。
_DIVERSE = [
    ("wall street stock exchange building", ["華爾街", "ETF", "證交所"]),
    ("cryptocurrency exchange trading screen", ["交易所", "盤面", "交易螢幕"]),
    ("bitcoin mining farm asic miner", ["礦場", "礦機", "挖礦"]),
    ("container port cargo ship", ["港口", "貨船", "貿易"]),
    ("white house washington", ["白宮", "總統"]),
    ("federal reserve building", ["聯準會", "央行", "利率"]),
    ("cold wallet hardware wallet", ["冷錢包", "助記詞", "錢包"]),
    ("gold bar bullion vault", ["黃金", "金條", "金價"]),
    ("taipei 101 taiwan skyline", ["台北101", "台灣", "台股"]),
    ("data center server room", ["資料中心", "伺服器", "算力"]),
    ("ethereum network abstract", ["以太坊", "以太幣", "質押"]),
    ("city skyline financial district", ["城市", "金融區", "天際線"]),
]


def _diverse_library(n_coin=20, n_diverse=24):
    items = [_coin(i) for i in range(n_coin)]
    for i in range(n_diverse):
        title, keywords = _DIVERSE[i % len(_DIVERSE)]
        items.append(_item(f"diverse_{i}", f"{title} {i}", keywords))
    return Library(items=items)


def _seg(text):
    return {"speaker": "female", "text": text, "duration_sec": 10.0}


class TestVisualSubject(unittest.TestCase):
    def test_coin_title_classified_bitcoin_coin(self):
        asset = {"title": "coins bitcoin magnifying glass",
                 "keywords": ["bitcoin", "coins"]}
        self.assertEqual(visual_subject_for_asset(asset), "bitcoin_coin")

    def test_concrete_scene_beats_generic_bitcoin(self):
        self.assertEqual(visual_subject_for_asset(
            {"title": "bitcoin mining farm", "keywords": []}), "mining")
        self.assertEqual(visual_subject_for_asset(
            {"title": "wall street stock exchange", "keywords": []}),
            "wall_street")
        self.assertEqual(visual_subject_for_asset(
            {"title": "container port cargo ship", "keywords": []}),
            "port_trade")

    def test_enrich_record_declares_subject(self):
        rec = enrich_record({
            "asset_key": "x1", "title": "coins bitcoin magnifying glass",
            "tags": "bitcoin, coins", "search_query": "bitcoin coin"})
        self.assertEqual(rec["visual_subject"], "bitcoin_coin")
        self.assertIn("比特幣圓圖", rec["tags_zh"])


class TestConcreteObjectMapping(unittest.TestCase):
    def test_etf_prefers_wall_street_not_coin(self):
        subjects = preferred_subjects_for_narration(
            "比特幣ETF資金流入，機構買入比特幣")
        self.assertEqual(subjects[0], "wall_street")
        self.assertNotIn("bitcoin_coin", subjects)

    def test_mining_and_trade_mapping(self):
        self.assertEqual(
            preferred_subjects_for_narration("礦機算力創新高")[0],
            "mining")
        self.assertEqual(
            preferred_subjects_for_narration("貿易關稅衝擊港口出口")[0],
            "port_trade")

    def test_bitcoin_price_prefers_crypto_related_not_coin(self):
        # 比特幣相關素材可找加密貨幣相關圖，不一定要比特幣圖案。
        subjects = preferred_subjects_for_narration("比特幣價格守住支撐")
        self.assertIn("exchange_trading", subjects)
        self.assertNotIn("bitcoin_coin", subjects)

    def test_coin_only_for_bitcoin_itself(self):
        self.assertFalse(bitcoin_coin_allowed("ETF買入比特幣，比特幣價格上漲"))
        self.assertFalse(bitcoin_coin_allowed("機構增持比特幣"))
        self.assertTrue(bitcoin_coin_allowed(
            "比特幣本身總量2100萬，是中本聰的設計"))


class TestDiversityGate(unittest.TestCase):
    def test_cap_41_scenes(self):
        self.assertEqual(subject_cap(41), 10)  # 25/41=61% -> 上限 24%

    def test_over_cap_and_adjacent_flagged(self):
        reasons = diversity_gate_reasons(
            ["bitcoin_coin"] * 25 + ["other"] * 16)
        self.assertTrue(any("visual_subject_over_cap:bitcoin_coin:25/41"
                            in r for r in reasons))
        self.assertTrue(any("adjacent_repeat" in r for r in reasons))

    def test_diverse_passes(self):
        subjects = ["bitcoin_coin", "wall_street", "mining",
                    "port_trade"] * 5
        self.assertEqual(diversity_gate_reasons(subjects), [])


class TestPlannerDiversity(unittest.TestCase):
    def test_generic_bitcoin_keyword_alone_does_not_match_coin(self):
        library = Library(items=[_coin(0)])
        self.assertEqual(library.match("比特幣價格上漲，市場情緒謹慎"), [])

    def test_etf_scene_picks_wall_street_over_coin(self):
        library = _diverse_library()
        result = plan_episode(
            [_seg("比特幣ETF資金流入，華爾街機構買入比特幣")], library)
        scene = result["scenes"][0]
        self.assertNotEqual(
            visual_subject_for_asset(scene["asset"]), "bitcoin_coin")

    def test_simulation_coin_share_capped_no_adjacent_repeat(self):
        # 模擬 20 幕：每幕都提比特幣，但主題輪替具體對象；
        # 庫存一半是比特幣圓圖（舊邏輯會整段圓圖）。
        topics = [
            "比特幣ETF資金流入，華爾街機構進場",
            "礦機算力創新高，礦場擴產",
            "貿易關稅衝擊，港口出口放緩，比特幣受牽連",
            "聯準會利率決策，央行態度牽動比特幣",
            "冷錢包保管比特幣，助記詞不要外流",
            "比特幣價格守住支撐，交易所盤面回穩",
            "白宮政策表態，比特幣監管受關注",
            "黃金金價創新高，比特幣避險買盤跟上",
            "台股與台北市場連動，比特幣同步走強",
            "以太坊質押增加，比特幣龍頭地位不變",
        ]
        segments = [_seg(topics[i % len(topics)]) for i in range(20)]
        result = plan_episode(segments, _diverse_library())
        stats = result["stats"]
        self.assertLessEqual(stats["bitcoin_coin_share"], 0.25)
        self.assertLessEqual(stats["visual_subject_max_share"], 0.25)
        subjects = [visual_subject_for_asset(s["asset"])
                    for s in result["scenes"] if s.get("asset_id")]
        for prev, cur in zip(subjects, subjects[1:]):
            self.assertFalse(prev != "other" and prev == cur,
                             f"adjacent repeat {prev}")
        self.assertFalse(
            [v for v in result["violations"]
             if v.startswith("visual_subject")],
            result["violations"])


if __name__ == "__main__":
    unittest.main()
