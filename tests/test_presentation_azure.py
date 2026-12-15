import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from media.scene_engine import presentation as P
from media import azure_budget as A

def test_rotation_avoids_recent_and_same_episode():
    spec = {"chart_type": "amount_compare", "series": [
        {"label": "淨流入", "value": 5.71, "display": "5.71億"},
        {"label": "前週", "value": -2.1, "display": "-2.1億"}]}
    hist = [{"date": "2026-12-14", "combos": ["bar_compare/full"]},
            {"date": "2026-12-13", "combos": ["bar_compare/full"]}]
    first = P.choose_presentation(spec, hist)
    assert first["combo"] != "bar_compare/full", first
    second = P.choose_presentation(spec, hist, [first["combo"]])
    assert second["chart_type"] != first["chart_type"], (first, second)
    # 決定性：同輸入同輸出
    assert P.choose_presentation(spec, hist) == first

def test_classify():
    assert P.classify_data({"chart_type": "index_gauge", "series": []}) == "index"
    assert P.classify_data({"series": [{"value": 60}, {"value": 40}]}) == "share"
    assert P.classify_data({"events": [1, 2]}) == "events"

def test_safe_area():
    assert P.check_safe_area([[150, 90, 1770, 800]])["ok"]
    assert not P.check_safe_area([[80, 64, 1840, 900]])["ok"]  # 舊貼邊版式
    # zoom 1.10 裁切量 < SAFE 內縮量
    assert (1 - 1 / P.MAX_ZOOM) / 2 * 1920 < P.SAFE_RECT[0]
    assert (1 - 1 / P.MAX_ZOOM) / 2 * 1080 < P.SAFE_RECT[1]

def test_render_all_types_in_safe_canvas():
    specs = {
        "line_trend": {"title_zh": "走勢", "series": [
            {"label": str(i), "value": i * 10, "display": str(i * 10),
             "time_label": f"週{i}"} for i in range(1, 6)]},
        "column_compare": {"title_zh": "比較", "series": [
            {"label": "BTC", "value": -1.62, "display": "-1.62%"},
            {"label": "ETH", "value": -0.87, "display": "-0.87%"}]},
        "share_bar": {"title_zh": "佔比", "series": [
            {"label": "USDT", "value": 62, "display": "62%"},
            {"label": "USDC", "value": 38, "display": "38%"}]},
        "ranking_list": {"title_zh": "排行", "series": [
            {"label": "A", "value": 9, "display": "9"},
            {"label": "B", "value": 5, "display": "5"}]},
        "timeline_events": {"title_zh": "事件", "events": [
            {"time_label": "週一", "display": "事件一"},
            {"time_label": "週三", "display": "事件二", "highlight": True}]},
        "bignum_cards": {"title_zh": "對比", "series": [
            {"label": "價格", "value": 46930, "display": "46,930",
             "highlight": True},
            {"label": "流入", "value": 5.71, "display": "5.71億"}]},
    }
    for ct, spec in specs.items():
        img = P.render_presentation(
            spec, {"chart_type": ct, "layout": "full"}, emphasis=1.0)
        assert img.size == (1920, 1080), ct

def test_azure_discipline_no_calls():
    assert A.decide_engine(test_mode=True)["engine"] == "google"
    assert A.decide_engine(test_mode=True, dispatch_azure=True)["engine"] == "azure"
    assert A.decide_engine(test_mode=False)["engine"] == "azure"
    assert A.decide_engine(test_mode=False, cache_hit=True)["engine"] == "cache"
    assert A.decide_engine(test_mode=False, monthly_used=480_000)["engine"] == "google"
    assert A.decide_engine(test_mode=False, monthly_used=410_000)["warn"]
    k1 = A.segment_cache_key("同一句", "HsiaoChen", 22)
    assert k1 == A.segment_cache_key("同一句", "HsiaoChen", 22)
    assert k1 != A.segment_cache_key("改過的句", "HsiaoChen", 22)
    rp = A.RetryPolicy()
    assert not rp.record_failure("429")
    assert rp.record_failure("429") and not rp.azure_allowed

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn(); print("PASS", name)

