"""Validated, backwards-compatible visual design schema for daily slides."""
import html
import re

LAYOUT_TYPES = {"quote_impact", "versus_split", "news_highlight", "metric_cards", "process_flow", "timeline", "bar_comparison", "metric_spotlight"}
LEGACY_LAYOUTS = {
    "impact_quote":"quote_impact", "versus_clash":"versus_split",
    "chart_spotlight":"metric_cards", "timeline_steps":"timeline",
    "process_flow":"process_flow", "hero":"quote_impact",
    "summary":"quote_impact", "compare":"versus_split",
    # Daily maps these semantic layouts to shared-story hints before rendering.
    # Accept every alias here or the renderer silently collapses them to quote cards.
    "process":"process_flow", "comparison":"versus_split",
    "quote":"quote_impact", "data":"metric_cards",
    "metrics":"metric_cards", "evidence":"news_highlight",
}
RENDER_LAYOUTS = {"quote_impact":"impact_quote","versus_split":"versus_clash","news_highlight":"news_highlight","metric_cards":"metric_cards","process_flow":"process_flow","timeline":"timeline_visual","bar_comparison":"bar_comparison","metric_spotlight":"metric_spotlight"}

# 一張投影片一個主張：畫面同時出現的數字上限為 3 個，其餘數字隨旁白
# 依序浮現，不再一次擠在同一頁。內文字體下限 42px（1920 寬），寧可刪字
# 不要把字縮到 42px 以下。
MAX_VISIBLE_NUMBERS_PER_SLIDE = 3
MIN_BODY_FONT_PX = 42
MIN_TITLE_FONT_PX = 48
_NUMBER_PATTERN = re.compile(r"\$?\d[\d,]*(?:\.\d+)?%?")

def count_visible_numbers(design):
    """Count distinct numbers visible on one slide (cards, points, body text).

    Numbers drawn ON a chart (bars, range-chart boundaries, chart values)
    are chart graphics, not slide text: a reader reads them off the graphic
    the way they read an axis, so they do not count toward the 3-number cap.
    A 4-zone teaching chart (e.g. MVRV cold-hot ranges) therefore keeps its
    boundaries on the bar while the slide text stays within the cap.
    """
    elements = design.get("visual_elements") if isinstance(design, dict) else {}
    elements = elements if isinstance(elements, dict) else {}
    texts = []
    for key in ("quote", "headline", "excerpt", "takeaway", "body", "detail", "value"):
        value = elements.get(key)
        if isinstance(value, str):
            texts.append(value)
    for key in ("supporting_points", "left_points", "right_points"):
        for item in elements.get(key) or []:
            if isinstance(item, str):
                texts.append(item)
    for card in elements.get("cards") or []:
        if isinstance(card, dict):
            for field in ("label", "value", "trend", "detail"):
                if isinstance(card.get(field), str):
                    texts.append(card[field])
    # Deliberately NOT scanned: "chart", "range_chart", "bars" — their
    # numbers are chart graphics (see module docstring above).
    seen = set()
    for text in texts:
        for match in _NUMBER_PATTERN.findall(text):
            seen.add(match.strip("$").replace(",", ""))
    return len(seen)


def audit_slide_density(design):
    """One claim per slide: at most MAX_VISIBLE_NUMBERS_PER_SLIDE numbers on screen."""
    number_count = count_visible_numbers(design)
    passed = number_count <= MAX_VISIBLE_NUMBERS_PER_SLIDE
    return {
        "number_count": number_count,
        "max_allowed": MAX_VISIBLE_NUMBERS_PER_SLIDE,
        "passed": passed,
        "claim": "一張投影片一個主張，畫面最多 3 個數字" if passed else "畫面數字超過 3 個，請拆分投影片或改由旁白依序帶出",
        "action": None if passed else "split_slide_or_move_numbers_to_narration",
    }


def audit_body_font_floor(font_sizes):
    """Body text must stay at or above MIN_BODY_FONT_PX; trim copy instead of shrinking.

    ``font_sizes`` is an iterable of (role, font_size_px) pairs. Returns the
    list of violations; an empty list means every body-sized text passes.
    """
    violations = []
    for role, size in font_sizes or []:
        if str(role or "").lower() == "title":
            floor = MIN_TITLE_FONT_PX
        else:
            floor = MIN_BODY_FONT_PX
        if size is not None and float(size) < floor:
            violations.append({
                "role": role, "font_size_px": size, "floor_px": floor,
                "action": "trim_copy_do_not_shrink",
            })
    return violations

