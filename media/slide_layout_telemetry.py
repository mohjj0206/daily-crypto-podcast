"""Declared text layout telemetry for Revideo scenes.

Coordinates describe the final Revideo 1920x1080 composition in pixel and
normalized canvas space. Text/background colors are renderer declarations;
media-backed backgrounds are explicitly marked unknown rather than guessed.
"""
import json
import os
import re

from media.slide_overlay_plan import BODY_FONT_FLOOR_PX, CANVAS_FILL


WIDTH = 1920
HEIGHT = 1080
DARK_CARD = "rgba(5,12,23,0.97)"
# 亮底卡片（第五輪亮度修復）：原生場景 brightCard 時 episode.tsx 用
# #3a4f6e（亮度約 77）取代深色卡片；遙測的卡片底色必須跟著換，否則
# 對比度與亮度估算驗的是舊畫面。
BRIGHT_CARD = "#3a4f6e"
WHITE = "#ffffff"
# 亮底卡片上的 metric 數值文字色：原金／青／紅在 #3a4f6e 亮底對比不足
# （金 4.46／青 3.91／紅 2.98，低於 4.5），改用同色系較淺版
# （金 5.62／青 5.34／紅 5.53）；深底卡片維持原色（對比 9–13）。
# 與 episode.tsx 的 brightCardValueFill 同步修改。
BRIGHT_CARD_TEXT_ACCENTS = {
    "#e7b65c": "#f7cf7d",
    "#39c6b0": "#7fe0d0",
    "#e77d67": "#fbc7b8",
}


def bright_card_text_color(color, bright_card):
    """亮底卡片時把 metric 數值 accent 換成亮底安全版；深底／非 accent 色不變。"""
    if bright_card:
        return BRIGHT_CARD_TEXT_ACCENTS.get(str(color or "").lower(), color)
    return color
TITLE_COLOR = "#fff4d6"
# 與 episode.tsx 的卡片行數預算一致（42px、行距 1.48）：
# addCard 標題 ≤2 行、內文 ≤4 行、合計 ≤5 行。
CARD_HEADING_MAX_LINES = 2
CARD_DETAIL_MAX_LINES = 4
CARD_TOTAL_MAX_LINES = 5


def _clean(value):
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return "；".join(_clean(item) for item in value if _clean(item))
    if isinstance(value, dict):
        for key in ("text", "detail", "label", "title", "value"):
            if value.get(key) is not None:
                return _clean(value.get(key))
    return "\n".join(" ".join(line.split()) for line in str(value).splitlines()).strip()


def _tsx_clean(value, max_len=180):
    """Mirror episode.tsx clean(): collapse every whitespace run (including
    newlines) to a single space, trim, then slice. The telemetry's _clean
    preserves newlines, which would estimate different line counts than the
    renderer actually wraps."""
    return re.sub(r"\s+", " ", str(value if value is not None else "")).strip()[:max_len]


def _card_text_metrics(heading, detail, inner_width):
    """Mirror episode.tsx addCard at the 42px floor.

    回傳 (heading_lines, detail_lines, total_height, overflow_or_None)；
    total_height 含標題／內文各自的 +14 與行距 1.48，與 TSX 的
    headingHeight／detailHeight／textGap 公式一致。"""
    heading_lines = _estimate_wrapped_lines(heading, inner_width, BODY_FONT_FLOOR_PX)
    detail_lines = _estimate_wrapped_lines(detail, inner_width, BODY_FONT_FLOOR_PX) if detail else 0
    heading_height = heading_lines * BODY_FONT_FLOOR_PX * 1.48 + 14
    detail_height = detail_lines * BODY_FONT_FLOOR_PX * 1.48 + 14
    text_gap = max(20, round(BODY_FONT_FLOOR_PX * 0.72)) if detail_lines else 0
    total_height = heading_height + text_gap + detail_height
    overflow = None
    if (heading_lines > CARD_HEADING_MAX_LINES or detail_lines > CARD_DETAIL_MAX_LINES
            or heading_lines + detail_lines > CARD_TOTAL_MAX_LINES):
        overflow = (
            "card_lines_overflow:" + str(heading_lines) + "+" + str(detail_lines)
            + "_lines/2+4_max_total_5"
        )
    return heading_lines, detail_lines, total_height, overflow


def _rgb(value):
    value = str(value or "").strip().lower()
    if value.startswith("#") and len(value) in (4, 7):
        raw = value[1:]
        if len(raw) == 3:
            raw = "".join(char * 2 for char in raw)
        try:
            return tuple(int(raw[index:index + 2], 16) / 255.0 for index in (0, 2, 4))
        except ValueError:
            return None
    if value.startswith("rgba("):
        try:
            parts = [float(part.strip()) for part in value[5:-1].split(",")]
            if len(parts) == 4:
                return tuple(max(0.0, min(1.0, part / 255.0)) for part in parts[:3])
        except (ValueError, TypeError):
            return None
    return None


def _luminance(rgb):
    if rgb is None:
        return None
    values = []
    for channel in rgb:
        values.append(channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4)
    return 0.2126 * values[0] + 0.7152 * values[1] + 0.0722 * values[2]


