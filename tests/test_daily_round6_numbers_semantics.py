"""Daily 修正第六輪項目 3：+52.65% 系統性語意錯誤（run 49131675876 驗收項目 10）。

驗收證據（VERDICT.md）：+52.65% 的正確語意是「近30日現貨成交量激增 52.65%」
（transcript seg2 原文），同期價格下跌 27.20%；但它在 4 處被寫成 BTC 漲幅：
說明欄數據塊「BTC 現價：$47,758（24H +52.65%）」、首評論「今天 BTC 強勢上漲
（+52.65%）」、縮圖底部條「24H +52.65%」、Hook 卡「BTC $47,758 (+52.65%)」。
根因：script_market_numbers 只抽裸數字不看語意，四處模板一律當成 24H 漲幅；
同一「24H +52.65%」字串被數據塊、縮圖共用。

修復：數字進模板前帶語意標籤（TaggedPercent：price_change_24h／
spot_volume_change／unknown），按語意選模板；語意不明的數字不得預設為漲幅。
四處產線入口（說明欄／首評論／縮圖／Hook 卡）共用同一組帶標籤數字。

執行：PYTHONPATH=. /home/hatch/.venv-test/bin/pytest tests/test_daily_round6_numbers_semantics.py -q
"""
import json
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import build_and_upload  # noqa: E402
import youtube_uploader  # noqa: E402
from media.main_renderer import (  # noqa: E402
    build_daily_description,
    build_hook_stat_line,
    script_market_numbers,
    script_market_numbers_tagged,
)
from media.thumbnails import build_daily_thumb_bottom_stats  # noqa: E402
from scripts.formatting import (  # noqa: E402
    PCT_KIND_PRICE_CHANGE_24H,
    PCT_KIND_SPOT_VOLUME_CHANGE,
    PCT_KIND_UNKNOWN,
    TaggedPercent,
    normalize_pct_arg,
)

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

# run 49131675876 同一集的劇本數字（transcript seg2 原文，逐字）：
# 現價 47,758、近30日現貨成交量 +52.65%、同期價格下跌 27.20%、恐貪 7。
SEG2 = (
    "這走勢比台灣夏天的午後雷陣雨還突然，本喵先幫大家撐傘。大家要看清楚，"
    "比特幣現貨價格在 47,758 美元震盪，近 30 日現貨成交量激增 52.65%，"
    "但對應的價格卻下跌了 27.20%。這叫「放量下跌」，數據只能證明參與者增加了，"
    "但完全不代表買盤已經進場築底，這波成交量可能只是急於離場的拋壓。"
)


def _make_volume_sdata():
    return {
        "video_title": "當前極度恐慌情緒（FNG=7）與近30日現貨成交量激增 52.65% 並存｜幣看深潛",
        "visual_slides": [
            {"title": "極度恐慌指數7下的放量換手謎團", "body": SEG2},
        ],
        "full_script": (
            "女：比特幣現貨價格在 47,758 美元震盪，近 30 日現貨成交量激增 52.65%，"
            "但對應的價格卻下跌了 27.20%。\n"
            "男：恐懼貪婪指數今天只有7，都是極度恐懼。"
        ),
    }


def _make_price_sdata():
    """上輪正確案例：+2.82% 本身就是 24H 價格漲幅（run 49108840641 劇本）。"""
    return {
        "yt_title": "比特幣ETF終結六週流出！47,795美元反彈，Ledger漏洞快搬幣｜幣看深潛",
        "full_script": (
            "比特幣站回47,795美元，24小時漲2.82%，一週漲了大約13.6%。"
            "恐懼貪婪指數今天只有7，都是極度恐懼。"
            "以太幣現價1,463美元，24小時漲1.84%。"
        ),
        "visual_slides": [{"title": "比特幣站回47,795美元", "body": "比特幣站回47,795美元。"}],
    }


