"""Program-drawn explanatory charts shared by Daily, Mini Story and Book Deep Dive.

F2 (2026-12-12, run 48910323641 item 11): stock B-roll cannot illustrate a
formula, a bell curve or a holder split — the fifth round promised a bell
curve but no chart was ever generated, so the scene shipped a chart-paper
photo instead. These charts are drawn in code from the slide's own words
(the draft's ``chart_spec``), never a stock photo, and the scene uses the
chart as its primary visual (``visual_type=native``) instead of B-roll.

Design rules:
- No invented data. Every number/label comes from the slide's dialogue or
  ``lines`` via ``chart_spec``; the bell curve is the standard normal shape
  (a schematic of the Z-Score scale), not a plotted price series.
- Dark channel theme (bg #050914, gold #fbbf24, blue #38bdf8), 1920x1080,
  CJK via the same system font lookup as media_engine.get_system_font_path.
- ``resolve_native_chart(page, output_dir)`` is the single entry point:
  render (or reuse by content hash) the PNG, then attach ``chart`` /
  ``chart_path`` and set ``visual_type=native`` on the page dict so the
  Mini Story render loop skips B-roll for that scene.
"""
import hashlib
import json
import math
import os

from PIL import Image, ImageDraw, ImageFont

WIDTH = 1920
HEIGHT = 1080
BG_TOP = (38, 66, 108)
BG_BOTTOM = (24, 44, 74)
GOLD = (251, 191, 36)
BLUE = (56, 189, 248)
RED = (251, 113, 133)
GREEN = (74, 222, 128)
WHITE = (232, 238, 247)
MUTED = (169, 192, 221)
PANEL = (32, 58, 96)
PANEL_LINE = (148, 180, 220)

_FONT_PATHS = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    r"C:\Windows\Fonts\msjh.ttc",
    r"C:\Windows\Fonts\mingliu.ttc",
)

_FONT_CACHE = {}


def _font(size):
    if size not in _FONT_CACHE:
        path = next((p for p in _FONT_PATHS if os.path.isfile(p)), None)
        if path is None:
            raise RuntimeError("No supported CJK font found for native charts.")
        _FONT_CACHE[size] = ImageFont.truetype(path, size)
    return _FONT_CACHE[size]


def _canvas():
    image = Image.new("RGB", (WIDTH, HEIGHT), BG_BOTTOM)
    draw = ImageDraw.Draw(image, "RGBA")
    for y in range(HEIGHT):
        ratio = y / max(1, HEIGHT - 1)
        color = tuple(
            round(BG_TOP[i] + (BG_BOTTOM[i] - BG_TOP[i]) * ratio) for i in range(3)
        )
        draw.line([(0, y), (WIDTH, y)], fill=color)
    return image, draw


def _wrap(draw, text, font, max_width):
    """Greedy CJK wrap by measured width; returns a list of lines."""
    lines, current = [], ""
    for char in str(text or ""):
        trial = current + char
        if draw.textlength(trial, font=font) <= max_width or not current:
            current = trial
        else:
            lines.append(current)
            current = char
    if current:
        lines.append(current)
    return lines or [""]


def _text(draw, xy, text, font, fill=WHITE, anchor="la"):
    draw.text(xy, str(text or ""), font=font, fill=fill, anchor=anchor)


def _centered(draw, cx, y, text, font, fill=WHITE):
    draw.text((cx, y), str(text or ""), font=font, fill=fill, anchor="ma")


