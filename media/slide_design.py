"""Validated, backwards-compatible visual design schema for daily slides."""
import html
import re

LAYOUT_TYPES = {"quote_impact", "versus_split", "news_highlight", "metric_cards", "process_flow"}
LEGACY_LAYOUTS = {"impact_quote":"quote_impact","versus_clash":"versus_split","chart_spotlight":"metric_cards","timeline_steps":"quote_impact","process_flow":"process_flow","hero":"quote_impact","summary":"quote_impact","compare":"versus_split"}
RENDER_LAYOUTS = {"quote_impact":"impact_quote","versus_split":"versus_clash","news_highlight":"news_highlight","metric_cards":"metric_cards","process_flow":"process_flow"}

def _text(value, limit=180):
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]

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
        requested = LEGACY_LAYOUTS.get(legacy, "metric_cards" if (source.get("chart") or source.get("chart_type") or source.get("chart_path")) else "quote_impact")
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
    elif requested == "news_highlight":
        elements = {"source":_text(raw.get("source") or source.get("label"),80),"headline":_text(raw.get("headline") or source.get("title"),160),"excerpt":_text(raw.get("excerpt") or raw.get("summary") or source.get("body"),420),"takeaway":_text(raw.get("takeaway") or source.get("overlay_text"),180)}
    else:
        raw_cards = raw.get("cards") if isinstance(raw.get("cards"), list) else []
        cards = []
        for item in raw_cards[:4]:
            if not isinstance(item, dict): continue
            card = {"label":_text(item.get("label"),42),"value":_text(item.get("value"),48),"trend":_text(item.get("trend"),48),"detail":_text(item.get("detail") or item.get("description"),100)}
            if card["label"] or card["value"]: cards.append(card)
        if not cards:
            labels, values, trends = _items(raw.get("labels"),4,42), _items(raw.get("values"),4,48), _items(raw.get("trends"),4,48)
            cards = [{"label":label,"value":values[i] if i < len(values) else "","trend":trends[i] if i < len(trends) else "","detail":""} for i,label in enumerate(labels)]
        elements["cards"] = cards[:4]
    keywords = _items(source.get("highlight_keywords"),3,32) or _items(source.get("emphasis_words"),3,32) or _items(source.get("highlights"),3,32)
    if not keywords and _text(source.get("title"),32):
        keywords = [_text(source.get("title"),32)]
    preserved_legacy = legacy if (not explicit_layout_type and legacy in {"impact_quote", "versus_clash", "chart_spotlight", "timeline_steps"}) else ""
    render_layout = preserved_legacy or RENDER_LAYOUTS[requested]
    if not explicit_layout_type and not preserved_legacy and requested == "metric_cards":
        render_layout = "chart_spotlight"
    return {"layout_type":requested,"layout":render_layout,"highlight_keywords":keywords,"visual_elements":elements,"_layout_type_explicit":explicit_layout_type}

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
    for card in cards[:4]:
        label, trend = html.escape(_text(card.get("label"),42)), html.escape(_text(card.get("trend"),48))
        value, detail = _highlight(card.get("value"),keywords), _highlight(card.get("detail"),keywords)
        trend_html = '<span class="metric-trend">' + trend + "</span>" if trend else ""
        detail_html = '<p class="metric-detail">' + detail + "</p>" if detail else ""
        markup.append('<article class="metric-card reveal-node"><span class="metric-label">' + label + '</span><strong class="metric-value">' + value + "</strong>" + trend_html + detail_html + "</article>")
    if len(markup) < 2: return "", 0
    return '<section class="content metric-cards-layout" style="display:grid!important;grid-template-columns:repeat(2,minmax(0,1fr))!important;align-content:center!important;gap:22px!important;">' + "".join(markup) + "</section>", len(markup)

SLIDE_DESIGN_CSS = """
.process-flow-layout{display:flex;align-items:stretch;justify-content:space-between;gap:12px;padding:12px 4px;width:100%}
.process-flow-node{flex:1 1 0;min-width:0;min-height:260px;padding:22px 20px;border:1px solid rgba(56,189,248,.58);border-top:6px solid #38bdf8;border-radius:16px;background:rgba(8,22,42,.94);display:flex;flex-direction:column;gap:18px;justify-content:flex-start;animation:heroPop calc(var(--pace)*1.5) cubic-bezier(.16,1,.3,1) both;animation-delay:calc(var(--step-idx)*var(--pace)*.8)}
.process-flow-number{display:flex;align-items:center;justify-content:center;width:54px;height:54px;border-radius:50%;background:rgba(14,116,144,.35);border:1px solid rgba(56,189,248,.75);color:#bae6fd;font-size:24px;font-weight:950;font-variant-numeric:tabular-nums}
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
.metric-card{min-width:0;min-height:190px;padding:22px 26px;border:1px solid rgba(56,189,248,.52);border-top:6px solid #38bdf8;background:linear-gradient(145deg,rgba(8,24,45,.94),rgba(15,23,42,.84));box-shadow:0 12px 34px rgba(0,0,0,.28);display:flex;flex-direction:column;justify-content:center;gap:10px}
.metric-label{color:#bae6fd;font-size:20px;font-weight:800;letter-spacing:.04em}
.metric-value{color:#fff;font-size:clamp(40px,3.2vw,60px);line-height:1.05;font-weight:950;font-variant-numeric:tabular-nums}
.metric-trend{color:#fbbf24;font-size:21px;font-weight:850}
.metric-detail{margin:0;color:#cbd5e1;font-size:19px;line-height:1.4}
.metric-card:nth-child(2){border-top-color:#34d399}.metric-card:nth-child(3){border-top-color:#fbbf24}.metric-card:nth-child(4){border-top-color:#fb7185}
"""