def _four_outputs(sdata):
    """走四處模板的真實生產路徑：一次抽取，共用同一組帶標籤數字。"""
    price, tagged, fng = script_market_numbers_tagged(sdata)
    desc = build_daily_description(
        today_str="2026年12月14日", slide_count=12,
        chapter_lines="00:00 主題動畫片頭",
        price_value=price, pct_value=tagged, fng_num=fng,
    )
    desc_line = [ln for ln in desc.splitlines() if ln.startswith("BTC 現價")][0]
    comment = build_and_upload.build_daily_first_comment(sdata, {}, False)
    pct_text = tagged.display_text() if tagged is not None else "資料未取得"
    stats = build_daily_thumb_bottom_stats("$47,758" if price == 47758.0 else "$47,795",
                                           pct_text, fng)
    thumb_line = " | ".join(s[0] for s in stats)
    hook = build_hook_stat_line(
        "$47,758" if price == 47758.0 else "$47,795", tagged, fng
    )
    return {
        "price": price, "tagged": tagged, "fng": fng,
        "說明欄": desc_line, "首評論": comment, "縮圖": thumb_line, "Hook": hook,
    }


# ── 1. 抽取：52.65% 必須帶成交量標籤，不得再被當成漲幅 ─────────────

def test_volume_number_is_tagged_spot_volume_not_price_change():
    price, tagged, fng = script_market_numbers_tagged(_make_volume_sdata())
    assert price == 47758.0
    assert tagged is not None
    assert tagged.value == 52.65
    assert tagged.kind == PCT_KIND_SPOT_VOLUME_CHANGE, f"52.65% 應標成交量增幅，得到 {tagged}"
    assert tagged.label == "近30日現貨成交量", f"口徑應為近30日現貨成交量，得到 {tagged.label!r}"
    assert tagged.display_text() == "近30日現貨成交量 +52.65%"
    assert fng == 7


def test_compat_api_never_returns_volume_number_as_price_change():
    """舊 3-tuple 介面：成交量增幅回 None，不再讓舊呼叫端拿到 52.65 當漲幅。"""
    price, pct, fng = script_market_numbers(_make_volume_sdata())
    assert price == 47758.0
    assert pct is None, f"舊介面不得再把成交量增幅當漲幅回傳：{pct}"
    assert fng == 7


def test_price_number_still_tagged_price_change():
    """正向對照：+2.82% 本身就是 24H 漲幅，標籤與舊行為一致。"""
    price, tagged, fng = script_market_numbers_tagged(_make_price_sdata())
    assert price == 47795.0
    assert tagged is not None
    assert tagged.value == 2.82
    assert tagged.kind == PCT_KIND_PRICE_CHANGE_24H
    assert tagged.label == "24H"
    assert tagged.display_text() == "24H +2.82%"
    assert fng == 7
    # 舊介面在正確案例下行為不變。
    _, pct, _ = script_market_numbers(_make_price_sdata())
    assert pct == 2.82


def test_real_cache_still_extracts_parenthetical_price_change():
    """真實 cache_last_script.json：抽出的漲跌必須標記為 24H 價格漲跌，
    且現價／漲幅都實際出現在劇本中。cache 每集更新，不得硬編碼某一集
    的舊值（舊版寫死 47795/+2.82%，cache 換集即誤報）；括號語意的
    精確案例由上方合成劇本測試覆蓋。"""
    with open(os.path.join(REPO_ROOT, "cache_last_script.json"), encoding="utf-8") as handle:
        sdata = json.load(handle)
    price, tagged, fng = script_market_numbers_tagged(sdata)
    numbers = {
        float(token.replace(",", ""))
        for token in re.findall(r"\d[\d,]*(?:\.\d+)?", json.dumps(sdata, ensure_ascii=False))
    }
    assert price is not None and price in numbers, f"現價 {price} 不在劇本中"
    assert tagged is not None and abs(tagged.value) in numbers
    assert tagged.kind == PCT_KIND_PRICE_CHANGE_24H