def _text(value, limit=180):
    """Keep slide copy within its visual budget without silently cutting mid-sentence."""
    cleaned = re.sub(r"\s+", " ", str(value or "")).strip()
    limit = max(1, int(limit))
    if len(cleaned) <= limit:
        return cleaned
    candidate = cleaned[:limit]
    # Prefer the last complete sentence/phrase in the available space.
    boundaries = [candidate.rfind(mark) for mark in "。！？；："]
    boundary = max(boundaries)
    if boundary >= max(12, int(limit * 0.55)):
        return candidate[:boundary + 1].rstrip()
    # If the source has no sentence boundary, show an explicit continuation
    # marker rather than presenting an arbitrary cut as a complete statement.
    safe = candidate[:max(1, limit - 1)].rstrip()
    return safe + "…"

def _items(value, limit=4, item_limit=120):
    if not isinstance(value, list): return []
    result = []
    for item in value:
        value = _text(item, item_limit)
        if value and value not in result: result.append(value)
        if len(result) >= limit: break
    return result

def normalize_slide_design(slide, index=1):
    """Validate LLM visual fields; malformed/missing fields fall back safely."""
    source = slide if isinstance(slide, dict) else {}
    requested = _text(source.get("layout_type"), 32).lower()
    explicit_layout_type = requested in LAYOUT_TYPES and source.get("_layout_type_explicit") is not False
    legacy = _text(source.get("layout"), 32).lower()
    if not explicit_layout_type:
        requested = LEGACY_LAYOUTS.get(
            legacy,
            legacy if legacy in LAYOUT_TYPES else
            "metric_cards" if (source.get("chart") or source.get("chart_type") or source.get("chart_path"))
            else "quote_impact",
        )
    raw = source.get("visual_elements")
    raw = raw if isinstance(raw, dict) else {}
    elements = {}
    if requested == "quote_impact":
        quote = _text(raw.get("quote") or raw.get("headline") or source.get("overlay_text"), 220)
        points = _items(raw.get("supporting_points") or source.get("highlights"), 3)
        if quote: elements["quote"] = quote
        if points: elements["supporting_points"] = points
        elements["speaker_tag"] = _text(raw.get("speaker_tag"), 24)
        elements["asset_tag"] = _text(raw.get("asset_tag"), 24)
    elif requested == "versus_split":
        left = _items(raw.get("left_points"), 3)
        right = _items(raw.get("right_points"), 3)
        if not left and source.get("compare_positive"): left = [_text(source["compare_positive"])]
        if not right and source.get("compare_risk"): right = [_text(source["compare_risk"])]
        elements = {"left_title":_text(raw.get("left_title") or source.get("compare_positive_label") or "支持論點",48),"left_points":left,"right_title":_text(raw.get("right_title") or source.get("compare_risk_label") or "反方檢驗",48),"right_points":right}
    elif requested == "process_flow":
        raw_steps = raw.get("steps") if isinstance(raw.get("steps"), list) else None
        if not raw_steps:
            raw_steps = source.get("flow_steps") if isinstance(source.get("flow_steps"), list) else None
        if not raw_steps:
            raw_steps = source.get("highlights") if isinstance(source.get("highlights"), list) else []
        if not raw_steps and isinstance(source.get("highlights"), str):
            raw_steps = source.get("highlights").splitlines()
        if not raw_steps:
            body = _text(source.get("body"), 1000)
            raw_steps = [
                part.strip() for part in re.split(r"(?:\\n|[；;→]|->|(?<=[。！？]))", body)
                if part.strip()
            ]
            if len(raw_steps) < 2 and re.search(r"第一步|第二步|接著|最後|然後", body):
                raw_steps = [part.strip() for part in re.split(r"[，,]", body) if part.strip()]
        steps = []
        for item in raw_steps[:4]:
            if isinstance(item, dict):
                label = _text(item.get("label") or item.get("title") or item.get("step"), 36)
                detail = _text(item.get("detail") or item.get("body") or item.get("description"), 150)
            else:
                text = _text(item, 180)
                label, detail = "", text
                for separator in ("｜", "：", "->", "→"):
                    if separator in text:
                        parts = text.split(separator, 1)
                        if parts[0].strip() and parts[1].strip():
                            label, detail = _text(parts[0], 36), _text(parts[1], 150)
                            break
                if not label:
                    label = f"步驟 {len(steps) + 1}"
            if label or detail:
                steps.append({"label": label or f"步驟 {len(steps) + 1}", "detail": detail})
        if len(steps) < 2:
            requested = "quote_impact"
            quote = _text(raw.get("quote") or raw.get("headline") or source.get("title") or source.get("body"), 220)
            points = _items(source.get("highlights"), 3)
            if quote:
                elements = {"quote": quote, "supporting_points": points,
                            "speaker_tag": "", "asset_tag": ""}
        else:
            elements = {"steps": steps[:4]}
    elif requested == "timeline":
        raw_events = raw.get("events") if isinstance(raw.get("events"), list) else []
        events = []
        for item in raw_events[:4]:
            if not isinstance(item, dict):
                continue
            event = {"time": _text(item.get("time") or item.get("date"), 32),
                     "title": _text(item.get("title") or item.get("label"), 64),
                     "detail": _text(item.get("detail") or item.get("description"), 140)}
            if event["title"] and (event["time"] or event["detail"]):
                events.append(event)
        if len(events) < 2:
            requested = "quote_impact"
            elements = {"quote": _text(raw.get("quote") or source.get("title"), 220),
                        "supporting_points": _items(source.get("highlights"), 3),
                        "speaker_tag": "", "asset_tag": ""}
        else:
            elements = {"events": events}
    elif requested == "bar_comparison":
        raw_bars = raw.get("bars") if isinstance(raw.get("bars"), list) else []
        bars = []
        for item in raw_bars[:4]:
            if not isinstance(item, dict):
                continue
            raw_value = item.get("value")
            match = re.fullmatch(
                r"\s*[$€£]?\s*([+-]?(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+))\s*([kmb])?\s*%?\s*",
                str(raw_value or ""), flags=re.I,
            )
            if not match:
                continue
            numeric = float(match.group(1).replace(",", ""))
            multiplier = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000}.get(
                (match.group(2) or "").lower(), 1
            )
            numeric *= multiplier
            if not (numeric == numeric and abs(numeric) != float("inf")):
                continue
            bars.append({"label": _text(item.get("label"), 42), "value": _text(raw_value, 32),
                         "numeric_value": numeric, "unit": _text(item.get("unit"), 16),
                         "period": _text(item.get("period"), 48),
                         "detail": _text(item.get("detail"), 80)})
        units = {item["unit"] for item in bars}
        periods = {item["period"] for item in bars}
        if (len(bars) < 2 or len(units) != 1 or not next(iter(units), "")
                or len(periods) != 1 or not next(iter(periods), "")
                or not all(item["label"] for item in bars)):
            requested = "quote_impact"
            elements = {"quote": _text(raw.get("quote") or source.get("title"), 220),
                        "supporting_points": _items(source.get("highlights"), 3),
                        "speaker_tag": "", "asset_tag": ""}
        else:
            elements = {"bars": bars}
    elif requested == "metric_spotlight":
        metric_rows = source.get("metrics") if isinstance(source.get("metrics"), list) else []
        primary_metric = metric_rows[0] if metric_rows and isinstance(metric_rows[0], dict) else {}
        elements = {
            "label": _text(raw.get("label") or primary_metric.get("label"), 64),
            "value": _text(raw.get("value") or primary_metric.get("value"), 48),
            "unit": _text(raw.get("unit") or primary_metric.get("unit"), 16),
            "comparison_label": _text(raw.get("comparison_label"), 64),
            "comparison_value": _text(raw.get("comparison_value"), 48),
            "comparison_unit": _text(raw.get("comparison_unit"), 16),
            "context": _text(raw.get("context") or raw.get("takeaway") or primary_metric.get("detail"), 180),
            "period": _text(raw.get("period") or primary_metric.get("period"), 48),
        }
        if not elements["label"] or not elements["value"]:
            requested = "quote_impact"
            elements = {"quote": _text(raw.get("quote") or source.get("title"), 220),
                        "supporting_points": _items(source.get("highlights"), 3),
                        "speaker_tag": "", "asset_tag": ""}
    elif requested == "news_highlight":
        elements = {"source":_text(raw.get("source") or source.get("label"),80),"headline":_text(raw.get("headline") or source.get("title"),160),"excerpt":_text(raw.get("excerpt") or raw.get("summary") or source.get("body"),420),"takeaway":_text(raw.get("takeaway") or source.get("overlay_text"),180)}
    else:
        raw_cards = raw.get("cards") if isinstance(raw.get("cards"), list) else []
        if not raw_cards and isinstance(source.get("metrics"), list):
            raw_cards = source.get("metrics")
        cards = []
        for item in raw_cards[:3]:
            if not isinstance(item, dict): continue
            card = {"label":_text(item.get("label"),42),"value":_text(item.get("value"),48),"trend":_text(item.get("trend"),48),"detail":_text(item.get("detail") or item.get("description"),100)}
            if card["label"] or card["value"]: cards.append(card)
        if not cards:
            labels, values, trends = _items(raw.get("labels"),3,42), _items(raw.get("values"),3,48), _items(raw.get("trends"),3,48)
            cards = [{"label":label,"value":values[i] if i < len(values) else "","trend":trends[i] if i < len(trends) else "","detail":""} for i,label in enumerate(labels)]
        elements["cards"] = cards[:3]
    keywords = _items(source.get("highlight_keywords"),3,32) or _items(source.get("emphasis_words"),3,32) or _items(source.get("highlights"),3,32)
    if not keywords and _text(source.get("title"),32):
        keywords = [_text(source.get("title"),32)]
    preserved_legacy = legacy if (not explicit_layout_type and legacy in {"impact_quote", "versus_clash", "chart_spotlight", "timeline_steps"}) else ""
    render_layout = preserved_legacy or RENDER_LAYOUTS[requested]
    if not explicit_layout_type and not preserved_legacy and requested == "metric_cards":
        render_layout = "chart_spotlight"
    design = {"layout_type":requested,"layout":render_layout,"highlight_keywords":keywords,"visual_elements":elements,"_layout_type_explicit":explicit_layout_type}
    design["density_audit"] = audit_slide_density(design)
    return design

