"""常青教學課程選擇與進度資料管理；不負責製片或發布。"""

import json
import os
from datetime import date, datetime, timedelta, timezone


TW_TZ = timezone(timedelta(hours=8))


def load_json(path, fallback):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError, json.JSONDecodeError):
        return fallback


def select_evergreen_lesson(
    curriculum_path="knowledge_base/evergreen_curriculum.json",
    progress_path="evergreen_progress.json",
    *,
    environ=None,
):
    """依自訂題目、指定課號或進度選擇下一堂課。"""
    env = os.environ if environ is None else environ
    curriculum = load_json(curriculum_path, {"lessons": []})
    lessons = curriculum.get("lessons") or []
    custom = env.get("CUSTOM_TOPIC", "").strip()
    if custom:
        return {
            "ep_id": "CUSTOM",
            "series": "加更",
            "title": custom,
            "core_concepts": [custom, "用結構解釋，不用單日新聞"],
            "common_misconceptions": ["把一次敘事當成必然結果", "把示意圖當成即時普查"],
            "chart_type": "concept_bars",
            "status": "pending",
        }
    target = env.get("TARGET_EP_ID", "").strip().upper()
    if target:
        for lesson in lessons:
            if str(lesson.get("ep_id", "")).upper() == target:
                return lesson
        raise RuntimeError(f"課表找不到 {target}")
    progress = load_json(progress_path, {"completed": []})
    done = {item.get("ep_id") for item in progress.get("completed") or []}
    for lesson in lessons:
        if lesson.get("ep_id") not in done and lesson.get("status") != "done":
            return lesson
    if lessons:
        print("課表都已完成，改從 EP01 再講一輪。")
        return lessons[0]
    raise RuntimeError("evergreen_curriculum.json 沒有課程")


def mark_evergreen_complete(
    lesson,
    progress_path="evergreen_progress.json",
    curriculum_path="knowledge_base/evergreen_curriculum.json",
    *,
    today=None,
):
    """完成教學後回寫課程與進度；測試可注入暫存路徑與日期。"""
    ep_id = lesson.get("ep_id")
    if not ep_id or ep_id == "CUSTOM":
        return
    completed_date = today or datetime.now(TW_TZ).date().isoformat()
    progress = load_json(progress_path, {"completed": []})
    completed = [
        item for item in progress.get("completed") or []
        if item.get("ep_id") != ep_id
    ]
    completed.append(
        {"ep_id": ep_id, "date": completed_date, "title": lesson.get("title")}
    )
    remaining = []
    curriculum = load_json(curriculum_path, {"lessons": []})
    for item in curriculum.get("lessons") or []:
        if item.get("ep_id") == ep_id:
            item["status"] = "done"
        elif item.get("status") != "done":
            remaining.append(item.get("ep_id"))
    progress["completed"] = completed
    progress["next_ep_id"] = remaining[0] if remaining else None
    progress["updated_at"] = completed_date
    for path, payload in (
        (progress_path, progress),
        (curriculum_path, curriculum),
    ):
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    print(f"已更新教學進度：{ep_id}，下一堂 {progress['next_ep_id']}")
