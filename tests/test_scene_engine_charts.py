"""scene_engine.charts：產圖存在、尺寸正確、淺底（平均 luma>150）、
字幕保留區乾淨、強調幀序列。"""
from pathlib import Path

from PIL import Image

from media.scene_engine.charts import (
    HEIGHT, SUBTITLE_ZONE_TOP, WIDTH, render_bignum, render_chart,
    render_chart_frames,
)

SPECS = {
    "bar_compare": {
        "chart_type": "bar_compare", "title_zh": "24 小時漲跌幅比較",
        "series": [
            {"label": "比特幣", "value": 0.39, "display": "+0.39%",
             "highlight": True},
            {"label": "以太幣", "value": 0.98, "display": "+0.98%",
             "highlight": False},
            {"label": "Solana", "value": -0.51, "display": "-0.51%",
             "highlight": False},
        ],
        "source_note": "數字取自本集旁白"},
    "price_change": {
        "chart_type": "price_change", "title_zh": "24 小時價格與漲跌",
        "series": [
            {"label": "比特幣", "value": 47995, "display": "47,995 美元",
             "pct": 0.39, "pct_display": "+0.39%", "highlight": True},
            {"label": "以太幣", "value": 1478, "display": "1,478 美元",
             "pct": 0.98, "pct_display": "+0.98%", "highlight": False},
        ],
        "source_note": "數字取自本集旁白"},
    "index_gauge": {
        "chart_type": "index_gauge", "title_zh": "恐懼貪婪指數",
        "series": [{"label": "恐懼貪婪指數", "value": 7,
                    "display": "恐懼貪婪指數 7", "highlight": True}],
        "source_note": "數字取自本集旁白"},
    "amount_compare": {
        "chart_type": "amount_compare", "title_zh": "金額對比",
        "series": [
            {"label": "淨流入", "value": 5.709e8, "display": "5.709 億美元",
             "highlight": True},
            {"label": "爆倉", "value": 4.11e7, "display": "4,110 萬美元",
             "highlight": False},
        ],
        "source_note": "數字取自本集旁白"},
}


def _mean_luma(img: Image.Image) -> float:
    gray = img.convert("L")
    pixels = list(gray.getdata())
    return sum(pixels) / len(pixels)


def test_render_each_chart_type_light_background(tmp_path):
    for name, spec in SPECS.items():
        out = Path(render_chart(spec, tmp_path / f"{name}.png"))
        assert out.exists() and out.stat().st_size > 0
        img = Image.open(out)
        assert img.size == (WIDTH, HEIGHT)
        assert _mean_luma(img) > 150, name


def test_subtitle_zone_is_clean(tmp_path):
    out = render_chart(SPECS["bar_compare"], tmp_path / "bar.png")
    img = Image.open(out).convert("L")
    zone = img.crop((0, SUBTITLE_ZONE_TOP + 4, WIDTH, HEIGHT))
    pixels = list(zone.getdata())
    # 字幕保留區應幾乎全為淺底（無標籤文字）
    assert sum(pixels) / len(pixels) > 230


def test_render_bignum(tmp_path):
    out = Path(render_bignum(
        {"title_zh": "機構買入", "display": "超過 100 億美元",
         "sub_zh": "本週", "source_note": "數字取自本集旁白"},
        tmp_path / "bignum.png"))
    img = Image.open(out)
    assert img.size == (WIDTH, HEIGHT)
    assert _mean_luma(img) > 150


def test_render_chart_frames(tmp_path):
    manifest = render_chart_frames(SPECS["index_gauge"], tmp_path / "frames",
                                   emphasis_at_sec=0.5, fps=12)
    frames = manifest["frames"]
    assert len(frames) >= 10
    assert manifest["ramp_sec"] <= 2.0
    assert (tmp_path / "frames" / "frames.json").exists()
    first = Image.open(frames[0])
    last = Image.open(frames[-1])
    assert first.size == last.size == (WIDTH, HEIGHT)
    # 強調前後畫面應不同（指針掃入）
    assert list(first.convert("L").getdata()) != list(last.convert("L").getdata())