def _highlight(value, keywords):
    result = html.escape(_text(value))
    for keyword in sorted(keywords or [], key=len, reverse=True):
        token = html.escape(keyword)
        if token: result = re.sub(re.escape(token), lambda match: '<mark class="news-marker">' + match.group(0) + "</mark>", result, flags=re.I)
    return result

def build_process_flow_markup(elements, keywords):
    steps = elements.get("steps") if isinstance(elements, dict) else []
    steps = steps if isinstance(steps, list) else []
    nodes = []
    for index, item in enumerate(steps[:4], 1):
        if not isinstance(item, dict):
            continue
        label = _highlight(item.get("label") or f"步驟 {index}", keywords)
        detail = _highlight(item.get("detail"), keywords)
        detail_markup = '<p class="process-flow-detail">' + detail + "</p>" if detail else ""
        nodes.append(
            '<article class="process-flow-node reveal-node" style="--step-idx:' + str(index - 1) + '">'
            '<span class="process-flow-number">' + f"{index:02d}" + "</span>"
            '<div class="process-flow-copy"><strong class="process-flow-label">' + label + "</strong>"
            + detail_markup + "</div></article>"
        )
    if len(nodes) < 2:
        return "", 0
    markup = []
    for index, node in enumerate(nodes):
        if index:
            markup.append('<span class="process-flow-arrow reveal-node" aria-hidden="true">➜</span>')
        markup.append(node)
    return '<section class="content process-flow-layout">' + "".join(markup) + "</section>", len(nodes)


