"""Research-material parsing and coverage validation for Mini Story."""

import json
import re

from scripts.slide_planner import plan_transcript_slide
from scripts.production_rules import mini_story_rules


def _is_editorial_section(title):
    """排除研究稿中的製作備註與參考資料，不把它們當成必須逐字口播的主章節。"""
    title = str(title or "").strip()
    non_narrative = (
        "本集口播的故事線",
        "編輯提醒",
        "資料口徑與截至研究日",
        "參考資料與原始來源",
        "觀眾最常問的十個問題",
        "主要資料來源",
        "可追溯連結",
        "寫稿與製片注意事項",
        "製片注意事項",
        "製作備註",
    )
    return any(marker in title for marker in non_narrative)


def _extract_source_sections(material):
    """擷取研究稿的主要章節，優先辨識 Markdown H1 篇章，兼容舊式中文編號。

    研究素材可能使用「# 第一篇｜...」與「## 1.1 ...」的 Markdown 結構；
    不能只找「一、」格式，否則主要章節會整批漏檢。
    """
    sections = _extract_transcript_act_sections(material)
    # 若已找到真正含主持人口播的幕次，這份逐字稿就是本集的口播來源。
    # 後段研究附錄中的 H1／中文編號標題不能混入「必須口播」清單。
    if sections:
        # Book Deep Dive has an authored, narrated introduction before its numbered acts.
        # It is a real source section with its own dedicated slide, not an editorial appendix.
        intro_has_dialogue = False
        in_book_intro = False
        for line in (material or "").splitlines():
            stripped = line.strip()
            if stripped == "【書本簡介】":
                in_book_intro = True
                continue
            if in_book_intro and re.match(r"^第[一二三四五六七八九十百零〇\\d]+幕[：:]", stripped):
                break
            if in_book_intro:
                speaker = _parse_transcript_speaker_line(stripped)
                if speaker and str(speaker[1] or "").strip():
                    intro_has_dialogue = True
        return (["書本簡介"] + sections) if intro_has_dialogue else sections

    fallback_subsections = []
    for line in (material or "").splitlines():
        stripped = line.strip()
        if (
            "研究來源與資料使用說明" in stripped
            or stripped.startswith("以下來源用於建立概念")
        ):
            break

        heading = re.match(r"^(#{1,3})\s+(.+?)\s*$", stripped)
        if heading:
            level = len(heading.group(1))
            title = heading.group(2).strip()
            # 排除文件主標題；主要篇章以「第X篇」辨識，避免把封面當成一章。
            if re.match(r"^第[一二三四五六七八九十百零〇\d]+篇[｜|：:]", title):
                if title not in sections:
                    sections.append(title)
            elif (
                level >= 2
                and title not in fallback_subsections
                and not _is_editorial_section(title)
            ):
                fallback_subsections.append(title)
            continue

        legacy = re.match(r"^([一二三四五六七八九十]+、\s*.+?)\s*$", stripped)
        # 兼容舊式獨立章節標題，但排除「一、...；二、...」這類正文列點。
        if (
            legacy
            and len(legacy.group(1)) <= 60
            and not re.search(r"[。；;]", legacy.group(1))
            and legacy.group(1).strip() not in sections
            and not _is_editorial_section(legacy.group(1).strip())
        ):
            sections.append(legacy.group(1).strip())

    # 舊素材沒有「第X篇」時，以 H2 子章節作覆蓋清單。
    if not sections:
        sections = fallback_subsections
    return sections



def _parse_transcript_speaker_line(line):
    """解析逐字稿主持人標籤，兼容「主持人 A：」與「主持人 A（比特汪）：」。"""
    match = re.match(
        r"^主持人\s*([AB])(?:（[^）]*）|\([^)]*\))?[：:]\s*(.*)$",
        str(line or "").strip(),
    )
    if not match:
        return None
    return ("男" if match.group(1) == "A" else "女", match.group(2))


def _extract_transcript_act_sections(material):
    """辨識已寫成主持人口播逐字稿的「第X幕」章節，排除前言中的故事大綱。"""
    lines = (material or "").splitlines()
    sections = []
    current_title = None
    has_dialogue = False

    def flush():
        if current_title and has_dialogue and current_title not in sections:
            sections.append(current_title)

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("第") and ("幕：" in stripped or "幕:" in stripped):
            flush()
            current_title = stripped
            has_dialogue = False
            continue
        if current_title and _parse_transcript_speaker_line(stripped):
            has_dialogue = True
    flush()
    return sections


def _split_transcript_dialogue(text, max_chars=650):
    """在句界附近切分長段落，不改寫或刪除原始口播文字。"""
    text = str(text or "").strip()
    if not text:
        return []
    chunks = []
    remaining = text
    boundaries = "。！？；"
    while len(remaining) > max_chars:
        candidates = [
            remaining.rfind(mark, 0, max_chars + 1)
            for mark in boundaries
        ]
        cut = max(candidates)
        if cut < max_chars // 2:
            cut = max_chars
        else:
            cut += 1
        piece = remaining[:cut].strip()
        if piece:
            chunks.append(piece)
        remaining = remaining[cut:].strip()
    if remaining:
        chunks.append(remaining)
    return chunks


