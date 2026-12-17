"""2026-12-18 日報自檢缺陷回歸測試。"""
from media.scene_engine.library import Library, LibraryItem
from media.scene_engine.planner import (
    _chart_spec, _institution_ok, plan_episode, presentation_spec_for_scene)
from media.scene_engine.numbers import extract_numbers


def _item(id_, entities, keywords, categories):
    return LibraryItem(id=id_, type="photo", file=f"{id_}.jpg",
                       entities=entities, keywords=keywords,
                       categories=categories)


def test_amount_labels_no_placeholder_numbering():
    text = "以太幣市值1,827億美元，泰達幣市值1,716億美元。"
    spec = _chart_spec(extract_numbers(text), {"text": text})
    labels = [s["label"] for s in spec["series"]]
    assert not any("（" in x for x in labels), labels
    assert len(labels) == len(set(labels))


def test_text_card_labels_no_placeholder():
    scene = {"scene_type": "bignum", "slide_title": "歐洲央行升息至2.75%",
             "text": "歐洲央行今年第三次升息，明年通膨預估上調，"
                     "拉加德不預先承諾利率路徑，市場重新定價。",
             "numbers": [], "bignum_spec": {}, "_segment": {}}
    spec = presentation_spec_for_scene(scene)
    labels = [s["label"] for s in spec["series"]]
    assert not any(x.startswith("重點 ") for x in labels), labels


def test_institution_guard_blocks_wrong_central_bank():
    fed = _item("jerome_powell", ["鮑爾", "聯準會"], ["聯準會", "主席"],
                ["central_bank", "person"])
    ecb = _item("european_central_bank", ["歐洲央行"], ["歐洲央行", "ECB"],
                ["central_bank"])
    taipei = _item("taipei_101_skyline", ["台北101"], ["台北101", "台股"],
                   ["asia_market"])
    assert not _institution_ok(fed, "歐洲央行升息至2.75%")
    assert _institution_ok(ecb, "歐洲央行升息至2.75%")
    assert not _institution_ok(taipei, "今天的主角是日本央行")
    assert not _institution_ok(fed, "英國央行維持利率4%不變")


def test_plan_ecb_scene_not_fed_asset():
    lib = Library(items=[
        _item("jerome_powell", ["鮑爾", "聯準會"],
              ["聯準會", "央行", "利率", "升息"], ["central_bank", "person"]),
        _item("european_central_bank", ["歐洲央行"],
              ["歐洲央行", "ECB", "歐元"], ["central_bank"]),
        _item("ticker_board", [], ["行情看板", "盤面"], ["market_price"]),
    ])
    segments = [{"text": "歐洲央行升息至2.75%，今年第三次升息。",
                 "slide": 9, "slide_title": "歐洲央行升息至2.75%",
                 "duration_sec": 8.0, "speaker": "F"}]
    plan = plan_episode(segments, lib)
    assert plan["scenes"][0]["asset_id"] != "jerome_powell"