def build_versus_split_markup(elements, keywords):
    left_title = _text(elements.get("left_title") or "左側觀點", 48)
    right_title = _text(elements.get("right_title") or "右側觀點", 48)
    left_points = _items(elements.get("left_points"), 3)
    right_points = _items(elements.get("right_points"), 3)
    if not left_points or not right_points: return "", 0
    left_markup = "".join('<li class="reveal-node">' + _highlight(point, keywords) + "</li>" for point in left_points)
    right_markup = "".join('<li class="reveal-node">' + _highlight(point, keywords) + "</li>" for point in right_points)
    markup = (
        '<section class="content versus-clash-layout" style="display:grid!important;grid-template-columns:minmax(0,1fr) auto minmax(0,1fr)!important;align-items:stretch!important;gap:24px!important;"><article class="versus-panel bull"><header class="versus-badge bull-badge">' + html.escape(left_title) + '</header><div class="versus-body"><ul>' + left_markup + '</ul></div></article>'
        '<div class="vs-emblem" aria-hidden="true"><span>VS</span></div>'
        '<article class="versus-panel bear"><header class="versus-badge bear-badge">' + html.escape(right_title) + '</header><div class="versus-body"><ul>' + right_markup + '</ul></div></article></section>'
    )
    return markup, len(left_points) + len(right_points)