def build_transcript_story_data(material):
    """保留逐字稿原文，另以確定性企劃器產生語意分鏡，不呼叫生成式 AI。"""
    lines = (material or "").splitlines()
    acts = []
    current = None
    role = None
    paragraph = []

    def flush_paragraph():
        nonlocal paragraph
        text = "\n".join(paragraph).strip()
        if current is not None and role and text:
            current["dialogue"].append({"role": role, "text": text})
        paragraph = []

    def flush_act():
        nonlocal current
        flush_paragraph()
        if current and current["dialogue"]:
            acts.append(current)
        current = None

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("第") and ("幕：" in stripped or "幕:" in stripped):
            flush_act()
            current = {"title": stripped, "dialogue": []}
            role = None
            continue
        speaker_line = _parse_transcript_speaker_line(stripped)
        if speaker_line:
            flush_paragraph()
            role, speaker_text = speaker_line
            if speaker_text:
                paragraph.append(speaker_text)
            continue
        if stripped.startswith(("【畫面】", "【片尾", "[畫面]", "[片尾")):
            flush_paragraph()
            role = None
            continue
        if not stripped:
            flush_paragraph()
            continue
        if current is not None and role:
            paragraph.append(stripped)

    flush_act()
    if not acts:
        raise ValueError("CHATGPT.TXT 未找到可直接使用的「第X幕＋主持人口播」逐字稿")

    slides = []
    total_spoken = 0
    for act in acts:
        pending = []
        pending_chars = 0
        slide_index = 0

        def flush_slide():
            nonlocal pending, pending_chars, slide_index, total_spoken
            if not pending:
                return
            slide_index += 1
            planned = plan_transcript_slide(act["title"], pending, slide_index)
            slides.append({
                **planned,
                "metrics": [],
                "chart": None,
                "source_sections": [act["title"]],
                "dialogue": list(pending),
            })
            total_spoken += sum(len(item["text"]) for item in pending)
            pending = []
            pending_chars = 0

        for item in act["dialogue"]:
            for chunk in _split_transcript_dialogue(item["text"]):
                chunk_item = {"role": item["role"], "text": chunk}
                chunk_len = len(chunk)
                if pending and pending_chars + chunk_len > 760:
                    flush_slide()
                pending.append(chunk_item)
                pending_chars += chunk_len
        flush_slide()

    if not slides or total_spoken < 1000:
        raise ValueError(
            f"CHATGPT.TXT 逐字稿解析不完整：{total_spoken:,} 字，拒絕以摘要稿代替"
        )
    topic_match = re.search(r"^主題[：:]\s*(.+)$", material or "", re.MULTILINE)
    topic_title = topic_match.group(1).strip() if topic_match else "深度專題"
    return {
        "topic_title": topic_title[:40],
        "topic_summary": topic_title,
        "broll_keywords": "bitcoin cryptography quantum computing blockchain",
        "yt_title": topic_title[:42],
        "opening": [
            {"role": "男", "text": "歡迎收看《幣看深潛》。今天我們依照完整研究逐幕拆解這個問題，不把重要論證濃縮成短摘要。"}
        ],
        "closing_title": "完整研究的結論與風險提醒",
        "closing": [
            {"role": "女", "text": "以上內容依照原始研究逐字稿完整呈現；事實、推論與仍待驗證的風險，請務必分開理解。"},
            {"role": "男", "text": "這裡是《幣看深潛》。長期研究、尊重風險、有紀律參與；節目內容僅供教育研究，不構成投資建議，也不保證報酬。"}
        ],
        "slides": slides,
        "_transcript_spoken_chars": total_spoken,
        "_transcript_act_count": len(acts),
    }


def _section_coverage_keywords(title):
    """從篇章標題抽取主題詞，排除「第X篇」等純編號文字。"""
    text = str(title or "").strip()
    text = re.sub(r"^第[一二三四五六七八九十百零〇\d]+篇[｜|：:]", "", text)
    text = re.sub(r"^[一二三四五六七八九十]+、", "", text).lower()
    for phrase in (
        "什麼是", "它解決了", "為什麼", "憑什麼", "最容易混淆的",
        "給一般投資人的", "實戰檢核清單", "硬核技術面深度拆解",
        "真實用途與", "估值迷思破解", "破題懸念",
    ):
        text = text.replace(phrase, " ")
    keywords = set(re.findall(r"[a-z][a-z0-9.]*|\d+(?:\.\d+)?", text))
    for run in re.findall(r"[\u4e00-\u9fff]+", text):
        if len(run) == 2:
            keywords.add(run)
        elif len(run) > 2:
            keywords.update(run[index:index + 2] for index in range(len(run) - 1))
    return keywords