def _chart_axis_label(value):
    label = _clean(value)[:28]
    iso_date = re.match(r"^\d{4}[-/]([01]\d)[-/]([0-3]\d)$", label)
    if iso_date:
        return iso_date.group(1) + "/" + iso_date.group(2)
    chinese_date = re.match(r"^\d{4}年([01]?\d)月([0-3]?\d)日?$", label)
    if chinese_date:
        return chinese_date.group(1).zfill(2) + "/" + chinese_date.group(2).zfill(2)
    # 與 episode.tsx 的 chartAxisLabel 一致：不再靜默截到 11 字（那會讓超長
    # 標籤看似排得下、實則丟了內容）；過長標籤交給 2 行預算拋錯／標溢出。
    return label


def _estimate_wrapped_lines(value, width, font_size):
    """Mirror the renderer's CJK/Latin glyph-width budget for preflight checks."""
    text = str(value or "").replace("\r", "").strip()
    if not text:
        return 0
    max_width = max(font_size * 4, width - font_size * 1.5)
    total = 0
    for paragraph in text.split("\n") or [text]:
        used = 0.0
        has_chars = False
        for char in paragraph:
            # 與 episode.tsx 的 wrapForBox 一致：全形標點、假名也以全形寬度計算。
            if "\u2e80" <= char <= "\u9fff" or "\uf900" <= char <= "\ufaff" or "\uff00" <= char <= "\uffef":
                advance = font_size * 1.04
            elif char in "MW@#%":
                advance = font_size * 0.9
            elif char.isascii() and (char.isupper() or char.isdigit()):
                advance = font_size * 0.64
            else:
                advance = font_size * 0.56
            if has_chars and used + advance > max_width:
                total += 1
                used = advance
            else:
                used += advance
            has_chars = True
        if has_chars:
            total += 1
    return total


def _contrast(foreground, background):
    fg, bg = _luminance(_rgb(foreground)), _luminance(_rgb(background))
    if fg is None or bg is None:
        return None
    lighter, darker = max(fg, bg), min(fg, bg)
    return round((lighter + 0.05) / (darker + 0.05), 2)


def _alpha(value):
    value = str(value or "").strip().lower()
    if value.startswith("rgba("):
        try:
            return max(0.0, min(1.0, float(value[5:-1].split(",")[3])))
        except (ValueError, IndexError):
            return 1.0
    return 1.0


def _blend(top, bottom, alpha):
    return tuple(alpha * a + (1.0 - alpha) * b for a, b in zip(top, bottom))


def _overlay_contrast(foreground, background, opacity, backdrop):
    """疊層文字的最差情況對比：半透明底板疊在素材上、文字處於最暗的顯示狀態。

    backdrop="media" 時以純白素材當作底板後方的最差情況；"canvas" 則是深色畫布。
    """
    fg, bg = _rgb(foreground), _rgb(background)
    if fg is None or bg is None:
        return None
    behind = (1.0, 1.0, 1.0) if backdrop == "media" else _rgb(CANVAS_FILL)
    effective_background = _blend(bg, behind, _alpha(background))
    effective_foreground = _blend(fg, effective_background, max(0.0, min(1.0, float(opacity))))
    first, second = _luminance(effective_foreground), _luminance(effective_background)
    lighter, darker = max(first, second), min(first, second)
    return round((lighter + 0.05) / (darker + 0.05), 2)