def _title(draw, title, subtitle=""):
    _centered(draw, WIDTH // 2, 52, title, _font(64), WHITE)
    if subtitle:
        _centered(draw, WIDTH // 2, 138, subtitle, _font(36), MUTED)
    draw.line([(140, 208), (WIDTH - 140, 208)], fill=GOLD + (255,), width=4)


def _panel(draw, box, fill=PANEL, outline=PANEL_LINE, width=3):
    draw.rounded_rectangle(box, radius=24, fill=fill + (242,), outline=outline + (255,), width=width)


def _save(image, path):
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    image.save(path, "PNG")
    return path


def _shows(stage, group):
    """N-R1: whether a stage group is visible at this chart state.

    ``stage`` is None (legacy: draw everything) or a 0-based index;
    group ``k`` draws when stage >= k, so stage 0 shows only the first
    group and the last stage shows the full chart.
    """
    return stage is None or int(stage) >= int(group)


# N-R1（做法 A）：圖表逐態渲染——每個原生圖表按敘事順序分成若干組，
# 第 k 個 beat 只畫 0..k 組，下一 beat 多畫一組，觀眾看到的是圖表
# 一步步長出來，而不是同一張圖靜止 86 秒。組數必須 ≥ 該圖表場景
# 在真實草稿裡的 beat 數（MVRV：公式 6、Z-Score 6、三步驟 7、
# 溫度計 4），否則最後幾個 beat 會共用同一態、持有又連起來；
# 超出組數的 beat 由 N-R2 的自動拆解接手（釘選影片介入）。
CHART_STAGE_GROUPS = {
    # 公式：分子 → 分母 → 等式 → 分子定義 → 分母定義 → 讀數
    "mvrv_formula": (
        "title_numerator", "denominator", "equivalence",
        "numerator_definition", "denominator_definition", "readings",
    ),
    # Z-Score：骨架曲線 → 區間底色 → 區間標籤 → 閾值線 → 2017 標記
    # → 2021 標記＋讀數
    "zscore_bell_curve": (
        "base_curve", "zone_shading", "zone_captions",
        "threshold_lines", "marker_first", "marker_rest_captions",
    ),
    # 三步驟：步驟 1 → 步驟 2 → 步驟 3 → 短期持有者 → 長期持有者
    # → 警示 → 範例
    "holder_steps": (
        "step_1", "step_2", "step_3", "cohort_short",
        "cohort_long", "warning", "examples",
    ),
    # 溫度計：管身＋區間 → 水銀＋數值 → 刻度＋圖例 → 警示
    "thermometer_gauge": (
        "tube_zones", "mercury_value", "readings_legend", "warning",
    ),
}


def chart_stage_count(kind):
    """Number of reveal groups for a chart kind (0 when unknown)."""
    return len(CHART_STAGE_GROUPS.get(str(kind or ""), ()))


def _chart_group_has_content(kind, group, spec):
    """Whether stage group ``group`` draws anything for this chart spec.

    A group with no content (e.g. a thermometer with no warning text, a
    Z-Score with no markers) renders identically to the previous stage —
    assigning it as a beat's state would claim a new visual while the
    viewer sees the same picture. Empty groups are skipped when stages
    are assigned, so consecutive beats always show different images
    until the effective stages run out.
    """
    spec = spec if isinstance(spec, dict) else {}
    if kind == "zscore_bell_curve":
        if group == 4:
            return bool(spec.get("markers"))
        return True
    if kind == "holder_steps":
        if group == 5:
            return bool(str(spec.get("warning") or "").strip())
        if group == 6:
            return bool(spec.get("examples"))
        if group in (0, 1, 2):
            return len(spec.get("steps") or []) > group
        if group in (3, 4):
            return len(spec.get("cohorts") or []) > (group - 3)
        return True
    if kind == "thermometer_gauge":
        if group == 3:
            return bool(str(spec.get("warning") or "").strip())
        return True
    return True  # mvrv_formula: every group has defaults, always non-empty


def chart_effective_stages(spec):
    """Ordered stage indices that actually change the image for a spec.

    Usually 0..groups-1; a spec with an empty group (no warning, no
    markers) skips that index. Returns [] for an unknown kind.
    """
    kind = str((spec or {}).get("kind") or "")
    groups = chart_stage_count(kind)
    return [index for index in range(groups)
            if _chart_group_has_content(kind, index, spec or {})]


def chart_state_for_beat(kind, beat_index, total_beats, spec=None):
    """N-R1: chart state for one beat of a chart scene.

    Beat ``beat_index`` (0-based, within the scene's beats) shows groups
    0..stage. A single-beat scene shows the full chart (last stage);
    multi-beat scenes reveal one group per beat, capped at the last
    group. Empty groups are skipped (see _chart_group_has_content) so
    consecutive beats never render the same picture while effective
    stages remain. Returns None for an unknown kind.
    """
    groups = chart_stage_count(kind)
    if groups == 0:
        return None
    effective = chart_effective_stages(spec) if spec is not None else list(range(groups))
    if not effective:
        effective = list(range(groups))
    if int(total_beats) <= 1:
        return {"stage": effective[-1], "stages": groups}
    return {"stage": effective[min(int(beat_index), len(effective) - 1)], "stages": groups}


def normalize_chart_state(state, kind):
    """Validate a chart_state dict {"stage", "stages"} for a kind.

    Returns a cleaned dict or None when the state is missing/invalid.
    ``stages`` must equal the kind's group count; ``stage`` is clamped
    into 0..stages-1 so a stale state can never draw a group that does
    not exist.
    """
    groups = chart_stage_count(kind)
    if groups == 0 or not isinstance(state, dict):
        return None
    try:
        stage = int(state.get("stage"))
        stages = int(state.get("stages"))
    except (TypeError, ValueError):
        return None
    if stages != groups:
        return None
    return {"stage": max(0, min(stage, groups - 1)), "stages": groups}


def render_mvrv_formula_chart(path, *, title="MVRV 怎麼算", numerator="市值",
                              numerator_detail="現在價格 × 流通量",
                              denominator="實現市值",
                              denominator_detail="每顆幣最後移動價加總",
                              equivalence="= 現在價格 ÷ 實現價格",
                              readings=None, stage=None):
    """MVRV = 市值 ÷ 實現市值，分式大圖＋兩個定義卡＋三段讀法。

    N-R1：``stage`` 逐態揭示——0 只畫標題＋分子，1 加分母，2 加等式，
    3 加分子定義卡，4 加分母定義卡，5 全圖；None 畫全圖（舊行為）。
    """
    image, draw = _canvas()
    _title(draw, title, "市場的溫度計：現在的價錢，除以全市場的平均成本")
    readings = readings or ["= 1：等於全市場平均成本", "> 1：平均在賺錢", "< 1：平均在賠錢"]
    cx = WIDTH // 2
    # Big fraction: MVRV = 市值 / 實現市值.
    _text(draw, (150, 330), "MVRV =", _font(92), GOLD)
    _centered(draw, cx + 60, 300, numerator, _font(110), GOLD)
    draw.line([(cx - 260, 448), (cx + 380, 448)], fill=WHITE + (255,), width=6)
    if _shows(stage, 1):
        _centered(draw, cx + 60, 480, denominator, _font(110), WHITE)
    if _shows(stage, 2):
        _text(draw, (cx + 430, 380), equivalence, _font(44), MUTED)
    # Two definition cards.
    if _shows(stage, 3):
        _panel(draw, (180, 660, 900, 880))
        _centered(draw, 540, 690, numerator, _font(52), GOLD)
        for offset, line in enumerate(_wrap(draw, numerator_detail, _font(34), 620)):
            _centered(draw, 540, 770 + offset * 48, line, _font(34), WHITE)
    if _shows(stage, 4):
        _panel(draw, (1020, 660, 1740, 880))
        _centered(draw, 1380, 690, denominator, _font(52), WHITE)
        for offset, line in enumerate(_wrap(draw, denominator_detail, _font(34), 620)):
            _centered(draw, 1380, 770 + offset * 48, line, _font(34), WHITE)
    # Readings strip.
    if _shows(stage, 5):
        strip_y = 940
        total = sum(draw.textlength(item, font=_font(36)) for item in readings) + 120 * (len(readings) - 1)
        x = (WIDTH - total) // 2
        for item in readings:
            width = draw.textlength(item, font=_font(36))
            _text(draw, (x, strip_y), item, _font(36), GREEN if item.startswith(">") else RED if item.startswith("<") else WHITE)
            x += width + 120
    return _save(image, path)


def render_zscore_bell_curve(path, *, title="MVRV Z-Score：偏離正常幾個標準差",
                             formula="Z-Score = (市值 − 實現市值) ÷ 市值歷史標準差",
                             low_z=0.0, high_z=7.0,
                             low_label="低於 0：低估，底部常出現",
                             high_label="高於 7：極端高估，頂部常出現",
                             markers=None, stage=None):
    """Standard-normal schematic of the Z-Score scale with shaded zones.

    The curve is the standard normal shape (mean 0, sd 1) drawn over
    Z = -3..10; it illustrates the scale, not a plotted price series.
    Markers are historical readings quoted in the narration.

    N-R1：``stage`` 逐態揭示——0 只畫骨架曲線＋軸線，1 加區間底色，
    2 加區間標籤，3 加閾值線，4 加第一個歷史標記，5 全圖；None 畫全圖。
    """
    image, draw = _canvas()
    _title(draw, title, formula)
    plot = {"x0": 180, "x1": 1740, "top": 300, "base": 880}
    x_min, x_max = -3.0, 10.0

    def to_x(z):
        return plot["x0"] + (z - x_min) / (x_max - x_min) * (plot["x1"] - plot["x0"])

    def pdf(z):
        return math.exp(-0.5 * z * z)

    peak = pdf(0.0)

    def to_y(value):
        return plot["base"] - value / peak * (plot["base"] - plot["top"])

    # Shaded zones: low (blue), normal (green tint), extreme high (red).
    zones = [
        (x_min, float(low_z), (56, 189, 248, 48)),
        (float(low_z), float(high_z), (74, 222, 128, 36)),
        (float(high_z), x_max, (251, 113, 133, 64)),
    ]
    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    zone_draw = ImageDraw.Draw(overlay)
    if _shows(stage, 1):
        for start, end, color in zones:
            xs = [to_x(start + (end - start) * i / 40.0) for i in range(41)]
            points = [(x, to_y(pdf(x_min + (x - plot["x0"]) / (plot["x1"] - plot["x0"]) * (x_max - x_min)))) for x in xs]
            polygon = points + [(to_x(end), plot["base"]), (to_x(start), plot["base"])]
            zone_draw.polygon(polygon, fill=color)
    image = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(image, "RGBA")
    # Curve.
    curve = []
    for step in range(261):
        z = x_min + (x_max - x_min) * step / 260.0
        curve.append((to_x(z), to_y(pdf(z))))
    draw.line(curve, fill=GOLD + (255,), width=6, joint="curve")
    # Threshold dashed lines + labels.
    if _shows(stage, 3):
        for z_value, label, color in (
            (float(low_z), f"Z = {low_z:g}", BLUE),
            (float(high_z), f"Z = {high_z:g}", RED),
        ):
            x = to_x(z_value)
            for y in range(plot["top"], plot["base"], 26):
                draw.line([(x, y), (x, min(plot["base"], y + 14))], fill=color + (255,), width=4)
            _centered(draw, x, plot["top"] - 52, label, _font(40), color)
    # Zone captions.
    if _shows(stage, 2):
        _centered(draw, to_x((x_min + float(low_z)) / 2), 330, "低估區", _font(44), BLUE)
        _centered(draw, to_x((float(low_z) + float(high_z)) / 2), 330, "合理區間", _font(44), GREEN)
        _centered(draw, to_x((float(high_z) + x_max) / 2), 330, "極端高估", _font(44), RED)
    # Historical markers quoted in the narration. Labels stagger vertically
    # so adjacent readings (2021-02 ~7.2, 2017-12 ~9.4) never collide.
    # N-R1：第一個標記在第 4 態出現，其餘標記在第 5 態（全圖）出現。
    for marker_index, marker in enumerate(markers or []):
        if not _shows(stage, 4 if marker_index == 0 else 5):
            continue
        try:
            z_value = float(marker.get("z"))
        except (TypeError, ValueError):
            continue
        if not x_min <= z_value <= x_max:
            continue
        x = to_x(z_value)
        draw.ellipse([x - 12, to_y(pdf(z_value)) - 12, x + 12, to_y(pdf(z_value)) + 12],
                     fill=RED + (255,), outline=WHITE + (255,), width=3)
        label = str(marker.get("label") or f"Z ≈ {z_value:g}")
        label_y = to_y(pdf(z_value)) - (96 if marker_index % 2 == 0 else 160)
        _centered(draw, min(max(x, 260), WIDTH - 260), label_y, label, _font(34), WHITE)
    # Axes.
    draw.line([(plot["x0"], plot["base"]), (plot["x1"], plot["base"])], fill=WHITE + (255,), width=4)
    for tick in (-2, 0, 2, 4, 6, 8, 10):
        x = to_x(tick)
        draw.line([(x, plot["base"]), (x, plot["base"] + 14)], fill=WHITE + (255,), width=3)
        _centered(draw, x, plot["base"] + 24, str(tick), _font(32), MUTED)
    _centered(draw, (plot["x0"] + plot["x1"]) // 2, plot["base"] + 72, "Z-Score（標準差）", _font(32), MUTED)
    # Reading captions.
    if _shows(stage, 5):
        _centered(draw, WIDTH // 2, 990, f"{low_label}　｜　{high_label}", _font(36), WHITE)
    return _save(image, path)


def render_holder_steps(path, *, title="實戰三步驟：區間、方向、再看誰在賺錢",
                        steps=None, cohorts=None, warning="",
                        examples=None, stage=None):
    """Three practical steps on top, short/long holder split below.

    N-R1：``stage`` 逐態揭示——0 只畫步驟 1，1 加步驟 2，2 加步驟 3，
    3 加短期持有者面板，4 加長期持有者面板，5 加警示，6 全圖；
    None 畫全圖（舊行為）。
    """
    image, draw = _canvas()
    _title(draw, title, "溫度計要這樣讀：先定錨，再看方向，最後看是誰在賺錢")
    steps = steps or []
    card_w, gap = 540, 30
    x0 = (WIDTH - (card_w * 3 + gap * 2)) // 2
    for index, step in enumerate(steps[:3]):
        if not _shows(stage, index):
            continue
        x = x0 + index * (card_w + gap)
        _panel(draw, (x, 250, x + card_w, 560))
        draw.ellipse([x + 36, 286, x + 116, 366], fill=GOLD + (255,))
        _centered(draw, x + 76, 292, str(index + 1), _font(56), (5, 9, 20))
        _text(draw, (x + 140, 300), str(step.get("label") or ""), _font(44), GOLD)
        lines = []
        for raw in _wrap(draw, str(step.get("detail") or ""), _font(32), card_w - 72):
            lines.append(raw)
        for offset, line in enumerate(lines[:4]):
            _text(draw, (x + 36, 400 + offset * 46), line, _font(32), WHITE)
    cohorts = cohorts or []
    # M-R3：同溫度計——持有者面板底原在 880、警示行 920、範例行 990，
    # 全在裁切區（y ≥ 864），成品看不見。面板改 590–820（第三行細節
    # 底 818），警示行放標題下方（副標 138–174 之後、分隔線 208 之前），
    # 範例行放 824（28px 字墨底約 859，離 864 留 5px 餘裕；830 時墨底
    # 落在 865，被小測試的像素量測抓到 3 個異常像素）。
    panel_y0, panel_y1 = 590, 820
    for index, cohort in enumerate(cohorts[:2]):
        if not _shows(stage, 3 + index):
            continue
        x = 180 + index * 800
        _panel(draw, (x, panel_y0, x + 760, panel_y1),
               outline=BLUE if index == 0 else GOLD)
        _text(draw, (x + 36, panel_y0 + 26), str(cohort.get("label") or ""), _font(48),
              BLUE if index == 0 else GOLD)
        for offset, line in enumerate(
            _wrap(draw, str(cohort.get("detail") or ""), _font(32), 688)[:3]
        ):
            _text(draw, (x + 36, panel_y0 + 104 + offset * 46), line, _font(32), WHITE)
    if warning and _shows(stage, 5):
        _centered(draw, WIDTH // 2, 176, warning, _font(30), RED)
    if examples and _shows(stage, 6):
        _centered(draw, WIDTH // 2, 824, "　｜　".join(str(item) for item in examples),
                  _font(28), MUTED)
    return _save(image, path)


def render_thermometer_gauge(path, *, title="MVRV 溫度計",
                             value="2.1", value_label="目前 MVRV",
                             zones=None, warning="", subtitle=None,
                             readings=None, stage=None):
    """Code-drawn thermometer gauge (H2): the S1 native fallback visual.

    A vertical thermometer with cold/neutral/hot zones and a mercury level
    for the current reading, plus a big value number and zone labels on the
    right. No stock photo is needed and no model image is generated: the
    shape is drawn from the slide's own numbers every time.

    I5: readings (up to 3 numbers from this scene's own narration) are
    drawn as marker ticks on the tube, so the same gauge does not repeat
    identically in every scene; subtitle defaults to the S1 line only
    when the caller does not supply this scene's title.

    N-R1：``stage`` 逐態揭示——0 只畫空管身＋區間，1 加水銀＋數值，
    2 加刻度＋圖例，3 加警示；None 畫全圖（舊行為）。
    """
    image, draw = _canvas()
    _title(draw, title, subtitle if subtitle is not None else "先分清楚：溫度計量的是全市場平均獲利狀態")
    zones = zones or [
        {"label": "低於 1：冷區", "detail": "平均虧損，熊市末段常出現"},
        {"label": "1 – 3.5：常態區", "detail": "溫和獲利，復甦盤整"},
        {"label": "高於 3.5：熱區", "detail": "獲利偏高，留意賣壓"},
    ]
    # M-R3：整支溫度計必須落在字幕帶上方的安全區（y ≤ 850；avatar mux
    # 只保留畫面上 80%，y ≥ 864 會被字幕帶／片尾暗角蓋住）。舊幾何管身
    # 到 880、球泡底 1025、圖例第 3 行到 1008——L 輪結尾頁 770–830s
    # 四幀證實圖例第 2 行半切、第 3 行全遮。新幾何：管身 240–690、
    # 球泡底 790、圖例三行 610／690／770（細節行底 852）。
    # Thermometer tube: x 380..520, y 240..690; bulb circle below.
    tube_x0, tube_x1, tube_y0, tube_y1 = 380, 520, 240, 690
    bulb_cx, bulb_cy, bulb_r = 450, 735, 55
    draw.rounded_rectangle([tube_x0, tube_y0, tube_x1, tube_y1], radius=70,
                           fill=(226, 232, 240), outline=WHITE, width=4)
    zone_colors = [(56, 189, 248), (251, 191, 36), (251, 113, 133)]
    zone_h = (tube_y1 - tube_y0) // 3
    for index, color in enumerate(zone_colors):
        y_top = tube_y1 - zone_h * (index + 1)
        draw.rectangle([tube_x0 + 8, y_top, tube_x1 - 8, tube_y1 - zone_h * index],
                       fill=color)
    try:
        numeric = float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        numeric = 2.1
    fraction = max(0.0, min(1.0, numeric / 4.0))
    mercury_top = tube_y1 - int((tube_y1 - tube_y0) * fraction)
    if _shows(stage, 1):
        draw.rectangle([tube_x0 + 8, mercury_top, tube_x1 - 8, tube_y1],
                       fill=(220, 38, 38))
        draw.ellipse([bulb_cx - bulb_r, bulb_cy - bulb_r, bulb_cx + bulb_r, bulb_cy + bulb_r],
                     fill=(220, 38, 38), outline=WHITE, width=4)
        draw.line([(tube_x0 - 30, mercury_top), (tube_x1 + 30, mercury_top)],
                  fill=WHITE, width=6)
        _text(draw, (tube_x1 + 48, mercury_top - 24), str(value), _font(56), WHITE)
    # I5：本幕其他數值以刻度線＋數字標在管身左側（水銀柱是 value 本身）。
    if _shows(stage, 2):
        for reading in (readings or [])[:3]:
            try:
                number = float(str(reading).replace(",", ""))
            except (TypeError, ValueError):
                continue
            if number == numeric:
                continue
            fraction_reading = max(0.0, min(1.0, number / 4.0))
            mark_y = tube_y1 - int((tube_y1 - tube_y0) * fraction_reading)
            draw.line([(tube_x0 - 78, mark_y), (tube_x0 - 8, mark_y)],
                      fill=GOLD, width=5)
            _text(draw, (tube_x0 - 210, mark_y - 22), str(reading), _font(40), GOLD)
    # Big value + zone list on the right.
    if _shows(stage, 1):
        _centered(draw, 1150, 290, str(value), _font(220), GOLD)
        _centered(draw, 1150, 540, str(value_label), _font(44), WHITE)
    if _shows(stage, 2):
        # P 輪：圖例三行上移 16px（610／690／770 → 594／674／754）。
        # M-R3 的設計底 852 是寫死的常數，實測墨底是 861（30px 字以
        # ascender 為錨，墨水會探到 y+39）；O 輪成片三幀實測圖例墨底
        # 863、字幕帶頂 864——最後一行「獲利偏高，留意賣壓」正好被切。
        # 新設計底 836、實測墨底約 845，成片約 848，離字幕帶頂 864
        # 留 16px；字幕帶頂以 O 輪 k_85s／k_95s／k_770s 三幀像素量測為準，
        # 不以小測試常數為準。
        for index, zone in enumerate(zones[:3]):
            y = 594 + index * 80
            color = zone_colors[index] if index < len(zone_colors) else BLUE
            draw.ellipse([700, y + 4, 744, y + 48], fill=color)
            _text(draw, (770, y), str(zone.get("label") or ""), _font(40), WHITE)
            _text(draw, (770, y + 52), str(zone.get("detail") or ""), _font(30), MUTED)
    if warning and _shows(stage, 3):
        # M-R3：警示行原在 y=1010（裁切區，成品看不見），改放標題下方
        #（副標 138–174 之後、金色分隔線 208 之前），30px 字底 206。
        _centered(draw, WIDTH // 2, 176, warning, _font(30), RED)
    return _save(image, path)


# M-R3：溫度計圖例區的設計邊界（左, 上, 右, 下），供設計稽核與
# 小規模驗證量測。圖例是燒進圖表 PNG 的文字，設計稽核看不到它，
# 必須用這個 bbox 另外量——P 輪設計底 836（實測墨底約 845）必須 ≤
# 安全區底 840（O 輪成片字幕帶頂 864，墨底 863 被切；見上）。
THERMOMETER_LEGEND_BBOX = (700, 594, 1190, 836)
THERMOMETER_SAFE_BOTTOM = 840


def thermometer_legend_bbox():
    """Design bbox of the thermometer zone legend (left, top, right, bottom)."""
    return THERMOMETER_LEGEND_BBOX


def chart_safe_zone_bottom():
    """Bottom edge (px) of the visible safe zone for code-drawn charts.

    The avatar mux crops the video to its top 80% (y < 864) and pads a
    dark footer with subtitles; anything drawn below ~850 risks being
    cut or covered. Charts must keep all content above this line.
    """
    return THERMOMETER_SAFE_BOTTOM


_RENDERERS = {
    "mvrv_formula": render_mvrv_formula_chart,
    "zscore_bell_curve": render_zscore_bell_curve,
    "holder_steps": render_holder_steps,
    "thermometer_gauge": render_thermometer_gauge,
}

CHART_SPEC_KINDS = frozenset(_RENDERERS)

# Only these spec keys are carried into the renderer; anything else is ignored
# so a draft cannot smuggle unexpected content into the chart.
_SPEC_TEXT_KEYS = {
    "title", "subtitle", "numerator", "numerator_detail", "denominator",
    "denominator_detail", "equivalence", "formula", "low_label",
    "high_label", "warning", "value", "value_label",
}
_SPEC_NUMBER_KEYS = {"low_z", "high_z"}
_SPEC_LIST_KEYS = {"readings", "markers", "steps", "cohorts", "examples", "zones"}


def normalize_chart_spec(spec):
    """Validate a draft chart_spec; return a cleaned dict or None."""
    if not isinstance(spec, dict):
        return None
    kind = str(spec.get("kind") or "").strip()
    if kind not in CHART_SPEC_KINDS:
        return None
    cleaned = {"kind": kind}
    for key in _SPEC_TEXT_KEYS:
        value = spec.get(key)
        if isinstance(value, str) and value.strip():
            cleaned[key] = value.strip()
    for key in _SPEC_NUMBER_KEYS:
        try:
            cleaned[key] = float(spec.get(key))
        except (TypeError, ValueError):
            continue
    for key in _SPEC_LIST_KEYS:
        value = spec.get(key)
        if isinstance(value, list) and value:
            cleaned[key] = value
    return cleaned


def resolve_native_chart(page, output_dir):
    """Render the page's chart_spec to PNG and attach it as the primary visual.

    Returns {"chart": {...}, "chart_path": path} or None when the page has
    no valid chart_spec. Sets page["chart"], page["chart_path"] and
    page["visual_type"]="native" so the Mini Story render loop skips B-roll
    for this scene and the chart is the visual, not a side card.
    """
    if not isinstance(page, dict):
        return None
    spec = normalize_chart_spec(page.get("chart_spec"))
    if spec is None:
        return None
    # N-R1：逐態是圖表狀態的一部分——不同態是不同張圖，雜湊必須區分，
    # 否則第 2 個 beat 會命中第 1 個 beat 的快取、畫面又靜止了。
    # 沒有 chart_state 時（舊路徑／單幕圖表）沿用舊檔名，行為不變。
    state = normalize_chart_state(page.get("chart_state"), spec["kind"])
    digest_source = dict(spec)
    if state is not None:
        digest_source["chart_state"] = state
    digest = hashlib.sha256(
        json.dumps(digest_source, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()[:12]
    output_dir = str(output_dir or "native_charts")
    filename = f"native_chart_{spec['kind']}_{digest}.png"
    path = os.path.join(output_dir, filename)
    if not os.path.isfile(path):
        renderer = _RENDERERS[spec["kind"]]
        kwargs = {key: value for key, value in spec.items() if key != "kind"}
        if state is not None:
            kwargs["stage"] = state["stage"]
        renderer(path, **kwargs)
    page["chart"] = {
        "kind": spec["kind"], "title": spec.get("title") or "原生圖表",
        "source": "native_chart", "path": path,
    }
    if state is not None:
        page["chart"]["stage"] = state["stage"]
        page["chart"]["stages"] = state["stages"]
    page["chart_path"] = path
    page["visual_type"] = "native"
    return {"chart": page["chart"], "chart_path": path}
