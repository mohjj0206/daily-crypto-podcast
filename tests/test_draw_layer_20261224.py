"""繪製層合理性回歸（Mo 2026-12-24 preview 逐幀缺陷）。

閘門查 plan 理由 0、畫面仍不合格：overlay/繪製路徑繞過
sanitize。本批把守門搬進繪製層，逐項回歸。
"""
from PIL import Image

from media.rationality_gate import flow_sign, sanitize_series
from media.scene_engine.numbers import extract_numbers
from media.v2_overlay import apply_v2_overlay_image, merged_scene_rows


def _scene(**kw):
    base = {"slide_title": "最大痛點不是目標價", "speaker": "male",
            "text": "比特幣現在47,120美元，離60,000美元還差約27%。"}
    base.update(kw)
    return base


def test_derived_percent_empty_label_not_bar():
    rows = [
        {"label": "比特幣價格", "value": 47120, "display": "47,120 美元"},
        {"label": "比特幣價格", "value": 60000, "display": "60,000 美元"},
        {"label": "", "value": 27, "display": "+27%",
         "kind": "percent_change", "unit": "%"}]
    out = sanitize_series(rows)
    assert len(out) == 2
    assert all(r["value"] != 27 for r in out)


def test_same_value_same_display_deduped():
    rows = [{"label": "", "value": 12100000000, "display": "121 億美元"},
            {"label": "", "value": 12100000000, "display": "121 億美元"}]
    assert len(sanitize_series(rows)) == 1


def test_merged_rows_disambiguates_price_labels():
    scene = _scene(numbers=[
        {"context_zh": "比特幣價格", "value": 47120,
         "label_zh": "47,120 美元"},
        {"context_zh": "比特幣價格", "value": 60000,
         "label_zh": "60,000 美元"},
        {"context_zh": "", "value": 27, "label_zh": "+27%",
         "kind": "percent_change", "unit": "%"}])
    rows = merged_scene_rows(scene)
    assert [r["label"] for r in rows] == ["現價", "最大痛點"]


def test_flow_sign_outflow_negative():
    assert flow_sign({"label": "BitwiseETF流出"}) == -1
    assert flow_sign({"label": "貝萊德ETF流入"}) == 1
    assert flow_sign({"label": "比特幣價格"}) == 0


def test_wordboundary_single_char_no_bar():
    img = Image.new("RGB", (1920, 1080), (200, 200, 200))
    scene = _scene(slide_title="BTC 47,120，ETH 1,516",
                   text="汪，這叫聖誕行情先試水溫。", numbers=[])
    out = apply_v2_overlay_image(img, "v2_wordboundary_highlight", scene)
    assert list(out.getdata()) == list(img.getdata())


def test_expectation_flip_no_empty_vs_boxes():
    img = Image.new("RGB", (1920, 1080), (200, 200, 200))
    scene = _scene(slide_title="核心通膨3.4%",
                   text="第三季國內生產總值年化成長4.3%。",
                   numbers=[{"context_zh": "", "value": 4.3,
                             "label_zh": "+4.3%",
                             "kind": "percent_change", "unit": "%"}])
    out = apply_v2_overlay_image(img, "v2_expectation_flip", scene)
    # 只有一列查證值：不畫 VS 空框，畫面只剩標籤條或原圖
    changed = sum(1 for a, b in zip(img.getdata(), out.getdata())
                  if a != b)
    assert changed < 1920 * 1080 * 0.08


def test_evidence_board_compact_below_title():
    img = Image.new("RGB", (1920, 1080), (200, 200, 200))
    scene = _scene(slide_title="121億選擇權聖誕到期",
                   text="121億美元選擇權到期，比特幣47,120美元。",
                   numbers=[
                       {"context_zh": "", "value": 12100000000,
                        "label_zh": "121 億美元"},
                       {"context_zh": "比特幣價格", "value": 47120,
                        "label_zh": "47,120 美元"}])
    out = apply_v2_overlay_image(img, "v2_evidence_board", scene)
    # 標題帶（上 30%）不得被證據板覆蓋
    top_before = img.crop((0, 0, 1920, 324))
    top_after = out.crop((0, 0, 1920, 324))
    assert list(top_before.getdata()) == list(top_after.getdata())


def test_amount_context_after_action_labels():
    nums = extract_numbers(
        "但同一週它賣股票募了約6.295億美元，其中3.283億美元"
        "拿去買回自家優先股，真正買比特幣的只占約一成。")
    contexts = [n.context_zh for n in nums]
    assert "募資" in contexts
    assert "買回優先股" in contexts