def build_revideo_text_layout(scene, slide_index):
    scene = scene if isinstance(scene, dict) else {}
    layout = str(scene.get("layout") or "evidence").lower()
    media_role = str(scene.get("mediaRole") or "native")
    title = _clean(scene.get("title"))
    elements = []
    overflow_findings = []

    def add(role, text, center_x, center_y, width, height, font_size,
            color=WHITE, background=DARK_CARD, background_source="declared_card_fill",
            weight=800, family="Noto Sans CJK TC", line_height=1.2,
            letter_spacing=0.0, opacity=1.0, text_align="center",
            backdrop=None, visible_window=None, extra=None):
        text = _clean(text)
        if not text:
            return
        # 亮底卡片場景：所有以深色卡片底色建模的文字，底色一律換成亮底
        # #3a4f6e（與 episode.tsx 一致），否則遙測算的是舊畫面的對比度。
        if background == DARK_CARD and media_role == "native" and scene.get("brightCard"):
            background = BRIGHT_CARD
        left, top = center_x + WIDTH / 2 - width / 2, center_y + HEIGHT / 2 - height / 2
        right, bottom = left + width, top + height
        ratio = (
            _overlay_contrast(color, background, opacity, backdrop)
            if backdrop else _contrast(color, background)
        )
        elements.append({
            "slide": int(slide_index), "role": role, "text": text,
            "font_family": family, "font_size": int(font_size), "font_weight": int(weight),
            "line_height": float(line_height), "letter_spacing": float(letter_spacing),
            "opacity": float(opacity), "text_align": text_align,
            "text_color": color, "background_color": background,
            "background_source": background_source,
            "contrast_ratio": ratio,
            "contrast_status": "unknown" if ratio is None else "pass" if ratio >= 4.5 else "low",
            "coordinates_px": {
                "x": round(center_x + WIDTH / 2, 1), "y": round(center_y + HEIGHT / 2, 1),
                "width": round(width, 1), "height": round(height, 1),
            },
            "bounds_px": {
                "left": round(left, 1), "top": round(top, 1),
                "right": round(right, 1), "bottom": round(bottom, 1),
            },
            "bounds_normalized": {
                "left": round(left / WIDTH, 5), "top": round(top / HEIGHT, 5),
                "right": round(right / WIDTH, 5), "bottom": round(bottom / HEIGHT, 5),
            },
        })
        if visible_window is not None:
            elements[-1]["visible_window_seconds"] = [
                round(float(visible_window[0]), 3), round(float(visible_window[1]), 3),
            ]
        if extra:
            elements[-1].update(extra)

    overlay = None
    if media_role in ("broll", "book_manual"):
        # B-roll／人工素材場景的文字由 slide_overlay_plan 統一排版；Revideo 場景畫的
        # 就是這份計畫，因此這裡驗證的是實際會出現在畫面上的文字框。
        overlay = scene.get("overlay") if isinstance(scene.get("overlay"), dict) else None
        if overlay is None:
            from media.slide_overlay_plan import build_overlay_plan
            overlay = build_overlay_plan(
                title=title, points=scene.get("points") or [],
                body=scene.get("body") or scene.get("quote") or "",
                duration=scene.get("duration") or 12.0, media_role=media_role,
                composition=scene.get("mediaComposition") or "full_bleed",
                manual_position=scene.get("manualMediaPosition") or "right",
                reveal_seconds=scene.get("revealTimestamps"), role=scene.get("role") or "",
            )
        for item in overlay.get("texts") or []:
            add(item.get("role") or "media_caption", item.get("raw") or item.get("text"),
                item["x"], item["y"], item["width"], item["height"], item["fontSize"],
                item.get("fill") or WHITE, item.get("background") or DARK_CARD,
                item.get("backgroundSource") or "declared_caption_panel",
                item.get("fontWeight") or 750, line_height=item.get("lineHeight") or 1.38,
                opacity=item.get("minOpacity", 1.0), text_align=item.get("align") or "left",
                backdrop=item.get("backdrop") or "media",
                visible_window=(item.get("visibleFrom", 0.0), item.get("visibleTo", 0.0)),
                extra={
                    "rendered_text": item.get("text"), "line_count": item.get("lineCount"),
                    "truncated": bool(item.get("truncated")), "overlay_kind": item.get("kind"),
                })
        overflow_findings.extend(overlay.get("findings") or [])
        # 疊層計畫裡 truncated=True 的文字是被靜靜截斷的超長文案（fit_text／
        # _stack_blocks／_column_blocks 在 42px 下排不下就加「…」）：計畫層
        # 截斷與 render 層拋錯是同一件事，必須進 overflow findings，讓
        # render 前的預檢擋下，而不是放行到成品幀上。
        for item in overlay.get("texts") or []:
            if isinstance(item, dict) and item.get("truncated"):
                overflow_findings.append(
                    "overlay_text_truncated:" + str(item.get("id") or "?")
                )
        # episode.tsx 直接用 overlay.ambientFocal／heroMetric／theme.badge 畫的
        # 三組文字不在 overlay.texts 裡，遙測不建模就驗不到（第五輪：焦點卡
        # 徽章 22px、標題 38px、指標標籤 28px、編輯徽章 20px 都是在這裡漏網
        # 的）。以下座標與字級與 episode.tsx 逐一對齊。
        focal = overlay.get("ambientFocal") if isinstance(overlay.get("ambientFocal"), dict) else None
        manual_panel = overlay.get("manualPanel") if isinstance(overlay.get("manualPanel"), dict) else {}
        manual_position = str(scene.get("manualMediaPosition") or "right")
        is_full_manual = manual_position in ("full_background", "full_overlay")
        if (
            focal and media_role == "book_manual" and not is_full_manual
            and not scene.get("manualGapFill") and scene.get("media") and scene.get("mediaType")
        ):
            panel_x = float(manual_panel.get("x") if manual_panel.get("x") is not None else 530)
            panel_y = float(manual_panel.get("y") if manual_panel.get("y") is not None else -10)
            panel_width = float(manual_panel.get("width") or 740)
            focal_width = max(360, panel_width - 96)
            has_metric = bool(focal.get("metricValue"))
            badge_text = _tsx_clean(focal.get("badge") or "重點脈絡", 6)
            # 徽章底是半透明 accentSoft，實際疊在深色畫布上（無 B-roll 補檔
            # 時才顯示焦點舞台）；對比須以 canvas 為 backdrop 混色計算，
            # 不能拿 accent 對 accentSoft 原色比（同色系必然低對比誤報）。
            add("focal_badge", badge_text, panel_x, panel_y - 78, 280, 52,
                BODY_FONT_FLOOR_PX, _clean(focal.get("accent") or "#e7b65c"),
                _clean(focal.get("accentSoft") or "rgba(245,197,107,0.16)"),
                "declared_focal_badge", 800, backdrop="canvas")
            if has_metric:
                add("focal_metric_value", _tsx_clean(focal.get("metricValue"), 16),
                    panel_x, panel_y + 8, focal_width, 96, 64,
                    _clean(focal.get("accent") or "#e7b65c"), CANVAS_FILL,
                    "native_canvas", 900)
                label_text = _tsx_clean(focal.get("metricLabel") or focal.get("headline") or "", 110)
                add("focal_metric_label", label_text, panel_x, panel_y + 92,
                    focal_width, 112, BODY_FONT_FLOOR_PX, "#e8edf5", CANVAS_FILL,
                    "native_canvas", 700)
            else:
                headline_text = _tsx_clean(focal.get("headline") or title, 110)
                # TSX 框高 160 是容器，文字置中；遙測以實際行數估高
                # （wrapForBox 最多 3 行、42px、行高 124%），否則容器框
                # 與上方徽章框必然重疊誤報 overlap。
                headline_lines = min(3, max(1, _estimate_wrapped_lines(
                    headline_text, focal_width, BODY_FONT_FLOOR_PX)))
                add("focal_headline", headline_text, panel_x, panel_y + 18,
                    focal_width, headline_lines * BODY_FONT_FLOOR_PX * 1.24,
                    BODY_FONT_FLOOR_PX, "#fff4d6", CANVAS_FILL,
                    "native_canvas", 900)
        hero_metric = overlay.get("heroMetric") if isinstance(overlay.get("heroMetric"), dict) else None
        if (
            hero_metric and hero_metric.get("value") and media_role == "broll"
            and not scene.get("manualWindows") and scene.get("media")
            and (overlay.get("composition") or scene.get("mediaComposition")) == "full_bleed"
        ):
            hero_value = _tsx_clean(hero_metric.get("value"), 16)
            val_font = 46 if len(hero_value) > 9 else 58
            add("kpi_value", hero_value, 580, 140, 430, 78, val_font,
                "#e7b65c", DARK_CARD, "declared_card_fill", 900)
            kpi_label = _tsx_clean(
                hero_metric.get("label") or (overlay.get("theme") or {}).get("badge") or "關鍵指標", 16)
            add("kpi_label", kpi_label, 580, 240, 420, 112,
                BODY_FONT_FLOOR_PX, "#e8edf5", DARK_CARD, "declared_card_fill", 700)
        theme = overlay.get("theme") if isinstance(overlay.get("theme"), dict) else {}
        editorial_badge = _tsx_clean(theme.get("badge") or "", 12)
        if editorial_badge and media_role not in ("chart", "notebooklm"):
            add("editorial_badge", editorial_badge, 785, -474, 280, 52,
                BODY_FONT_FLOOR_PX, "#e7b65c", "rgba(6,13,24,0.82)",
                "declared_editorial_badge", 800)
    elif title and media_role == "native":
        # 標題字級下限 42px（第五輪，與 episode.tsx 一致）：長標題舊版縮到
        # 36px，是 run 49108840641 實測 28–32px 小字的來源之一。
        add("title", title, 0, -330, 1640, 130,
            42 if len(title) > 36 else 42 if len(title) > 28 else 48 if len(title) > 18 else 58,
            TITLE_COLOR, CANVAS_FILL, "native_canvas", 900, text_align="left")

    if media_role != "native":
        pass
    elif "bar" in layout and len((scene.get("chart") or {}).get("points") or []) >= 2:
        points = ((scene.get("chart") or {}).get("points") or [])[:5]
        chart_width = min(1450, len(points) * 280)
        gap = chart_width / len(points)
        for index, point in enumerate(points):
            x = -chart_width / 2 + gap * (index + 0.5)
            label = _chart_axis_label(point.get("label") or ("項目 " + str(index + 1)))
            value = _tsx_clean(point.get("display") or point.get("value"), 24)
            # 與 episode.tsx 一致：42px、標籤＋數值共最多 2 行、中心 y=265、框高 160。
            text = label + "\n" + value
            lines = _estimate_wrapped_lines(text, gap - 12, BODY_FONT_FLOOR_PX)
            if lines > 2:
                overflow_findings.append(
                    "bar_label_overflow:" + str(index + 1) + ":" + str(lines) + "_lines/2_max"
                )
            add("chart_label_value", text,
                x, 265, gap - 12, 160, BODY_FONT_FLOOR_PX, "#f7f8fa", CANVAS_FILL, "native_canvas", 700)
    elif ("comparison" in layout or "versus" in layout) and "bar" not in layout:
        # 與 episode.tsx addCard 一致：42px、卡片 760×470、內文寬 648、
        # 標題 ≤2 行、內文 ≤4 行、合計 ≤5 行、群組置中於 y=35。
        # TSX 的 cleanLines 以換行串接、addCard 再以 clean() 壓成一段重排，
        # 因此這裡先以 _tsx_clean 還原同一份輸入再估行數。
        for role, x, heading, values, fallback in (
            ("comparison_left", -430, scene.get("leftTitle") or "支持因素", scene.get("left") or [], "目前可確認的支持因素"),
            ("comparison_right", 430, scene.get("rightTitle") or "限制與風險", scene.get("right") or [], "仍需留意的限制與風險"),
        ):
            heading_text = _tsx_clean(heading, 1000)
            detail_parts = [_tsx_clean(value, 90) for value in values]
            detail_parts = [part for part in detail_parts if part]
            # addCard 不再切 52／120 字（那是無聲截斷）：整段交給行數預算，
            # 超長就拋錯／標溢出。
            detail_text = _tsx_clean("\n".join(detail_parts) or fallback, 1000)
            _, _, text_height, overflow = _card_text_metrics(heading_text, detail_text, 648)
            if overflow:
                overflow_findings.append(overflow + ":" + role)
            text = "\n".join(value for value in (heading_text, detail_text) if value)
            add(role, text, x, 35, 648, text_height, BODY_FONT_FLOOR_PX,
                WHITE, DARK_CARD, "declared_card_fill")
        add("comparison_versus", "VS", 0, 35, 120, 100, 44,
            "#f5c56b", CANVAS_FILL, "native_canvas", 900)
    elif "timeline" in layout:
        source_items = scene.get("events") or scene.get("steps") or []
        items = source_items[:4] if source_items else [
            {"label": "關鍵節點", "detail": scene.get("body") or title}
        ]
        span = 1400
        gap = span / (len(items) - 1) if len(items) > 1 else 0
        for index, item in enumerate(items):
            x = -span / 2 + index * gap if len(items) > 1 else 0
            # 與 episode.tsx 一致：42px、時間＋標籤＋說明共最多 3 行、
            # 最終中心 y=165（揭示動畫落點）、框高 180。
            # TSX 取 time 或 date、label 或 title、detail 或 value（各取其一）。
            parts = [
                item.get("time") or item.get("date"),
                item.get("label") or item.get("title"),
                item.get("detail") or item.get("value"),
            ]
            text = "\n".join(
                _tsx_clean(part, 70) for part in parts if _tsx_clean(part, 70)
            )
            width = min(360, gap - 40 if gap else 620)
            lines = _estimate_wrapped_lines(text, width, BODY_FONT_FLOOR_PX)
            if lines > 3:
                overflow_findings.append(
                    "timeline_item_overflow:" + str(index + 1) + ":" + str(lines) + "_lines/3_max"
                )
            add("timeline_item", text, x, 165, width, 180, BODY_FONT_FLOOR_PX,
                "#f7f8fa", CANVAS_FILL, "native_canvas", 700)
    elif "process" in layout:
        source_items = scene.get("steps") or scene.get("events") or []
        items = source_items[:4] if source_items else [
            {"label": "核心脈絡", "detail": scene.get("body") or title}
        ]
        width = 370 if len(items) >= 4 else 470 if len(items) == 3 else 590
        gap = 28
        total = len(items) * width + max(0, len(items) - 1) * gap
        for index, item in enumerate(items):
            x = -total / 2 + width / 2 + index * (width + gap)
            has_heading = bool(item.get("label") or item.get("title"))
            # 與 episode.tsx addCard 一致：呼叫端先 clean(28)／clean(75)，
            # 卡片內再以 42px 排版，標題 ≤2 行、內文 ≤4 行、合計 ≤5 行。
            heading_text = _tsx_clean(
                item.get("label") or item.get("title") or item.get("detail")
                or item.get("value") or "核心步驟", 28)
            detail_text = _tsx_clean(
                (item.get("detail") or item.get("value") or "") if has_heading else "", 75)
            _, _, text_height, overflow = _card_text_metrics(heading_text, detail_text, width - 112)
            if overflow:
                overflow_findings.append(overflow + ":process_card:" + str(index + 1))
            text = "\n".join(value for value in (heading_text, detail_text) if value)
            add("process_card", text, x, 45, width - 112, text_height, BODY_FONT_FLOOR_PX)
            if index < len(items) - 1:
                add("process_arrow", "›", x + width / 2 + gap / 2, 45, 48, 80, 42,
                    "#e7b65c", CANVAS_FILL, "native_canvas", 900)
    elif "metric" in layout or layout == "data" or "chart" in layout or "bar" in layout:
        source_items = scene.get("cards") or []
        items = source_items[:4] if source_items else [{
            "label": scene.get("body") or title, "value": "", "detail": scene.get("source") or ""
        }]
        width = 370 if len(items) >= 4 else 470 if len(items) == 3 else 590
        gap = 28
        total = len(items) * width + max(0, len(items) - 1) * gap
        role = str(scene.get("role") or "context")
        role_accent = (
            "#e77d67" if role in ("tension", "counterpoint")
            else "#39c6b0" if role in ("mechanism", "evidence")
            else "#e7b65c"
        )
        for index, item in enumerate(items):
            x = -total / 2 + width / 2 + index * (width + gap)
            has_heading = bool(item.get("label") or item.get("title"))
            hero_value = _tsx_clean(item.get("value") or "", 20)
            label_text = _tsx_clean(item.get("label") or item.get("title") or "", 28)
            detail_text = _tsx_clean(item.get("detail") or "", 60)
            if has_heading and hero_value and len(hero_value) <= 16:
                # KPI 卡：大數字（44／56px）＋42px 說明，兩者是獨立文字節點。
                val_font = 44 if len(hero_value) > 10 else 56
                val_height = round(val_font * 1.38 + 14)
                sub_text = "\n".join(value for value in (label_text, detail_text) if value)
                sub_lines = _estimate_wrapped_lines(sub_text, width - 84, BODY_FONT_FLOOR_PX) or 1
                if sub_lines > 4:
                    overflow_findings.append(
                        "metric_sub_overflow:" + str(index + 1) + ":"
                        + str(sub_lines) + "_lines/4_max"
                    )
                sub_height = round(sub_lines * BODY_FONT_FLOOR_PX * 1.44 + 14)
                group_top = 35 - (val_height + 22 + sub_height) / 2
                accent = "#39c6b0" if index % 2 else role_accent
                add("metric_card_value", hero_value, x, group_top + val_height / 2,
                    width - 84, val_height, val_font,
                    bright_card_text_color(accent, scene.get("brightCard")),
                    DARK_CARD, "declared_card_fill", 900)
                add("metric_card_sub", sub_text, x,
                    group_top + val_height + 22 + sub_height / 2,
                    width - 84, sub_height, BODY_FONT_FLOOR_PX,
                    "#edf2f7", DARK_CARD, "declared_card_fill", 700)
            else:
                # 無短版 hero 值時走 addCard 備援，與 comparison／process 同一預算。
                heading_text = _tsx_clean(
                    item.get("label") or item.get("title") or item.get("value")
                    or item.get("detail") or "關鍵數據", 32)
                fallback_detail = "\n".join(
                    value for value in (
                        item.get("value") if has_heading else "",
                        item.get("detail") if has_heading else "",
                    ) if value
                )
                detail_cleaned = _tsx_clean(fallback_detail, 70)
                _, _, text_height, overflow = _card_text_metrics(
                    heading_text, detail_cleaned, width - 112)
                if overflow:
                    overflow_findings.append(overflow + ":metric_card:" + str(index + 1))
                text = "\n".join(value for value in (heading_text, detail_cleaned) if value)
                add("metric_card", text, x, 35, width - 112, text_height, BODY_FONT_FLOOR_PX)
    elif "evidence" in layout or "news" in layout:
        quote = _tsx_clean(scene.get("quote") or scene.get("title"), 170)
        source = _tsx_clean(scene.get("source"), 72)
        supporting = scene.get("supporting") or []
        support_detail = "\n".join(
            str(index + 1) + ". " + _tsx_clean(
                item.get("detail") or item.get("value") or item.get("label"), 45)
            for index, item in enumerate(supporting)
            if _tsx_clean(item.get("detail") or item.get("value") or item.get("label"), 45)
        )
        quote_text = "\n".join(value for value in (quote, "來源：" + source if source else "") if value)
        support_text = support_detail or _tsx_clean(scene.get("body"), 180) or "依來源資料交叉核對"
        # Match episode.tsx dedicated Evidence cards and validate their actual
        # text-safe rectangles rather than estimating pixel text from OCR output.
        # 42px 下限：標題與內文皆 42px，內文 ≤5 行（500px 卡片）。
        inner_height = 412
        heading_height = BODY_FONT_FLOOR_PX * 1.42 + 12
        text_gap = 16
        for role, x, card_width, text in (
            ("evidence_quote", -400, 900, quote_text),
            ("evidence_support", 480, 620, support_text),
        ):
            inner_width = card_width - 112
            line_count = _estimate_wrapped_lines(text, inner_width, BODY_FONT_FLOOR_PX)
            detail_height = line_count * BODY_FONT_FLOOR_PX * 1.34 + 12 if line_count else 0
            required_height = heading_height + (text_gap if line_count else 0) + detail_height
            if line_count > 5 or required_height > inner_height:
                overflow_findings.append(
                    "evidence_text_overflow:" + role + ":"
                    + str(line_count) + "_lines/5_max"
                )
            add(role, text, x, 20, inner_width, required_height, BODY_FONT_FLOOR_PX,
                WHITE, DARK_CARD, "declared_card_fill", 650)
    else:
        # 與 episode.tsx 預設引言分支一致：走 addCard，42px、卡片 1420×470、
        # 內文寬 1308、標題 ≤2 行、內文 ≤4 行、合計 ≤5 行、群組置中於 y=30。
        # 分支層 clean(220) 是唯一的文案上限；addCard 不再切 52 字，
        # 超長引言要拋錯／標溢出，不能靜靜截斷。
        heading_text = _tsx_clean(scene.get("quote") or scene.get("body") or title, 220)
        # 與 episode.tsx 引言分支一致：內文是 supporting 要點（每點 ≤28 字、
        # 最多 2 點），沒有要點時才退回來源一行（≤28 字）。
        supporting = scene.get("supporting") or []
        support_lines = [
            _tsx_clean(item.get("detail") or item.get("value") or item.get("label"), 28)
            for item in supporting
            if isinstance(item, dict)
            and _tsx_clean(item.get("detail") or item.get("value") or item.get("label"), 28)
        ][:2]
        detail_text = _tsx_clean("\n".join(support_lines) or scene.get("source") or "", 1000) if support_lines else _tsx_clean(scene.get("source"), 28)
        _, _, text_height, overflow = _card_text_metrics(heading_text, detail_text, 1308)
        if overflow:
            overflow_findings.append(overflow + ":quote")
        quote_text = "\n".join(value for value in (heading_text, detail_text) if value)
        add("quote", quote_text, 0, 30, 1308, text_height, BODY_FONT_FLOOR_PX)

    overlap_pairs = []
    for index, first in enumerate(elements):
        a = first["bounds_px"]
        for second in elements[index + 1:]:
            first_window = first.get("visible_window_seconds")
            second_window = second.get("visible_window_seconds")
            if first_window and second_window and (
                first_window[1] <= second_window[0] or second_window[1] <= first_window[0]
            ):
                # 逐句重點會換頁；不同時間顯示在同一位置的文字不算重疊。
                continue
            b = second["bounds_px"]
            overlap_width = min(a["right"], b["right"]) - max(a["left"], b["left"])
            overlap_height = min(a["bottom"], b["bottom"]) - max(a["top"], b["top"])
            if overlap_width <= 0 or overlap_height <= 0:
                continue
            intersection = overlap_width * overlap_height
            # bounds_px 只有 left／top／right／bottom（沒有 width／height 鍵）：
            # 面積從右減左、下減上算出（舊寫法 a["width"] 會在任何兩元素
            # 重疊時直接 KeyError；第五輪焦點卡建模後首次觸發）。
            area_a = max(1.0, (a["right"] - a["left"]) * (a["bottom"] - a["top"]))
            area_b = max(1.0, (b["right"] - b["left"]) * (b["bottom"] - b["top"]))
            ratio = intersection / min(area_a, area_b)
            if overlap_width >= 4 and overlap_height >= 4 and ratio >= 0.10:
                overlap_pairs.append({
                    "first_role": first["role"], "second_role": second["role"],
                    "first_text": first["text"], "second_text": second["text"],
                    "overlap_pixels": [round(overlap_width, 1), round(overlap_height, 1)],
                    "overlap_ratio_of_smaller_box": round(ratio, 3),
                })

    empty_required = []
    if media_role == "native":
        roles = [item.get("role") for item in elements]
        chart_points = ((scene.get("chart") or {}).get("points") or [])
        if "bar" in layout and len(chart_points) >= 2:
            if (
                roles.count("chart_label_value") < min(5, len(chart_points))
                or any(not _clean(point.get("display") or point.get("value")) for point in chart_points[:5])
            ):
                empty_required.append("chart_missing_label_or_value")
        elif "comparison" in layout or "versus" in layout:
            if not any(_clean(value) for value in (scene.get("left") or [])) or not any(_clean(value) for value in (scene.get("right") or [])):
                empty_required.append("comparison_requires_both_sides")
            if roles.count("comparison_left") != 1 or roles.count("comparison_right") != 1:
                empty_required.append("comparison_card_content_missing")
        elif "timeline" in layout:
            items = scene.get("events") or scene.get("steps") or []
            if not items:
                empty_required.append("timeline_requires_events")
            if roles.count("timeline_item") < min(4, len(items)):
                empty_required.append("timeline_contains_empty_item")
            if any(not any(_clean(item.get(key)) for key in ("label", "title", "detail", "value")) for item in items[:4]):
                empty_required.append("timeline_event_missing_explanation")
        elif "process" in layout:
            items = scene.get("steps") or scene.get("events") or []
            if not items:
                empty_required.append("process_requires_steps")
            if roles.count("process_card") < min(4, len(items)):
                empty_required.append("process_contains_empty_card")
        elif "metric" in layout or "chart" in layout or layout == "data" or "bar" in layout:
            items = scene.get("cards") or []
            if not items:
                empty_required.append("metrics_requires_data_cards")
            # KPI 卡以 metric_card_value／metric_card_sub 兩個節點呈現，
            # 也要計入卡片數，否則會被誤判為空卡。
            card_roles = (
                roles.count("metric_card")
                + roles.count("metric_card_value")
            )
            if card_roles < min(4, len(items)):
                empty_required.append("metrics_contains_empty_card")
            for index, item in enumerate(items[:4]):
                if not (_clean(item.get("value")) or _clean(item.get("detail"))):
                    empty_required.append("metric_card_missing_value_or_detail:" + str(index + 1))
        elif "evidence" in layout or "news" in layout:
            has_supporting_text = any(
                any(_clean(item.get(key)) for key in ("detail", "value", "label"))
                for item in (scene.get("supporting") or [])
            )
            if not (has_supporting_text or _clean(scene.get("body"))):
                empty_required.append("evidence_requires_supporting_content")
            if roles.count("evidence_quote") != 1 or roles.count("evidence_support") != 1:
                empty_required.append("evidence_card_content_missing")
    return {
        "schema_version": 1, "slide": int(slide_index), "renderer": "revideo",
        "layout": layout, "media_role": media_role, "elements": elements,
        "element_count": len(elements),
        # 量測空殼守衛（Daily 第五輪驗收 run 49131675876）：chart／notebooklm
        # 等 media_role 在遙測裡不建模任何文字元素，element_count 會是 0——
        # 此時「通過」只是無反證，不是已驗證。呼叫端必須以
        # measurement_status 區分 checked／not_checked，不得把 0 元素
        # 解讀成通過（audit 列與 budget_status 都以此欄為準）。
        "measurement_status": "checked" if elements else "not_checked",
        "overlap_count": len(overlap_pairs),
        "overlap_pairs": overlap_pairs,
        "empty_required_content": empty_required,
        "overflow_findings": overflow_findings,
        "small_text_count": sum(item["font_size"] < BODY_FONT_FLOOR_PX and item["role"] != "title" for item in elements),
        "low_contrast_count": sum(item["contrast_status"] == "low" for item in elements),
        "unknown_contrast_count": sum(item["contrast_status"] == "unknown" for item in elements),
        "coordinate_space": "1920x1080; coordinates_px x/y are absolute canvas pixel centers",
        "measurement": "renderer-declared text and geometry; OCR disabled",
        "overlay": {
            "mode": overlay.get("mode"), "composition": overlay.get("composition"),
            "timing_source": overlay.get("timingSource"), "page_count": overlay.get("pageCount"),
            "truncated_text_count": overlay.get("truncatedCount"),
        } if overlay else None,
    }


