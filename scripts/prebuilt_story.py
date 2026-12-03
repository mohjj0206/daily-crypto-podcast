"""Load and validate the ChatGPT-authored Mini Story preproduction package.

The production runner intentionally performs no generative script editing. The
preproduction JSON is bound to the exact CHATGPT.TXT bytes by SHA-256.
"""
import hashlib
import json
import os


PREBUILT_FILENAME = "CHATGPT_MINI_STORY.json"
SCHEMA_VERSION = 1


def source_sha256(source_path):
    with open(source_path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def _spoken_chars(story):
    total = 0
    for part in story.get("opening") or []:
        if isinstance(part, dict):
            total += len(str(part.get("text") or ""))
    for slide in story.get("slides") or []:
        for part in slide.get("dialogue") or []:
            total += len(str((part or {}).get("text") or ""))
    for part in story.get("closing") or []:
        if isinstance(part, dict):
            total += len(str(part.get("text") or ""))
    return total


def load_prebuilt_story(
    material,
    source_path,
    prebuilt_path,
    prices,
    required_sections,
    target_min_chars,
    target_max_chars,
    normalizer,
):
    """Validate provenance, chapter ownership, dialogue and length before normalization."""
    if not os.path.isfile(prebuilt_path):
        raise FileNotFoundError(
            f"找不到 Mini Story 預製片檔案：{prebuilt_path}"
        )
    try:
        with open(prebuilt_path, "r", encoding="utf-8-sig") as handle:
            package = json.load(handle)
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(f"Mini Story 預製片 JSON 無法讀取：{error}") from error

    if not isinstance(package, dict):
        raise ValueError("預製片 JSON 根節點必須是物件")
    if package.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(
            f"預製片 schema_version 必須為 {SCHEMA_VERSION}，"
            f"目前為 {package.get('schema_version')!r}"
        )
    source = package.get("source") or {}
    if not isinstance(source, dict):
        raise ValueError("預製片缺少 source 來源資訊")
    expected_hash = source_sha256(source_path)
    declared_hash = str(source.get("sha256") or "").strip().lower()
    if declared_hash != expected_hash:
        raise ValueError(
            "CHATGPT_MINI_STORY.json 與 CHATGPT.TXT 版本不一致："
            f"JSON SHA-256={declared_hash or '(missing)'}；"
            f"目前原稿 SHA-256={expected_hash}。請同步更新兩份檔案。"
        )
    declared_file = str(source.get("file") or "").strip()
    if declared_file and declared_file != os.path.basename(source_path):
        raise ValueError(
            f"預製片來源檔名不符：預期 {os.path.basename(source_path)}，"
            f"JSON 宣告 {declared_file}"
        )

    story = package.get("story")
    if not isinstance(story, dict):
        raise ValueError("預製片 JSON 缺少 story 物件")
    for section_name in ("opening", "closing"):
        for index, line in enumerate(story.get(section_name) or [], 1):
            if (
                not isinstance(line, dict)
                or line.get("role") not in ("男", "女")
                or not str(line.get("text") or "").strip()
            ):
                raise ValueError(
                    f"預製片 {section_name}[{index}] 必須有有效角色與非空文字"
                )

    slides = story.get("slides")
    if not isinstance(slides, list) or not slides:
        raise ValueError("預製片 story.slides 必須是非空陣列")

    required = [str(item).strip() for item in (required_sections or []) if str(item).strip()]
    if not required:
        raise ValueError("CHATGPT.TXT 沒有可驗證的主要章節，拒絕使用預製片")
    seen = set()
    for index, slide in enumerate(slides, 1):
        if not isinstance(slide, dict):
            raise ValueError(f"第 {index} 張分鏡不是 JSON 物件")
        tags = slide.get("source_sections") or []
        if not isinstance(tags, list) or len(tags) != 1:
            raise ValueError(
                f"第 {index} 張分鏡必須且只能歸屬一個 source_sections 章節"
            )
        title = str(tags[0]).strip()
        if title not in required:
            raise ValueError(f"第 {index} 張分鏡標記了原稿不存在的章節：{title}")
        dialogue = slide.get("dialogue") or []
        if not isinstance(dialogue, list) or not dialogue:
            raise ValueError(f"第 {index} 張分鏡沒有 dialogue 口播")
        for line in dialogue:
            if not isinstance(line, dict) or not str(line.get("text") or "").strip():
                raise ValueError(f"第 {index} 張分鏡含有空白或格式錯誤的 dialogue")
            if line.get("role") not in ("男", "女"):
                raise ValueError(
                    f"第 {index} 張分鏡角色必須使用「男」或「女」"
                )
        seen.add(title)

    missing = [title for title in required if title not in seen]
    if missing:
        raise ValueError(
            "預製片沒有涵蓋所有原稿章節：" + "；".join(missing[:10])
        )

    spoken_chars = _spoken_chars(story)
    if spoken_chars < int(target_min_chars):
        raise ValueError(
            f"預製片口播只有 {spoken_chars:,} 字，低於最低要求 "
            f"{int(target_min_chars):,} 字"
        )
    if spoken_chars > int(target_max_chars):
        raise ValueError(
            f"預製片口播 {spoken_chars:,} 字，超過本集預製片上限 "
            f"{int(target_max_chars):,} 字；請在製片前調整，不在 Actions 內呼叫模型修稿"
        )

    normalized = normalizer(
        json.dumps(story, ensure_ascii=False), [], prices, require_source=True
    )
    normalized_slides = normalized.get("slides") or []
    if len(normalized_slides) != len(slides):
        raise ValueError(
            "預製片標準化後投影片數量改變："
            f"原始 {len(slides)} 張、標準化 {len(normalized_slides)} 張"
        )
    if not normalized_slides:
        raise ValueError("預製片標準化後沒有可用投影片")

    return normalized, {
        "source_sha256": expected_hash,
        "section_count": len(required),
        "slide_count": len(normalized_slides),
        "spoken_chars": spoken_chars,
    }