def test_unknown_semantics_number_is_not_defaulted_to_price_change():
    """語意不明的 %（無成交量／漲跌／括號線索）不得預設為漲幅：抽取回 None，
    說明欄只寫現價、首評論大聲失敗（不拿它湊漲幅）。"""
    sdata = {
        "visual_slides": [
            {"title": "市場平靜", "body": "比特幣現價47,758美元，市場佔比53.28%。恐懼貪婪指數7。"},
        ],
        "full_script": "",
    }
    price, tagged, fng = script_market_numbers_tagged(sdata)
    assert price == 47758.0
    assert tagged is None, f"語意不明的 53.28% 不得被取用：{tagged}"
    assert fng == 7
    _, pct, _ = script_market_numbers(sdata)
    assert pct is None
    desc = build_daily_description(
        today_str="2026年12月14日", slide_count=12,
        chapter_lines="00:00 主題動畫片頭",
        price_value=price, pct_value=tagged, fng_num=fng,
    )
    desc_line = [ln for ln in desc.splitlines() if ln.startswith("BTC 現價")][0]
    assert desc_line == "BTC 現價：$47,758 • 恐懼貪婪指數 7"
    assert "24H" not in desc_line
    assert "53.28" not in desc
    with pytest.raises(RuntimeError):
        build_and_upload.build_daily_first_comment(sdata, {}, False)


# ── 2. 四處輸出一致：同一數字、同一語意 ───────────────────────────

def test_four_outputs_agree_on_volume_semantics():
    out = _four_outputs(_make_volume_sdata())
    for name in ("說明欄", "首評論", "縮圖", "Hook"):
        text = out[name]
        assert "24H +52.65%" not in text, f"{name} 仍把成交量寫成 24H 漲幅：{text!r}"
        assert "（+52.65%）" not in text, f"{name} 仍把成交量寫進價格括號：{text!r}"
        assert "近30日現貨成交量 +52.65%" in text, f"{name} 未以正確語意標示：{text!r}"
    assert "強勢上漲" not in out["首評論"], "首評論不得對下跌行情說強勢上漲"
    assert "明顯回落" not in out["首評論"]
    assert "橫盤震盪" not in out["首評論"]


def test_description_data_block_volume_label():
    out = _four_outputs(_make_volume_sdata())
    assert out["說明欄"] == "BTC 現價：$47,758 • 近30日現貨成交量 +52.65% • 恐懼貪婪指數 7"


def test_first_comment_volume_sentence_is_neutral():
    """首評論走 build_daily_first_comment 真實路徑：中性陳述成交量，
    不斷言漲跌；show_dca 分支同樣不得出現方向詞。"""
    out = _four_outputs(_make_volume_sdata())
    assert out["首評論"].startswith("🐾 今天 BTC 站在 $47,758，近30日現貨成交量 +52.65%，恐慌貪婪指數 7！")
    dca_comment = build_and_upload.build_daily_first_comment(
        _make_volume_sdata(), {}, True
    )
    assert "$47,758" in dca_comment
    assert "強勢上漲" not in dca_comment
    assert "52.65%" not in dca_comment  # DCA 分支只寫現價，不寫漲跌數字


def test_thumbnail_bottom_bar_volume_label():
    out = _four_outputs(_make_volume_sdata())
    assert out["縮圖"] == "BTC $47,758 | 近30日現貨成交量 +52.65% | 恐慌貪婪 7"


def test_hook_stat_line_volume_label():
    out = _four_outputs(_make_volume_sdata())
    assert out["Hook"] == "BTC $47,758・近30日現貨成交量 +52.65%・恐慌貪婪 7"


def test_four_outputs_agree_on_price_change():
    """正向對照：+2.82% 案例四處仍寫 24H 漲幅，且首評論方向正確。"""
    out = _four_outputs(_make_price_sdata())
    assert out["說明欄"] == "BTC 現價：$47,795（24H +2.82%） • 恐懼貪婪指數 7"
    assert "強勢上漲（+2.82%）" in out["首評論"]
    assert out["縮圖"] == "BTC $47,795 | 24H +2.82% | 恐慌貪婪 7"
    assert out["Hook"] == "BTC $47,795（+2.82%）・恐慌貪婪 7"