def test_new_formats_render_and_rotate():
    # 新增格式（Mo 2026-12-15 00:16/00:17）：全部 PIL 程式繪製，
    # GitHub runner 可重現；先驗證繪製正確才入輪替清單。
    series3 = [{"label": "BTC", "value": -1.62, "display": "-1.62%",
                "highlight": True},
               {"label": "ETH", "value": -0.87, "display": "-0.87%"},
               {"label": "SOL", "value": 2.4, "display": "+2.4%"}]
    specs = {
        "heatmap_tiles": {"title_zh": "板塊漲跌", "series": series3},
        "vs_cards": {"title_zh": "雙幣對比", "series": [
            {"label": "比特幣", "value": 46930, "display": "46,930美元",
             "pct": -1.62, "pct_display": "-1.62%"},
            {"label": "以太幣", "value": 1472, "display": "1,472美元",
             "pct": -0.87, "pct_display": "-0.87%"}]},
        "progress_ring": {"title_zh": "佔比", "series": [
            {"label": "USDT 佔比", "value": 62, "display": "62%",
             "highlight": True},
            {"label": "USDC", "value": 38, "display": "38%"}]},
        "milestone_steps": {"title_zh": "里程碑", "series": [
            {"label": f"週{i}", "value": i * 10, "display": str(i * 10),
             "time_label": f"週{i}"} for i in range(1, 6)]},
        "flow_arrows": {"title_zh": "資金流向", "series": [
            {"label": "ETF 淨流入", "value": 5.71, "display": "5.71億",
             "highlight": True},
            {"label": "交易所流出", "value": -2.1, "display": "-2.1億"}]},
        "mini_bars_array": {"title_zh": "多期比較", "series": [
            {"label": f"週{i}", "value": i * 7, "display": str(i * 7),
             "time_label": f"週{i}"} for i in range(1, 7)]},
        "news_card": {"title_zh": "事件", "events": [
            {"time_label": "週一", "display": "ETF 轉正",
             "text": "結束連續流出", "highlight": True},
            {"time_label": "週三", "display": "CFTC 截止"}]},
        "gauge_arc": {"title_zh": "恐懼貪婪", "series": [
            {"label": "恐懼貪婪指數", "value": 7, "display": "7",
             "highlight": True}]},
    }
    for ct, spec in specs.items():
        for emph in (0.0, 0.5, 1.0):
            img = P.render_presentation(
                spec, {"chart_type": ct, "layout": "full"}, emphasis=emph)
            assert img.size == (1920, 1080), (ct, emph)
    # price_change 左圖右列真正分欄可繪製
    img = P.render_presentation(
        {"title_zh": "價格", "series": [
            {"label": "比特幣", "value": 46930, "display": "46,930美元",
             "pct": -1.62, "pct_display": "-1.62%", "highlight": True},
            {"label": "以太幣", "value": 1472, "display": "1,472美元",
             "pct": -0.87, "pct_display": "-0.87%"}]},
        {"chart_type": "price_change", "layout": "left_chart_right_list"},
        emphasis=1.0)
    assert img.size == (1920, 1080)
    # 輪替清單含新格式且不硬套（vs_cards 需恰 2 項、heatmap 需 >=3）
    all_types = {t for v in P.KIND_PRESENTATIONS.values() for t in v}
    assert {"heatmap_tiles", "vs_cards", "progress_ring",
            "milestone_steps", "flow_arrows", "mini_bars_array",
            "news_card", "gauge_arc"} <= all_types
    two = {"chart_type": "amount_compare", "series": series3[:2]}
    hist = [{"date": "2026-12-14", "combos": [
        "bar_compare/full", "column_compare/full", "ranking_list/full",
        "flow_arrows/full", "bignum_cards/full"]}]
    assert P.choose_presentation(two, hist)["chart_type"] != "heatmap_tiles"

def test_count_up_keeps_unit_and_preview_not_blank():
    assert P._count_up("70 億美元", 7e9, 0.5).endswith("億美元")
    assert "3,500,000,000" not in P._count_up("70 億美元", 7e9, 0.5)
    assert P._count_up("+49.3%", 49.3, 0.5).endswith("%")
    # 強調前幀（progress 下限）ranking 不空白：像素與背景不同
    spec = {"title_zh": "漲跌幅比較", "series": [
        {"label": "近30日", "value": -1.68, "display": "-1.68%",
         "highlight": True},
        {"label": "近7日", "value": 0.25, "display": "+0.25%"}]}
    img = P.render_presentation(
        spec, {"chart_type": "ranking_list", "layout": "full"},
        emphasis=0.3)
    colors = img.getcolors(maxcolors=100000)
    assert colors and len(colors) > 5


def test_animation_frames_at_full_fps_smooth(tmp_path):
    # Mo 2026-12-15：簡報動畫鈍鈍卡卡。根因是圖表動畫只產 12fps 幀
    # 再升頻到 30fps。預設必須與成片 30fps 一致，ramp 內幀數足夠，
    # 且相鄰幀變化連續（無跳格：最大幀差不超過平均幀差的 3 倍）。
    spec = {"chart_type": "amount_compare", "title_zh": "金額對比",
            "series": [{"label": "淨流入", "value": 5.71e8,
                        "display": "5.71億美元", "highlight": True},
                       {"label": "淨流出", "value": 2.0e8,
                        "display": "2億美元", "highlight": False}],
            "source_note": "測試"}
    manifest = P.render_presentation_frames(
        spec, {"chart_type": "bar_compare", "layout": "full"},
        tmp_path / "frames", emphasis_at_sec=0.5, ramp_sec=1.2)
    assert manifest["fps"] == 30
    # 0.5s 弱化 + 1.2s ramp，30fps 應有約 52 幀（12fps 只有約 21 幀）
    assert len(manifest["frames"]) >= 45
    from PIL import Image
    diffs = []
    prev = None
    for path in manifest["frames"]:
        im = Image.open(path).convert("L").resize((160, 90))
        px = list(im.getdata())
        if prev is not None:
            diffs.append(sum(abs(a - b) for a, b in zip(px, prev)) / len(px))
        prev = px
    moving = [d for d in diffs if d > 0.01]
    assert moving, "ramp 內應有連續變化"
    assert max(moving) <= 3.0 * (sum(moving) / len(moving)) + 0.5
