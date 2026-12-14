"""Mo 2026-12-14 16:03–16:05 回歸測試：標題框零截斷、聚焦只用圖表。"""
from media.scene_engine.compose import (
    _measure, emphasis_schedule, layout_text_band, wrap_text,
)

SCREENSHOT_TITLES = [
    "塞勒帳面虧損約240億美元",
    "比特幣47,995美元，槓桿洗掉一百億美元",
    "第四季多單爆倉逾一百億美元",
]


def test_screenshot_titles_never_truncate_at_any_width():
    for title in SCREENSHOT_TITLES:
        for width in (980, 840, 760, 680, 600, 520, 440):
            layout = layout_text_band(
                "市場焦點", title,
                ["持有85.3萬枚比特幣", "帳面虧損約240億美元"], width)
            for line in layout["title_lines"]:
                assert _measure(line, layout["title_size"]) <= \
                    layout["inner_width"] + 1, (title, width, line)
            # 換行後拼回原文（除空白），沒有字被切掉
            assert "".join(layout["title_lines"]).replace(" ", "") == \
                title.replace(" ", "")
            for size, wrapped in layout["lines"]:
                for line in wrapped:
                    assert _measure(line, size, bold=False) <= \
                        layout["inner_width"] + 1


def test_long_number_line_wraps_instead_of_cutting():
    layout = layout_text_band(
        "資金流向", "ETF連續六週流出後轉為淨流入",
        ["單日淨流入12.4億美元，創下近三個月以來最大單日流入紀錄"], 520)
    size, wrapped = layout["lines"][0]
    assert len(wrapped) >= 2
    assert all(_measure(w, size, bold=False) <= layout["inner_width"] + 1
               for w in wrapped)


def test_wrap_keeps_numbers_intact():
    wrapped = wrap_text("比特幣47,995美元，槓桿洗掉一百億美元", 44, 352)
    assert any("47,995" in line for line in wrapped)


def test_focus_emphasis_only_for_charts():
    for kind in ("video", "photo"):
        events, _ = emphasis_schedule(
            {"scene_type": kind, "duration_sec": 12}, ["數字行"])
        assert all(e["kind"] != "focus" for e in events), kind
    for kind in ("chart", "bignum"):
        events, _ = emphasis_schedule(
            {"scene_type": kind, "duration_sec": 12}, [])
        assert any(e["kind"] == "focus" for e in events), kind