def test_first_comment_direction_comes_from_price_not_volume():
    """方向詞只從價格漲跌數推導：24小時跌 2.82% → 明顯回落；
    直接傳成交量標籤 → 絕不出現方向詞。"""
    down = youtube_uploader._build_engagement_comment(47758.0, -2.82, 7, False)
    assert "明顯回落（-2.82%）" in down
    volume = TaggedPercent(52.65, PCT_KIND_SPOT_VOLUME_CHANGE, "近30日現貨成交量")
    comment = youtube_uploader._build_engagement_comment(47758.0, volume, 7, False)
    assert "強勢上漲" not in comment
    assert "明顯回落" not in comment
    assert "近30日現貨成交量 +52.65%" in comment
    # 裸 float 保持舊約定（24H 漲跌），舊呼叫端行為不變。
    legacy = youtube_uploader._build_engagement_comment(47795.0, 2.82, 7, False)
    assert "強勢上漲（+2.82%）" in legacy


# ── 3. 模板入口歸一化：裸 float 不再是生產路徑 ────────────────────

def test_normalize_pct_arg_maps_unknown_to_none():
    assert normalize_pct_arg(None) is None
    assert normalize_pct_arg(2.82) == TaggedPercent(2.82, PCT_KIND_PRICE_CHANGE_24H, "24H")
    unknown = TaggedPercent(53.28, PCT_KIND_UNKNOWN, "")
    assert normalize_pct_arg(unknown) is None
    assert unknown.display_text() == ""


def test_production_paths_all_use_tagged_extraction():
    """結構性防線：產線（main_renderer Hook／說明欄、build_and_upload 首評論）
    不再呼叫只回裸數字的舊抽取；舊介面只剩它自己的定義。"""
    renderer = open(os.path.join(REPO_ROOT, "media", "main_renderer.py"), encoding="utf-8").read()
    uploader = open(os.path.join(REPO_ROOT, "build_and_upload.py"), encoding="utf-8").read()
    bare_renderer = len(re.findall(r"script_market_numbers\(", renderer))
    tagged_renderer = len(re.findall(r"script_market_numbers_tagged\(", renderer))
    bare_uploader = len(re.findall(r"script_market_numbers\(", uploader))
    tagged_uploader = len(re.findall(r"script_market_numbers_tagged\(", uploader))
    assert bare_renderer == 1, f"main_renderer 只應剩舊介面定義本身，裸呼叫 {bare_renderer} 次"
    assert tagged_renderer >= 3, f"main_renderer 應至少 3 處用 tagged（定義＋Hook＋說明欄），只有 {tagged_renderer}"
    assert bare_uploader == 0, f"build_and_upload 不得再呼叫裸抽取，裸呼叫 {bare_uploader} 次"
    assert "from media.main_renderer import script_market_numbers_tagged" in uploader
    assert tagged_uploader >= 1, f"build_and_upload 應至少 1 處呼叫 tagged（首評論），只有 {tagged_uploader}"


def test_thumbnail_legacy_string_call_still_renders_24h():
    """舊呼叫端相容：傳裸字串 "+2.82%" 時仍寫 24H（舊測試依賴此行為）；
    傳已帶口徑的字串時按口徑寫，不再加 24H。"""
    stats = build_daily_thumb_bottom_stats("$47,795", "+2.82%", 7)
    assert stats[1][0] == "24H +2.82%"
    stats = build_daily_thumb_bottom_stats("$47,758", "近30日現貨成交量 +52.65%", 7)
    assert stats[1][0] == "近30日現貨成交量 +52.65%"
    assert len(stats) == 3
    stats = build_daily_thumb_bottom_stats("$47,758", "資料未取得", 7)
    assert stats[1][0] == "24H 資料未取得"