def _section_covered_by_content(title, slides, minimum_spoken_chars=500):
    """檢查與章節主題相關的口播；允許同一論點分散在多頁，但不累加無關頁面。"""
    keywords = _section_coverage_keywords(title)
    if not keywords:
        return False, []

    minimum_matches = 1 if len(keywords) == 1 else 2
    relevant_spoken_chars = 0
    relevant_matches = set()

    for slide in slides:
        fragments = [slide.get("big", "")] + list(slide.get("lines") or [])
        spoken_chars = 0
        for item in slide.get("dialogue") or []:
            spoken = item.get("text", "") if isinstance(item, dict) else str(item)
            fragments.append(spoken)
            spoken_chars += len(spoken)

        content = " ".join(str(value) for value in fragments).lower()
        matched = {keyword for keyword in keywords if keyword in content}
        # 只有本頁本身命中足夠主題詞，才計入口播字數；避免把不同議題的短頁
        # 拼在一起，誤判成某一章已經講清楚。
        if len(matched) >= minimum_matches:
            relevant_spoken_chars += spoken_chars
            relevant_matches.update(matched)

    return (
        relevant_spoken_chars >= minimum_spoken_chars and len(relevant_matches) >= minimum_matches,
        sorted(relevant_matches),
    )

def _section_covered_by_tagged_slides(title, slides, required_sections):
    """只接受唯一歸屬本章的投影片作為覆蓋證據，避免跨章重複計數與全片撞詞誤判。"""
    required = {str(section).strip() for section in (required_sections or [])}
    dedicated = []
    for slide in slides or []:
        tags = {
            str(section).strip()
            for section in (slide.get("source_sections") or [])
            if str(section).strip()
        }
        if title in tags:
            # 多標籤頁不能證明每個章節都有獨立口播，必須交由章節補寫流程補齊。
            if len(tags) != 1 or not tags.issubset(required):
                return False, []
            dedicated.append(slide)
    if not dedicated:
        return False, []
    minimum_spoken_chars = 400 if title.startswith("第") and ("幕：" in title or "幕:" in title) else 500
    return _section_covered_by_content(title, dedicated, minimum_spoken_chars=minimum_spoken_chars)


def _custom_target_range(material):
    """依原稿規模及本次製片設定選擇口播目標範圍。"""
    rules = mini_story_rules()
    source_chars = len(material or "")
    if source_chars <= rules["small_source_max"]:
        return rules["small_min"], rules["small_max"]
    if source_chars <= rules["medium_source_max"]:
        return rules["medium_min"], rules["medium_max"]
    if source_chars <= rules["long_source_max"]:
        return rules["long_min"], rules["long_max"]
    return rules["very_long_min"], rules["very_long_max"]


def _extract_source_section_blocks(material, section_titles):
    """擷取指定一級篇章原文，兼容 Markdown H1 與「一、標題」舊式格式。"""
    wanted = {str(title).strip() for title in (section_titles or [])}
    blocks = []
    current_title = None
    current_lines = []

    def flush():
        if current_title and current_lines:
            blocks.append("\n".join(current_lines).strip())

    def is_legacy_heading(text):
        match = re.match(r"^([一二三四五六七八九十百零〇]+、\s*.+?)\s*$", text)
        return bool(
            match
            and len(match.group(1)) <= 60
            and not re.search(r"[。；;]", match.group(1))
        )

    for line in (material or "").splitlines():
        stripped = line.strip()
        markdown_heading = re.match(r"^#\s+(.+?)\s*$", stripped)
        legacy_heading = is_legacy_heading(stripped)
        if markdown_heading or legacy_heading:
            flush()
            title = markdown_heading.group(1).strip() if markdown_heading else stripped
            current_title = title if title in wanted else None
            current_lines = [line] if current_title else []
        elif current_title:
            if "研究來源與資料使用說明" in stripped or stripped.startswith("以下來源用於建立概念"):
                flush()
                current_title = None
                current_lines = []
                break
            current_lines.append(line)

    flush()
    return "\n\n".join(blocks)

def _parse_story_json(raw_text):
    """解析模型 JSON；容忍 Markdown code fence、前後說明與單元素物件陣列包裝。"""
    text = str(raw_text or "").strip().lstrip("\ufeff")
    text = re.sub(r"^\s*```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```\s*$", "", text)
    starts = [position for position in (text.find("{"), text.find("[")) if position >= 0]
    if not starts:
        raise ValueError("模型回應找不到 JSON 物件開頭")
    start = min(starts)
    try:
        payload, _ = json.JSONDecoder().raw_decode(text[start:])
    except json.JSONDecodeError as error:
        absolute_pos = start + error.pos
        excerpt = text[max(0, absolute_pos - 100):absolute_pos + 140].replace("\n", " ")
        raise ValueError(
            f"模型 JSON 格式錯誤：{error.msg}（第 {error.lineno} 行，第 {error.colno} 欄）；"
            f"錯誤附近內容：{excerpt!r}"
        ) from error

    # 部分模型會把原本要求的單一物件包成 [{{...}}]。
    # 只在陣列恰好只有一個 dict 時安全解包；多物件陣列仍視為結構錯誤。
    if isinstance(payload, list):
        if len(payload) == 1 and isinstance(payload[0], dict):
            payload = payload[0]
        else:
            raise ValueError("模型回應的 JSON 最外層必須是物件（不接受多元素陣列）")
    if not isinstance(payload, dict):
        raise ValueError("模型回應的 JSON 最外層必須是物件")
    return payload
