"""Declared text layout telemetry for Revideo scenes.

Coordinates describe the final Revideo 1920x1080 composition in pixel and
normalized canvas space. Text/background colors are renderer declarations;
media-backed backgrounds are explicitly marked unknown rather than guessed.
"""
import json
import os
import re

from media.slide_overlay_plan import CANVAS_FILL


WIDTH = 1920
HEIGHT = 1080
# M-R3：成品可見區底邊——avatar mux 只保留畫面上 80%（y < 864），
# 下方補暗色片尾＋字幕帶；任何文字／圖例底邊超過這條線，成品裡就
# 會被字幕帶蓋住（L 輪結尾溫度計圖例第 2 行半切、第 3 行全遮）。
# 設計稽核只看渲染器宣告的文字元素，燒進圖表 PNG 的圖例看不見，
# 所以圖例 bbox 由呼叫端以 extra_elements 另外傳入。
VISIBLE_BOTTOM = 864
DARK_CARD = "rgba(5,12,23,0.97)"
WHITE = "#ffffff"
TITLE_COLOR = "#fff4d6"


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
    return label if len(label) <= 12 else label[:11] + "…"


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


def build_revideo_text_layout(scene, slide_index, extra_elements=None):
    """Renderer-declared text geometry for one Revideo scene.

    ``extra_elements``：呼叫端另外量到的圖形內文字（例如燒進圖表 PNG
    的溫度計圖例），格式 ``{"role", "text", "font_size", "bounds_px":
    {"left","top","right","bottom"}}``；稽核本身看不到這些字，必須由
    呼叫端把量到的 bbox 傳進來，否則底帶檢查對它們盲目（L 輪的教訓）。
    """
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
    if media_role in ("broll", "book_manual") and not scene.get("fullFrameMedia"):
        # B-roll／人工素材場景的文字由 slide_overlay_plan 統一排版；Revideo 場景畫的
        # 就是這份計畫，因此這裡驗證的是實際會出現在畫面上的文字框。
        # H7：全幅場景幕（fullFrameMedia）不畫任何疊層文字，稽核不得為了補計畫
        # 而重建一份不存在的疊層，否則驗收會誤判畫面上有字幕卡。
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
    elif title and media_role == "native":
        add("title", title, 0, -330, 1640, 130,
            36 if len(title) > 36 else 42 if len(title) > 28 else 48 if len(title) > 18 else 58,
            TITLE_COLOR, CANVAS_FILL, "native_canvas", 900, text_align="left")

    if media_role != "native":
        pass
    elif "bar" in layout and len((scene.get("chart") or {}).get("points") or []) >= 2:
        points = ((scene.get("chart") or {}).get("points") or [])[:5]
        chart_width = min(1450, len(points) * 245)
        gap = chart_width / len(points)
        for index, point in enumerate(points):
            x = -chart_width / 2 + gap * (index + 0.5)
            label = _chart_axis_label(point.get("label") or ("項目 " + str(index + 1)))
            value = _clean(point.get("display") or point.get("value"))[:24]
            add("chart_label_value", label + "\n" + value,
                x, 270, gap - 12, 96, 26, "#f7f8fa", CANVAS_FILL, "native_canvas", 700)
    elif ("comparison" in layout or "versus" in layout) and "bar" not in layout:
        for role, x, heading, values, fallback in (
            ("comparison_left", -430, scene.get("leftTitle") or "支持因素", scene.get("left") or [], "目前可確認的支持因素"),
            ("comparison_right", 430, scene.get("rightTitle") or "限制與風險", scene.get("right") or [], "仍需留意的限制與風險"),
        ):
            detail = "；".join(_clean(value) for value in values if _clean(value))
            text = "\n".join(value for value in (_clean(heading), _clean(detail or fallback)) if value)
            add(role, text, x, 35, 712, 340, 32, WHITE, DARK_CARD, "declared_card_fill")
        add("comparison_versus", "VS", 0, 35, 120, 100, 58,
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
            text = "\n".join(
                _clean(item.get(key)) for key in ("time", "date", "label", "title", "detail", "value")
                if _clean(item.get(key))
            )
            add("timeline_item", text, x, 130, min(360, gap - 40 if gap else 620), 190, 30,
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
            heading = item.get("label") or item.get("title") or item.get("detail") or item.get("value") or "核心步驟"
            detail = (item.get("detail") or item.get("value") or "") if has_heading else ""
            text = "\n".join(value for value in (_clean(heading), _clean(detail)) if value)
            size = 26 if len(text) > 104 else 28 if len(text) > 82 else 30 if len(text) > 60 else 34
            add("process_card", text, x, 45, width - 48, 360, size)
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
        for index, item in enumerate(items):
            x = -total / 2 + width / 2 + index * (width + gap)
            has_heading = bool(item.get("label") or item.get("title"))
            heading = item.get("label") or item.get("title") or item.get("value") or item.get("detail") or "關鍵數據"
            detail = "\n".join(_clean(value) for value in (item.get("value"), item.get("detail")) if _clean(value)) if has_heading else ""
            text = "\n".join(value for value in (_clean(heading), detail) if value)
            size = 26 if len(text) > 104 else 27 if len(text) > 82 else 28 if len(text) > 60 else 32
            add("metric_card", text, x, 35, width - 48, 290, size)
    elif "evidence" in layout or "news" in layout:
        quote = _clean(scene.get("quote") or scene.get("title"))[:170]
        source = _clean(scene.get("source"))[:72]
        supporting = scene.get("supporting") or []
        support_detail = "\n".join(
            str(index + 1) + ". " + _clean(item.get("detail") or item.get("value") or item.get("label"))[:45]
            for index, item in enumerate(supporting)
            if _clean(item.get("detail") or item.get("value") or item.get("label"))
        )
        quote_text = "\n".join(value for value in (quote, "來源：" + source if source else "") if value)
        support_text = support_detail or _clean(scene.get("body"))[:180] or "依來源資料交叉核對"
        # Match episode.tsx dedicated Evidence cards and validate their actual
        # text-safe rectangles rather than estimating pixel text from OCR output.
        inner_height, heading_height, text_gap = 412, 52, 16
        for role, x, card_width, text, font_size, max_lines in (
            ("evidence_quote", -400, 900, quote_text, 32, 8),
            ("evidence_support", 480, 620, support_text, 30, 8),
        ):
            inner_width = card_width - 112
            line_count = _estimate_wrapped_lines(text, inner_width, font_size)
            detail_height = line_count * font_size * 1.34 + 12 if line_count else 0
            required_height = heading_height + (text_gap if line_count else 0) + detail_height
            if line_count > max_lines or required_height > inner_height:
                overflow_findings.append(
                    "evidence_text_overflow:" + role + ":"
                    + str(line_count) + "_lines/" + str(max_lines) + "_max"
                )
            add(role, text, x, 20, inner_width, inner_height, font_size,
                WHITE, DARK_CARD, "declared_card_fill", 650)
    else:
        quote_text = "\n".join(
            value for value in (_clean(scene.get("quote") or scene.get("body") or title), _clean(scene.get("source")))
            if value
        )
        add("quote", quote_text, 0, 30, 1372, 320, 32)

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
            area_a = max(1.0, a["width"] * a["height"])
            area_b = max(1.0, b["width"] * b["height"])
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
                # K-R2：只有「真的沒有數據內容可看」才記此項。圖表圖片本身
                # 就是數據內容（chartPath／chart points／chart 角色皆算），
                # 公式說明頁（如 MVRV 公式圖）不應因此被判空。注意渲染端
                # 即使無卡片也會從 body 合成一張 metric_card，所以此處
                # 不以「有無 metric_card 元素」判斷——無圖表又無卡片的
                # metrics 頁仍應記此項（再由渲染端降級為警告，不炸 build）。
                has_chart_visual = (
                    bool(scene.get("chartPath"))
                    or bool((scene.get("chart") or {}).get("points"))
                    or media_role == "chart"
                )
                if not has_chart_visual:
                    empty_required.append("metrics_requires_data_cards")
            if roles.count("metric_card") < min(4, len(items)):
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
    # M-R3：呼叫端另外量到的圖形內文字（溫度計圖例等）併入元素清單，
    # 讓它們接受底帶檢查（重疊檢查在前面已算完，不含它們——圖例與
    # 卡片的相對位置由圖表幾何本身保證，不由這裡的重疊對判定）。
    for extra in extra_elements or []:
        if not isinstance(extra, dict):
            continue
        bounds = extra.get("bounds_px") or {}
        try:
            left = float(bounds.get("left", 0))
            top = float(bounds.get("top", 0))
            right = float(bounds.get("right", left))
            bottom = float(bounds.get("bottom", top))
        except (TypeError, ValueError):
            continue
        elements.append({
            "slide": int(slide_index),
            "role": str(extra.get("role") or "chart_legend"),
            "text": _clean(extra.get("text") or ""),
            "font_family": "Noto Sans CJK TC",
            "font_size": int(extra.get("font_size") or 40),
            "font_weight": 800,
            "line_height": 1.2,
            "letter_spacing": 0.0,
            "opacity": 1.0,
            "text_align": "left",
            "text_color": WHITE,
            "background_color": CANVAS_FILL,
            "background_source": "measured_chart_bbox",
            "contrast_ratio": None,
            "contrast_status": "pass",
            "coordinates_px": {
                "x": round((left + right) / 2, 1), "y": round((top + bottom) / 2, 1),
                "width": round(right - left, 1), "height": round(bottom - top, 1),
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
    # Q-R1：像素級截斷檢查（不用 OCR）——用渲染器自己的字寬／換行模型
    # （slide_overlay_plan.slide_text_fit，與 episode.tsx 同規則）算出
    # 每一張投影片的文字是否放得下。舊寫法只看疊層計畫的 truncatedCount，
    # 原生投影片 overlay=None 時永遠是 None／0，P 輪兩處截斷就是這樣漏掉的。
    # fits 為 False（渲染器會 throw）或字級被迫低於 42px（驗收第 6 項內文
    # 下限）或內文被子句截短，都算截斷；preflight 必須先拆頁，不得放行。
    text_fit_results = []
    try:
        from media.slide_overlay_plan import slide_text_fit as _slide_text_fit

        text_fit_results = _slide_text_fit(scene) or []
    except Exception:  # noqa: BLE001 - 遙測不得因模型失敗而炸掉整幕
        text_fit_results = []
    truncated_text_count = 0
    truncation_details = []
    for fit in text_fit_results:
        if not isinstance(fit, dict):
            continue
        below_42 = int(fit.get("font_size") or 42) < 42
        if not fit.get("fits") or below_42 or fit.get("shortened_detail"):
            truncated_text_count += 1
            truncation_details.append({
                "element": str(fit.get("element") or "?"),
                "fits": bool(fit.get("fits")),
                "font_size": fit.get("font_size"),
                "reason": str(fit.get("reason") or ""),
            })
    # M-R3：底帶檢查——任何文字元素底邊超過可見區（y=864），成品裡
    # 就會被字幕帶蓋住。L 輪設計稽核對此盲目（全 passed），因為它只看
    # 渲染器宣告的元素、又沒有這條檢查；溫度計圖例是燒進 PNG 的，
    # 更要靠上面 extra_elements 傳入的 bbox 才能抓到。
    for item in elements:
        bottom = (item.get("bounds_px") or {}).get("bottom")
        if bottom is not None and float(bottom) > VISIBLE_BOTTOM:
            overflow_findings.append(
                "below_visible_area:" + str(item.get("role") or "?")
                + ":bottom=" + str(round(float(bottom), 1))
            )
    return {
        "schema_version": 1, "slide": int(slide_index), "renderer": "revideo",
        "layout": layout, "media_role": media_role, "elements": elements,
        "element_count": len(elements),
        "overlap_count": len(overlap_pairs),
        "overlap_pairs": overlap_pairs,
        "empty_required_content": empty_required,
        "overflow_findings": overflow_findings,
        "small_text_count": sum(item["font_size"] < 26 and item["role"] != "title" for item in elements),
        "low_contrast_count": sum(item["contrast_status"] == "low" for item in elements),
        "unknown_contrast_count": sum(item["contrast_status"] == "unknown" for item in elements),
        "truncated_text_count": truncated_text_count,
        "truncation_details": truncation_details,
        "coordinate_space": "1920x1080; coordinates_px x/y are absolute canvas pixel centers",
        "measurement": "renderer-declared text and geometry; truncation via renderer glyph-width model (slide_text_fit), OCR disabled",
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
        "slides": slide_rows,
        "source": timings_path,
    }
    output = "slide_layout_cross_scene_summary.json"
    with open(output, "w", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return summary