def build_timeline_markup(elements, keywords):
    events = elements.get("events") if isinstance(elements, dict) else []
    events = events if isinstance(events, list) else []
    nodes = []
    for index, event in enumerate(events[:4], 1):
        if not isinstance(event, dict):
            continue
        time_label = html.escape(_text(event.get("time"), 32))
        title = _highlight(event.get("title"), keywords)
        detail = _highlight(event.get("detail"), keywords)
        time_markup = '<span class="editorial-timeline-time">' + time_label + "</span>" if time_label else ""
        detail_markup = '<p class="editorial-timeline-detail">' + detail + "</p>" if detail else ""
        nodes.append('<article class="editorial-timeline-event reveal-node">'
            '<span class="editorial-timeline-index">' + f"{index:02d}" + "</span>" + time_markup
            + '<strong class="editorial-timeline-title">' + title + "</strong>" + detail_markup + "</article>")
    if len(nodes) < 2:
        return "", 0
    return '<section class="content editorial-timeline-layout">' + "".join(nodes) + "</section>", len(nodes)


def build_bar_comparison_markup(elements, keywords):
    bars = elements.get("bars") if isinstance(elements, dict) else []
    bars = bars if isinstance(bars, list) else []
    if len(bars) < 2:
        return "", 0
    maximum = max(abs(float(item.get("numeric_value") or 0)) for item in bars[:4]) or 1.0
    nodes = []
    for item in bars[:4]:
        value = float(item.get("numeric_value") or 0)
        width = max(3.0, min(100.0, abs(value) / maximum * 100.0))
        tone = "negative" if value < 0 else "positive"
        label = html.escape(_text(item.get("label"), 42))
        display_value = html.escape(_text(item.get("value"), 32))
        unit = html.escape(_text(item.get("unit"), 16))
        detail = html.escape(" · ".join(part for part in (_text(item.get("period"), 48), _text(item.get("detail"), 80)) if part))
        nodes.append('<article class="comparison-bar-row reveal-node"><div class="comparison-bar-heading"><strong>'
            + label + '</strong><span>' + display_value + unit + '</span></div><div class="comparison-bar-track">'
            + '<i class="' + tone + '" style="--bar-width:' + f"{width:.2f}" + '%"></i></div>'
            + ('<small>' + detail + '</small>' if detail else "") + "</article>")
    return '<section class="content bar-comparison-layout">' + "".join(nodes) + "</section>", len(nodes)


def build_metric_spotlight_markup(elements, keywords):
    if not isinstance(elements, dict):
        return "", 0
    label = html.escape(_text(elements.get("label"), 64))
    value = _highlight(elements.get("value"), keywords)
    unit = html.escape(_text(elements.get("unit"), 16))
    if not label or not _text(elements.get("value"), 48):
        return "", 0
    period = html.escape(_text(elements.get("period"), 48))
    context = _highlight(elements.get("context"), keywords)
    comparison_label = html.escape(_text(elements.get("comparison_label"), 64))
    comparison_value = html.escape(_text(elements.get("comparison_value"), 48))
    comparison_unit = html.escape(_text(elements.get("comparison_unit"), 16))
    comparison = ""
    if comparison_label and comparison_value:
        comparison = '<aside class="metric-spotlight-comparison reveal-node"><span>' + comparison_label + '</span><strong>' + comparison_value + comparison_unit + "</strong></aside>"
    period_markup = '<span class="metric-spotlight-period">' + period + "</span>" if period else ""
    context_markup = '<p class="metric-spotlight-context reveal-node">' + context + "</p>" if context else ""
    markup = '<section class="content metric-spotlight-layout"><div class="metric-spotlight-main reveal-node"><span class="metric-spotlight-label">' + label + '</span><strong class="metric-spotlight-value">' + value + unit + "</strong>" + period_markup + "</div>" + comparison + context_markup + "</section>"
    return markup, 1 + bool(comparison) + bool(context)


def build_news_highlight_markup(elements, keywords):
    source, headline = _text(elements.get("source"),80), _text(elements.get("headline"),160)
    excerpt, takeaway = _text(elements.get("excerpt"),420), _text(elements.get("takeaway"),180)
    if not source or not headline or not excerpt:
        return "", 0
    source_html = '<span class="news-source">' + html.escape(source) + "</span>" if source else ""
    takeaway_html = '<p class="news-takeaway reveal-node">' + _highlight(takeaway,keywords) + "</p>" if takeaway else ""
    headline_html = '<h2 class="reveal-node">' + _highlight(headline,keywords) + "</h2>"
    excerpt_html = '<p class="news-excerpt reveal-node">' + _highlight(excerpt,keywords) + "</p>"
    markup = '<section class="content news-highlight-layout"><article class="news-highlight-card">' + source_html + headline_html + excerpt_html + takeaway_html + "</article></section>"
    return markup, 2 + (1 if takeaway else 0)

