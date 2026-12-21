"""Mini Story JSON schema normalization and safe text cleanup."""

import json
import re

import presentation
from scripts.text import clean_slide_text
from media.storyboard import normalize_scene


MAX_LINES_PER_SLIDE = 4
MAX_LINE_CHARS = 42
_WRONG_DOG_RE = re.compile(r"位元[汪犬]")


def _clean_text(text):
    """共用文字清理：統一主播名稱，並移除不應出現在節目中的外部品牌字眼。"""
    # 顯示／口播共用清理須保留劇本幣別：台幣入金不得轉成美元入金
    # （2026-12-20 EP104 test 抽幀抓到），故用 display_text。
    cleaned = clean_slide_text(presentation.display_text(str(text or "")))
    cleaned = _WRONG_DOG_RE.sub("比特汪", cleaned)
    return cleaned.replace("投資家" + "富士", "").strip()



def _clean_dialogue_text(text):
    """清理口播文字但保留所有 TTS 情緒標記，字幕輸出時再由 sanitize_text 移除。"""
    paragraphs = []
    marker_pattern = re.compile(r"(\[(?:excited|serious|analytical|debate)\])")
    for paragraph in str(text or "").splitlines():
        pieces = marker_pattern.split(paragraph)
        cleaned_parts = []
        for piece in pieces:
            if not piece:
                continue
            if marker_pattern.fullmatch(piece):
                cleaned_parts.append(piece)
            else:
                cleaned_parts.append(_clean_text(piece))
        cleaned = "".join(cleaned_parts)
        if cleaned.strip():
            paragraphs.append(cleaned)
    return "\n".join(paragraphs)


def _len_lines(slide):
    return [str(x).strip() for x in (slide.get("lines") or []) if str(x).strip()]


def _normalize_metrics(raw_metrics, require_source=False):
    """整理 KPI 卡片，只保留素材明確提供的數據。"""
    metrics = []
    for item in raw_metrics or []:
        if not isinstance(item, dict):
            continue
        label = _clean_text(item.get("label"))
        value = _clean_text(item.get("value"))
        detail = _clean_text(item.get("detail"))
        source = _clean_text(item.get("source"))
        if label.casefold() in {"本頁解讀", "數據分析", "重點整理", "核心洞察", "市場觀察", "數據圖表", "分析重點"}:
            label = ""
        if value and (source or not require_source):
            metrics.append({
                "label": label, "value": value,
                "detail": detail, "source": source,
            })
        if len(metrics) >= 4:
            break
    return metrics


def _normalize_chart(raw_chart, require_source=False):
    """整理比較圖表；只接受明確數值，避免缺值或文字被誤畫成數據。"""
    if not isinstance(raw_chart, dict):
        return None
    labels = raw_chart.get("labels") or []
    values = raw_chart.get("values") or []
    points = []
    for label, value in zip(labels, values):
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if not str(label).strip():
            continue
        points.append({"label": _clean_text(label), "value": number})
        if len(points) >= 6:
            break
    source = _clean_text(raw_chart.get("source"))
    if len(points) < 2 or (require_source and not source):
        return None
    return {
        "title": _clean_text(raw_chart.get("title") or "數據比較"),
        "unit": _clean_text(raw_chart.get("unit") or ""),
        "source": source,
        "points": points,
    }