def append_layout_summary(audit_path, layout):
    if not audit_path:
        return None
    path = os.path.abspath(audit_path)
    rows = []
    try:
        with open(path, "r", encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                telemetry = item.get("text_layout")
                if isinstance(telemetry, dict):
                    rows.append(telemetry)
    except OSError:
        rows = []
    elements = [element for row in rows for element in row.get("elements", [])]
    summary = {
        "schema_version": 1, "renderer": "revideo",
        "slide_count": len(rows), "text_element_count": len(elements),
        "low_contrast_count": sum(item.get("contrast_status") == "low" for item in elements),
        "unknown_contrast_count": sum(item.get("contrast_status") == "unknown" for item in elements),
        "overlap_count": sum(row.get("overlap_count", 0) for row in rows),
        "empty_content_slide_count": sum(bool(row.get("empty_required_content")) for row in rows),
        "empty_content_findings": [
            {"slide": row.get("slide"), "issues": row.get("empty_required_content")}
            for row in rows if row.get("empty_required_content")
        ],
        "slides": [{
            "slide": row.get("slide"), "layout": row.get("layout"),
            "element_count": row.get("element_count"),
            "low_contrast_count": row.get("low_contrast_count"),
            "unknown_contrast_count": row.get("unknown_contrast_count"),
            "overlap_count": row.get("overlap_count"),
            "empty_required_content": row.get("empty_required_content"),
        } for row in rows],
    }
    output = os.path.join(os.path.dirname(path) or ".", "story_slide_layout_summary.json")
    with open(output, "w", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return summary

def append_stage_layout_summary():
    """Aggregate slide_text_layout telemetry across Playwright and Revideo renderers."""
    timings_path = os.environ.get("PRODUCTION_STAGE_TIMINGS", "production_stage_timings.jsonl")
    rows = []
    try:
        with open(timings_path, "r", encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if event.get("stage") == "slide_text_layout":
                    rows.append(event.get("details") or {})
    except OSError:
        rows = []
    # Smoke test 場景與正片共用同一份 stage timings，slide 編號重複出現
    # （第六輪：36 條目含 8 筆 smoke、非純 28 張正片）。同一
    # (renderer, slide) 只保留最後一筆——smoke 在正片 render 之前跑，
    # 最後一筆即正片量測；被排除的筆數如實記錄，不默默丟棄。
    deduped = {}
    ordered_keys = []
    for index, row in enumerate(rows):
        renderer = row.get("renderer") or (
            "playwright" if row.get("text_elements") is not None else "revideo"
        )
        slide = row.get("slide")
        key = (renderer, slide) if slide is not None else ("row", index)
        if key not in deduped:
            ordered_keys.append(key)
        deduped[key] = row
    excluded_duplicate_rows = len(rows) - len(deduped)
    rows = [deduped[key] for key in ordered_keys]
    all_elements = []
    slide_rows = []
    for row in rows:
        elements = row.get("elements") or row.get("text_elements") or []
        all_elements.extend(elements)
        slide_rows.append({
            "slide": row.get("slide"),
            "renderer": row.get("renderer") or ("playwright" if row.get("text_elements") is not None else "revideo"),
            "text_element_count": len(elements),
            "low_contrast_count": int(row.get("low_contrast_count") or sum(
                item.get("contrast_status") == "low" for item in elements
            )),
            "unknown_contrast_count": int(row.get("unknown_contrast_count") or sum(
                item.get("contrast_status") == "unknown" for item in elements
            )),
            "overlap_count": int(row.get("text_overlap_count") or 0),
            "empty_required_content": row.get("empty_required_content") or [],
        })
    summary = {
        "schema_version": 1,
        "slide_count": len(slide_rows),
        "text_element_count": len(all_elements),
        "low_contrast_count": sum(item["low_contrast_count"] for item in slide_rows),
        "unknown_contrast_count": sum(item["unknown_contrast_count"] for item in slide_rows),
        "overlap_count": sum(item["overlap_count"] for item in slide_rows),
        "empty_content_slide_count": sum(bool(item["empty_required_content"]) for item in slide_rows),
        "excluded_duplicate_row_count": excluded_duplicate_rows,
        "slides": slide_rows,
        "source": timings_path,
    }
    output = "slide_layout_cross_scene_summary.json"
    with open(output, "w", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return summary