def build_metric_cards_markup(elements, keywords):
    cards = elements.get("cards") if isinstance(elements,dict) else []
    cards = cards if isinstance(cards,list) else []
    markup = []
    for card in cards[:3]:
        label, trend = html.escape(_text(card.get("label"),42)), html.escape(_text(card.get("trend"),48))
        value, detail = _highlight(card.get("value"),keywords), _highlight(card.get("detail"),keywords)
        trend_html = '<span class="metric-trend">' + trend + "</span>" if trend else ""
        detail_html = '<p class="metric-detail">' + detail + "</p>" if detail else ""
        markup.append('<article class="metric-card reveal-node"><span class="metric-label">' + label + '</span><strong class="metric-value">' + value + "</strong>" + trend_html + detail_html + "</article>")
    if len(markup) < 2: return "", 0
    columns = 3 if len(markup) == 3 else 2
    return '<section class="content metric-cards-layout" style="display:grid!important;grid-template-columns:repeat(' + str(columns) + ',minmax(0,1fr))!important;align-content:center!important;gap:22px!important;">' + "".join(markup) + "</section>", len(markup)

SLIDE_DESIGN_CSS = """
.process-flow-layout{display:flex;align-items:stretch;justify-content:space-between;gap:12px;padding:12px 4px;width:100%}
.process-flow-node{flex:1 1 0;min-width:0;min-height:260px;padding:22px 20px;border:1px solid rgba(56,189,248,.62);border-top:6px solid #38bdf8;border-radius:16px;background:linear-gradient(155deg,rgba(8,22,42,.96),rgba(13,27,48,.88));box-shadow:0 16px 38px rgba(0,0,0,.38),inset 0 1px 0 rgba(255,255,255,.08);display:flex;flex-direction:column;gap:18px;justify-content:flex-start;animation:heroPop calc(var(--pace)*1.5) cubic-bezier(.16,1,.3,1) both;animation-delay:calc(var(--step-idx)*var(--pace)*.8);transition:transform .35s cubic-bezier(.16,1,.3,1),box-shadow .35s ease}
.process-flow-node.is-active{transform:translateY(-4px);box-shadow:0 22px 48px rgba(0,0,0,.46),0 0 26px rgba(56,189,248,.22),inset 0 1px 0 rgba(255,255,255,.16)}
.process-flow-number{display:flex;align-items:center;justify-content:center;width:54px;height:54px;border-radius:50%;background:radial-gradient(circle at 30% 30%,rgba(56,189,248,.48),rgba(14,116,144,.32));border:1px solid rgba(56,189,248,.82);box-shadow:0 0 18px rgba(56,189,248,.28);color:#e0f2fe;font-size:24px;font-weight:950;font-variant-numeric:tabular-nums}
.process-flow-label{display:block;color:#fff;font-size:clamp(19px,1.25vw,25px);line-height:1.3;font-weight:900}
.process-flow-detail{margin:10px 0 0;color:#dbeafe;font-size:clamp(16px,1.05vw,21px);line-height:1.48;font-weight:600;overflow-wrap:anywhere}
.process-flow-node:nth-of-type(3n+2){border-top-color:#34d399}.process-flow-node:nth-of-type(3n){border-top-color:#fbbf24}
.process-flow-arrow{flex:0 0 34px;align-self:center;color:#fbbf24;font-size:30px;font-weight:950;text-shadow:0 0 14px rgba(251,191,36,.55);animation:fadeInUp calc(var(--pace)*1.2) ease both}
@media(max-width:1100px){.process-flow-layout{gap:7px}.process-flow-node{padding:14px 12px}.process-flow-arrow{flex-basis:22px;font-size:22px}}
.news-highlight-layout{display:flex;align-items:center;justify-content:center}
.news-highlight-card{width:100%;max-width:1500px;padding:34px 42px;border:1px solid rgba(56,189,248,.62);border-left:10px solid #38bdf8;background:linear-gradient(120deg,rgba(8,22,42,.94),rgba(17,30,50,.82));box-shadow:0 18px 48px rgba(0,0,0,.32);text-align:left}
.news-source{display:inline-block;margin-bottom:16px;padding:7px 14px;border-radius:5px;color:#bae6fd;background:rgba(14,116,144,.28);font-size:20px;font-weight:800}
.news-highlight-card h2{margin:0 0 18px;color:#fff;font-size:clamp(34px,2.5vw,42px);line-height:1.28;font-weight:900}
.news-excerpt{margin:0;color:#e2e8f0;font-size:clamp(25px,1.8vw,30px);line-height:1.45;font-weight:650}
.news-takeaway{margin:20px 0 0;padding:14px 18px;color:#fef3c7;background:rgba(120,83,9,.28);border-left:6px solid #fbbf24;font-size:clamp(23px,1.6vw,27px);font-weight:850}
.news-marker{color:#fff7cc;background:linear-gradient(transparent 55%,rgba(234,179,8,.78) 55%);background-size:0% 100%;padding:0 .04em}
.slide-stage .news-highlight-layout .reveal-node.is-active .news-marker{animation:markerSweep .72s ease-out forwards}
@keyframes markerSweep{to{background-size:100% 100%}}
.metric-cards-layout{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:22px;align-content:center}
/* Reserve a real bottom safe area: the active card may stretch to the grid row height. */
.metric-cards-layout{padding:0 0 20px;box-sizing:border-box}
.metric-card{min-width:0;min-height:190px;padding:22px 26px;border:1px solid rgba(56,189,248,.56);border-top:6px solid #38bdf8;border-radius:14px;background:linear-gradient(145deg,rgba(8,24,45,.96),rgba(15,23,42,.88));box-shadow:0 16px 38px rgba(0,0,0,.38),inset 0 1px 0 rgba(255,255,255,.08);display:flex;flex-direction:column;justify-content:center;gap:10px;transition:transform .35s cubic-bezier(.16,1,.3,1),box-shadow .35s ease}
.metric-card.is-active{transform:translateY(-4px);box-shadow:0 22px 46px rgba(0,0,0,.48),0 0 28px rgba(251,191,36,.22)}
.metric-label{color:#bae6fd;font-size:20px;font-weight:800;letter-spacing:.04em}
.metric-value{color:#fff;font-size:clamp(40px,3.2vw,60px);line-height:1.05;font-weight:950;font-variant-numeric:tabular-nums;text-shadow:0 4px 22px rgba(56,189,248,.24)}
.metric-trend{color:#fbbf24;font-size:21px;font-weight:850}
.metric-detail{margin:0;color:#cbd5e1;font-size:19px;line-height:1.4}
.metric-card:nth-child(2){border-top-color:#34d399}.metric-card:nth-child(3){border-top-color:#fbbf24}.metric-card:nth-child(4){border-top-color:#fb7185}
.editorial-timeline-layout{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));align-items:stretch;gap:18px;width:100%;max-width:100%;min-width:0;box-sizing:border-box;padding:18px 4px}
.editorial-timeline-event{position:relative;min-width:0;max-width:100%;box-sizing:border-box;min-height:280px;padding:24px 20px 22px;border:1px solid rgba(56,189,248,.54);border-top:6px solid #38bdf8;border-radius:18px;background:linear-gradient(155deg,rgba(9,25,46,.97),rgba(15,23,42,.90));box-shadow:0 16px 36px rgba(0,0,0,.36),inset 0 1px 0 rgba(255,255,255,.08);display:flex;flex-direction:column;gap:14px}
.editorial-timeline-event:not(:last-child)::after{content:"";position:absolute;top:48px;right:-20px;width:20px;height:3px;background:linear-gradient(90deg,#fbbf24,#fde68a);box-shadow:0 0 10px rgba(251,191,36,.5);z-index:3}
.editorial-timeline-index{display:grid;place-items:center;width:48px;height:48px;border-radius:50%;background:linear-gradient(135deg,#fbbf24,#f59e0b);box-shadow:0 0 18px rgba(251,191,36,.42);color:#111827;font-size:21px;font-weight:950}
.editorial-timeline-time{color:#7dd3fc;font-size:19px;font-weight:850}
.editorial-timeline-title{display:block;min-width:0;max-width:100%;box-sizing:border-box;color:#fff;font-size:clamp(22px,1.55vw,30px);line-height:1.28;font-weight:950;overflow-wrap:anywhere;word-break:break-word}
.editorial-timeline-detail{min-width:0;max-width:100%;box-sizing:border-box;margin:0;color:#dbeafe;font-size:clamp(17px,1.15vw,22px);line-height:1.48;overflow-wrap:anywhere;word-break:break-word}
.bar-comparison-layout{display:flex;flex-direction:column;justify-content:center;gap:24px;width:100%;max-width:1500px;margin:0 auto;padding:18px 5%}
.comparison-bar-row{min-width:0;padding:16px 20px;border:1px solid rgba(148,163,184,.32);border-radius:14px;background:linear-gradient(135deg,rgba(8,22,42,.90),rgba(15,23,42,.82));box-shadow:0 12px 30px rgba(0,0,0,.32)}
.comparison-bar-heading{display:flex;justify-content:space-between;align-items:baseline;gap:20px;margin-bottom:12px;color:#e2e8f0;font-size:clamp(19px,1.35vw,25px)}
.comparison-bar-heading strong{font-weight:900}.comparison-bar-heading span{color:#fff;font-size:clamp(24px,1.8vw,34px);font-weight:950;font-variant-numeric:tabular-nums}
.comparison-bar-track{height:24px;border-radius:99px;background:rgba(71,85,105,.48);overflow:hidden;box-shadow:inset 0 2px 6px rgba(0,0,0,.4)}
.comparison-bar-track i{display:block;width:var(--bar-width);height:100%;border-radius:99px;transform-origin:left center;transform:scaleX(0)}
.comparison-bar-track i.positive{background:linear-gradient(90deg,#0f766e,#34d399,#a7f3d0);box-shadow:0 0 18px rgba(52,211,153,.42)}.comparison-bar-track i.negative{background:linear-gradient(90deg,#9f1239,#fb7185,#fecdd3);box-shadow:0 0 18px rgba(251,113,133,.42)}
.comparison-bar-row small{display:block;margin-top:8px;color:#94a3b8;font-size:16px}
@keyframes comparisonBarGrow{from{transform:scaleX(.02)}to{transform:scaleX(1)}}
.metric-spotlight-layout{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(260px,.7fr);grid-template-rows:auto auto;align-items:center;gap:20px 34px;width:100%;padding:20px 5%}
.metric-spotlight-main{grid-row:span 2;display:flex;flex-direction:column;align-items:flex-start;justify-content:center;min-height:310px;padding:28px 36px;border-left:9px solid #fbbf24;background:linear-gradient(110deg,rgba(15,23,42,.94),rgba(8,22,42,.55))}
.metric-spotlight-label{color:#7dd3fc;font-size:clamp(21px,1.5vw,28px);font-weight:900}
.metric-spotlight-value{display:block;margin:18px 0;color:#fff;font-size:clamp(64px,6.2vw,112px);line-height:1;font-weight:950;letter-spacing:-.04em;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.metric-spotlight-period{color:#94a3b8;font-size:18px;font-weight:750}
.metric-spotlight-comparison{display:flex;flex-direction:column;justify-content:center;gap:10px;min-height:130px;padding:24px;border:1px solid rgba(56,189,248,.48);border-radius:16px;background:rgba(8,22,42,.88)}
.metric-spotlight-comparison span{color:#bae6fd;font-size:19px;font-weight:800}.metric-spotlight-comparison strong{color:#34d399;font-size:clamp(34px,2.8vw,50px);font-weight:950}
.metric-spotlight-context{margin:0;padding:22px 24px;border-left:5px solid #38bdf8;color:#e2e8f0;background:rgba(15,23,42,.82);font-size:clamp(19px,1.35vw,25px);line-height:1.45;font-weight:700}
@media(max-width:1100px){.editorial-timeline-layout{grid-template-columns:repeat(2,minmax(0,1fr))}.editorial-timeline-event{min-height:210px}.editorial-timeline-event:nth-child(2)::after{display:none}.metric-spotlight-layout{grid-template-columns:minmax(0,1fr) minmax(220px,.7fr)}.metric-spotlight-value{font-size:clamp(52px,6vw,82px)}}
@media(max-width:700px){.editorial-timeline-layout{grid-template-columns:1fr 1fr;gap:10px}.editorial-timeline-event{padding:14px;min-height:180px}.editorial-timeline-event::after{display:none}.metric-spotlight-layout{grid-template-columns:1fr}.metric-spotlight-main{grid-row:auto;min-height:210px}.metric-spotlight-context{grid-column:1}}
"""