def _normalize_story(raw, news_items, prices, require_source=False):
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("story JSON 不是物件")

    slides_in = data.get("slides") or []
    if not slides_in:
        raise ValueError("story 缺少 slides")

    opening = []
    for line in data.get("opening") or []:
        role = "男" if str(line.get("role")) == "男" else "女"
        text = _clean_dialogue_text(line.get("text"))
        if text:
            opening.append((role, text))
    # 開場沒有內容時，用一句不報價的預設開場。
    if not opening:
        opening = [("男", f"今天我們只聊一件最關鍵的事，先把時間留給這個主題。")]

    slides = []
    for slide in slides_in:
        # Dialogue is the editorial source of truth. Visual copy is optional and
        # must never decide whether narration survives normalization.
        dialogue = []
        for line in slide.get("dialogue") or []:
            if not isinstance(line, dict):
                continue
            role = "男" if str(line.get("role")) == "男" else "女"
            text = _clean_dialogue_text(line.get("text"))
            if text:
                dialogue.append((role, text))
        if not dialogue:
            continue

        big = _clean_text(slide.get("big"))
        lines = _len_lines(slide)
        if not lines:
            # Keep a usable visual anchor without copying or truncating the
            # narration itself. The full dialogue remains intact for TTS.
            visual_anchor = big or _clean_text(dialogue[0][1])[:MAX_LINE_CHARS]
            lines = [visual_anchor[:MAX_LINE_CHARS]] if visual_anchor else ["本頁重點"]
        # Preserve complete editorial phrases. Rendering is responsible for wrapping.
        normalized_chart = _normalize_chart(slide.get("chart"), require_source)
        visual_body = " ".join(lines) or " ".join(text for _, text in dialogue)
        visual_query_fallback = presentation.assign_broll_query({
            "title": big,
            "body": visual_body,
            "layout": "minimal_story",
        })
        scene = normalize_scene(
            {
                **slide,
                "layout": slide.get("layout") or slide.get("slide_type") or "",
                "visual_type": slide.get("visual_type") or ("chart" if normalized_chart else "broll"),
                "composition": slide.get("composition"),
            },
            len(slides) + 1,
            fallback_query=visual_query_fallback,
        )
        normalized_metrics = _normalize_metrics(slide.get("metrics"), require_source)
        chapter_title = _clean_text(slide.get("chapter_title") or (
            (slide.get("source_sections") or [""])[0]
        ))
        narration = [{"role": role, "text": text} for role, text in dialogue]
        visual_data = {
            "layout": scene["layout"],
            "flow_steps": scene["flow_steps"],
            "metrics": normalized_metrics,
            "chart": normalized_chart,
            "visual_type": scene["visual_type"],
            "composition": scene["composition"],
            "visual_query": scene["visual_query"],
            "visual_prompt": scene["visual_prompt"],
        }
        manual_visual_assets = [
            dict(item) for item in (slide.get("manual_visual_assets") or [])
            if isinstance(item, dict)
        ]
        if not manual_visual_assets and isinstance(slide.get("book_manual_image"), dict):
            manual_visual_assets = [dict(slide["book_manual_image"])]
        slides.append(
            {
                "big": big,
                "chapter_title": chapter_title,
                "slide_type": scene["layout"] or "",
                "slide_points": list(lines),
                "narration": narration,
                "visual_data": visual_data,
                "lines": lines,
                "layout": scene["layout"],
                "flow_steps": scene["flow_steps"],
                "metrics": normalized_metrics,
                "chart": normalized_chart,
                "visual_type": scene["visual_type"],
                "composition": scene["composition"],
                "visual_query": scene["visual_query"],
                "visual_prompt": scene["visual_prompt"],
                "motion": scene["motion"],
                "overlay_text": scene["overlay_text"],
                "emphasis_words": scene["emphasis_words"],
                "transition": scene["transition"],
                "book_manual_image": dict(manual_visual_assets[0]) if manual_visual_assets else None,
                "manual_visual_assets": manual_visual_assets,
                "source_sections": [
                    _clean_text(section) for section in (slide.get("source_sections") or [])
                    if str(section).strip()
                ],
                "dialogue": dialogue,
            }
        )

    if not slides:
        raise ValueError("story 沒有可用的 slides")

    closing = []
    for line in data.get("closing") or []:
        role = "男" if str(line.get("role")) == "男" else "女"
        text = _clean_dialogue_text(line.get("text"))
        if text:
            closing.append((role, text))
    if not closing:
        closing = [
            ("女", "回到今天的問題，現有證據支持的只有我們剛才確認的這些；還沒被驗證的部分，不能先當成結論。"),
            ("男", "後續真正值得追蹤的，是能改變這個判斷的新數據。這裡是《幣看深潛》，我們下集繼續拆解。"),
        ]

    return {
        "topic_title": _clean_text(data.get("topic_title") or "極簡故事"),
        "topic_summary": _clean_text(data.get("topic_summary")),
        "broll_keywords": str(data.get("broll_keywords") or "cryptocurrency,finance,data"),
        "yt_title": _clean_text(data.get("yt_title") or data.get("topic_title") or "極簡故事"),
        "opening": opening,
        "closing_title": _clean_text(data.get("closing_title") or "本集最後判斷"),
        # 開場/結尾卡設定透傳：沒有這幾欄，build_pages 只能用 topic_summary
        # 自動猜版型（差異等字觸發 VS 辯論卡）、結尾 lines 空白成空盒
        # （2026-12-22 新手第3堂 test 自檢）。
        "opening_title": _clean_text(data.get("opening_title")),
        "opening_lines": [_clean_text(x) for x in (data.get("opening_lines") or []) if _clean_text(x)],
        "opening_layout": str(data.get("opening_layout") or "").strip().lower(),
        "closing_lines": [_clean_text(x) for x in (data.get("closing_lines") or []) if _clean_text(x)],
        "closing_summary": _clean_text(data.get("closing_summary")),
        "closing": closing,
        "slides": slides,
    }


def _fallback_story(news_items, prices):
    """模型解析失敗時的內建完整保底結構，確保 build_story 永不回傳 None。"""
    topic_title = "今日市場深度聚焦"
    if news_items:
        topic_title = _clean_text(news_items[0].get("title") or topic_title) or topic_title
    summary = _clean_text(news_items[0].get("title")) if news_items else ""
    opening = [("男", "今天我們只聊一件最關鍵的事，先把時間留給這個主題。")]
    slides = [
        {
            "big": topic_title[:16],
            "lines": ["今日重點", "一次看懂"],
            "dialogue": [("女", "今天的市場出現關鍵變化，我們用生活化的方式把它講清楚。")],
        }
    ]
    return {
        "topic_title": topic_title,
        "topic_summary": summary,
        "broll_keywords": "cryptocurrency,finance,data",
        "yt_title": topic_title,
        "opening": opening,
        "closing_title": "本集最後判斷",
        "closing": [
            ("女", "今天的資料能支持的結論到這裡，仍有尚未驗證的部分，不能把推測當成事實。"),
            ("男", "接下來要觀察的是能否出現新的證據。這裡是《幣看深潛》，我們下集見。"),
        ],
        "slides": slides,
    }
