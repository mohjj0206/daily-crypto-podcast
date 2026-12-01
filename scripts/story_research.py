"""Research-material parsing and coverage validation for Mini Story."""

import json
import re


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
    sections = []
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


def _section_covered_by_content(title, slides):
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
        relevant_spoken_chars >= 500 and len(relevant_matches) >= minimum_matches,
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
    return _section_covered_by_content(title, dedicated)


def _custom_target_range(material):
    """依原始研究稿篇幅調整深度主題口播長度，避免所有素材都被壓成 9～11 分鐘。"""
    source_chars = len(material or "")
    # 依原稿長度提高篇幅，避免把數萬字研究稿壓縮成短摘要。
    if source_chars <= 8000:
        return 7000, 9000
    if source_chars <= 16000:
        return 11000, 14000
    if source_chars <= 30000:
        return 16000, 20000
    return 22000, 26000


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
