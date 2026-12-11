"""Mini Story 每週選題 → 研究草稿 → 預製片 JSON 草稿管線。

流程：題目庫（knowledge_base/mini_story_topics.json）依 priority／未用過順序
選一題 → 呼叫現有的研究輔助產研究草稿 → 產出與 CHATGPT_MINI_STORY.json
格式相容的預製片 JSON 草稿，供 build_minimal_story.py 的測試模式預覽使用。

重要界線（依頻道精神：內容要專業、有根據；表達可以有趣）：
- 產出物一律標示為研究草稿（draft），不是核准稿；絕不覆寫 CHATGPT_MINI_STORY.json。
- 草稿對白是依研究建議整理的大綱，不是已查證的逐字稿；正式製片前仍須人工核對來源。
- 長篇模式預設關閉（LONG_FORM_ENABLED=False）；本管線只產一般模式 10–20 分鐘
  的草稿大綱，long_form=True 會直接拒絕，長篇程式碼本身不刪除。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TOPICS_PATH = ROOT / "knowledge_base" / "mini_story_topics.json"
USED_PATH = ROOT / "knowledge_base" / "mini_story_used_topics.json"
DEFAULT_OUTPUT_DIR = ROOT / "mini_story_drafts"

# 長篇模式（一般 3000–10000 字／長篇 20000–22000 字／90 分鐘）預設關閉。
# 只留一般模式 10–20 分鐘；長篇程式碼保留，入口拒絕。
LONG_FORM_ENABLED = False

TOPIC_FIELDS = ("title", "angle", "audience", "why_it_matters", "related_verified_topic", "priority")
GENERAL_MODE_MIN_CHARS = 3000
GENERAL_MODE_MAX_CHARS = 10000


def load_topics(path=None):
    """載入並驗證題目庫；欄位缺失、id 重複或 priority 不合法就明確報錯。"""
    topic_path = Path(path) if path else TOPICS_PATH
    if not topic_path.is_file():
        raise FileNotFoundError(f"找不到 Mini Story 題目庫：{topic_path}")
    data = json.loads(topic_path.read_text(encoding="utf-8"))
    topics = data.get("topics") if isinstance(data, dict) else None
    if not isinstance(topics, list) or not topics:
        raise ValueError(f"Mini Story 題目庫沒有可用題目：{topic_path}")
    seen = set()
    for topic in topics:
        if not isinstance(topic, dict):
            raise ValueError("題目庫每筆題目必須是 JSON 物件")
        topic_id = str(topic.get("id") or "").strip()
        if not topic_id or topic_id in seen:
            raise ValueError(f"題目庫存在空白或重複的題目 id：{topic_id!r}")
        seen.add(topic_id)
        for field in TOPIC_FIELDS:
            if not str(topic.get(field) or "").strip():
                raise ValueError(f"題目 {topic_id} 缺少欄位：{field}")
        priority = topic.get("priority")
        if not isinstance(priority, int) or not 1 <= priority <= 5:
            raise ValueError(f"題目 {topic_id} 的 priority 必須是 1–5 的整數")
    return topics


def load_used_topic_ids(path=None):
    used_path = Path(path) if path else USED_PATH
    if not used_path.is_file():
        return set()
    data = json.loads(used_path.read_text(encoding="utf-8"))
    ids = data.get("used_topic_ids") if isinstance(data, dict) else None
    return {str(item).strip() for item in (ids or []) if str(item).strip()}


def mark_topic_used(topic_id, path=None):
    used_path = Path(path) if path else USED_PATH
    used = load_used_topic_ids(used_path)
    used.add(str(topic_id).strip())
    payload = {
        "schema_version": 1,
        "note": "已用過的 Mini Story 題目 id 清單；選題時跳過，避免重複。由 scripts/mini_story_topic_pipeline.py --mark-used 更新，每週排程以 GITHUB_TOKEN 自動提交進版控。",
        "used_topic_ids": sorted(used),
    }
    used_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload["used_topic_ids"]


def available_topics(topics, used_ids=None):
    """未用過的題目，依 priority（數字小優先）再依 id 排序。"""
    used = set(used_ids or set())
    remaining = [topic for topic in topics if str(topic.get("id")) not in used]
    return sorted(remaining, key=lambda item: (int(item["priority"]), str(item["id"])))


def select_next_topic(topics=None, used_ids=None, *, topics_path=None, used_path=None):
    """選下一題；沒有可用題目時明確報錯（排程空跑的防線）。"""
    pool = list(topics) if topics is not None else load_topics(topics_path)
    used = set(used_ids) if used_ids is not None else load_used_topic_ids(used_path)
    remaining = available_topics(pool, used)
    if not remaining:
        raise ValueError(
            "Mini Story 題目庫沒有可用題目（全部已用過或題目庫為空）；"
            "請先補充 knowledge_base/mini_story_topics.json 再排程製片，不要產空片。"
        )
    return remaining[0]


def check_topics_available(topics=None, used_ids=None, *, topics_path=None, used_path=None):
    pool = list(topics) if topics is not None else load_topics(topics_path)
    used = set(used_ids) if used_ids is not None else load_used_topic_ids(used_path)
    remaining = available_topics(pool, used)
    if not remaining:
        raise ValueError(
            "Mini Story 題目庫沒有可用題目（全部已用過或題目庫為空）；"
            "排程觸發停止，不產空片。"
        )
    return {"available_count": len(remaining), "next_topic_id": remaining[0]["id"]}


def _topic_brief(topic):
    return (
        f"Mini Story 研究草稿題目：{topic['title']}\n"
        f"切角：{topic['angle']}\n"
        f"觀眾：{topic['audience']}\n"
        f"為什麼重要：{topic['why_it_matters']}\n"
        f"已驗證相關題材：{topic['related_verified_topic']}\n"
        "注意：這是一份選題簡報，不是核准口播；數字、日期與主張都必須回查原始來源才能寫進正式稿。"
    )


def _default_research(topic):
    """呼叫現有的 Mini Story 研究輔助（確定性來源比對，不改寫核准稿）。

    沒有 NotebookLM 憑證時該輔助會跳過線上問答、只做確定性比對，不會
    對外呼叫生成式 API；失敗時回傳本地研究草稿，不讓選題流程空轉。
    """
    from scripts.production_research import run_mini_story_research_assist

    outline = {
        "topic_title": str(topic["title"]),
        "slides": [{"dialogue": [{"text": str(topic["angle"])}]}],
        "opening": [{"text": str(topic["title"])}],
        "closing": [{"text": str(topic["why_it_matters"])}],
    }
    try:
        return run_mini_story_research_assist(_topic_brief(topic), outline)
    except Exception as error:  # 研究服務不可用時，草稿仍要標示研究未完成
        return {
            "schema_version": 3,
            "pipeline": "mini_story",
            "topic_title": str(topic["title"]),
            "status": "research_unavailable",
            "research_error": f"{type(error).__name__}: {error}"[:500],
            "research": {
                "core_question": str(topic["title"]),
                "editorial_recommendations": [],
                "claims_to_verify": [{"claim": str(topic["title"]), "why": "研究服務未完成，正式寫稿前必須人工查證。"}],
            },
        }


def _recommendations(research):
    data = (research or {}).get("research") or {}
    raw = data.get("editorial_recommendations") or []
    items = []
    for entry in raw:
        if isinstance(entry, dict):
            items.append(entry)
        elif isinstance(entry, str) and entry.strip():
            items.append({"angle": entry.strip(), "why_it_matters": "", "evidence_to_show": ""})
    return items[:5]


def _is_bitcoin_topic(topic):
    haystack = " ".join(str(topic.get(key) or "") for key in ("title", "angle", "related_verified_topic"))
    return bool(re.search(r"比特幣|比特币|Bitcoin|\bBTC\b", haystack))


def _slug(topic_id):
    slug = re.sub(r"[^a-z0-9_-]", "-", str(topic_id).strip().lower())
    return re.sub(r"-+", "-", slug).strip("-") or "topic"


def build_prebuilt_draft(topic, research=None, *, long_form=False):
    """把研究草稿轉成與 CHATGPT_MINI_STORY.json 格式相容的預製片 JSON 草稿。"""
    if long_form:
        raise ValueError(
            "長篇模式已關閉：Mini Story 只留一般模式 10–20 分鐘（3000–10000 字）；"
            "長篇 20000–22000 字／90 分鐘不接受，請用一般模式選題。"
        )
    research = research or {}
    recommendations = _recommendations(research)
    if not recommendations:
        recommendations = [
            {"angle": str(topic["angle"]), "why_it_matters": str(topic["why_it_matters"]), "evidence_to_show": str(topic["related_verified_topic"])}
        ]
    opening = [
        {"role": "男", "text": f"今天要拆一個觀眾常問的問題：{topic['title']}先問最直接的，這題到底難在哪裡？"},
        {"role": "女", "text": "先確認範圍再下判斷。本喵先把定義、機制和證據拆清楚，數字和來源沒有講清楚之前，我們不先給結論。"},
    ]
    slides = []
    for index, rec in enumerate(recommendations, 1):
        angle = str(rec.get("angle") or rec.get("why_it_matters") or topic["title"])
        evidence = str(rec.get("evidence_to_show") or rec.get("evidence") or topic["related_verified_topic"])
        slides.append({
            "big": angle[:32],
            "chapter_title": angle[:32],
            "lines": [angle[:60], f"證據：{evidence}"[:60]],
            "layout": "evidence",
            "flow_steps": [],
            "metrics": [],
            "chart": None,
            "visual_type": "broll",
            "composition": "side_panel",
            "visual_query": "Bitcoin cryptocurrency finance research data",
            "motion": "slow_zoom_in",
            "source_sections": [angle[:40]],
            "dialogue": [
                {"role": "男", "text": f"所以你的意思是，{angle}這對一般觀眾代表什麼？"},
                {"role": "女", "text": f"關鍵在證據：{evidence}正式寫稿前，這句話還要回查原始來源、確認數字口徑與時間點，不能直接當成定論。"},
            ],
        })
    if _is_bitcoin_topic(topic):
        stance_text = "短期風暴不等於故事結束，真正要看的是比特幣能不能把問題解決。長期看好不代表不會再跌，也不代表一定在某個日期創新高；這是研究草稿的結論方向，正式稿會再附來源。"
    else:
        stance_text = "結論先停在證據能支持的地方；還沒確認的部分，正式稿會標示出來，不會為了完整而猜測。"
    closing = [
        {"role": "男", "text": "今天先把問題拆到這裡：定義清楚、證據分級、還沒確認的就說還沒確認。"},
        {"role": "女", "text": stance_text},
        {"role": "男", "text": "如果你喜歡把技術爭議拆成證據、機制和風險，記得訂閱《幣看深潛》。這裡是比特汪與以太喵，我們下集見！"},
        {"role": "女", "text": "本節目內容僅供教育與研究，不構成投資建議、買賣邀約或報酬保證。任何投資都可能發生重大虧損，請自行評估風險承受度、資金期限與現金流。"},
    ]
    brief = _topic_brief(topic)
    draft = {
        "schema_version": 1,
        "prepared_by": "mini_story_topic_pipeline (draft, not approved)",
        "prepared_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "draft": True,
        "status": "draft_research_preview",
        "general_mode_only": True,
        "long_form_enabled": False,
        "topic_id": str(topic["id"]),
        "topic_priority": int(topic["priority"]),
        "research_status": str(research.get("status") or "unknown"),
        "research_provider": str(research.get("research_provider") or "none"),
        "source": {
            "file": "mini_story_draft",
            "topic_id": str(topic["id"]),
            "sha256": hashlib.sha256(brief.encode("utf-8")).hexdigest(),
            "note": "草稿來源是選題簡報，不是 CHATGPT.TXT；正式製片前必須另備核准稿。",
        },
        "story": {
            "topic_title": str(topic["title"]),
            "topic_summary": f"【研究草稿，未核准】{topic['angle']}",
            "broll_keywords": "Bitcoin cryptocurrency finance research data",
            "yt_title": str(topic["title"]),
            "opening": opening,
            "closing_title": "研究草稿結論方向（正式稿須附來源）",
            "closing": closing,
            "slides": slides,
        },
    }
    return draft


def load_draft_preview_json(path):
    """草稿預覽專用載入：只驗證草稿結構，不做 CHATGPT.TXT 的 SHA 綁定。"""
    draft_path = Path(path)
    if not draft_path.is_file():
        raise FileNotFoundError(f"找不到 Mini Story 草稿 JSON：{draft_path}")
    data = json.loads(draft_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise ValueError("草稿 JSON schema_version 必須為 1")
    if not data.get("draft"):
        raise ValueError("預覽檔案必須是標示 draft 的研究草稿，不是核准稿")
    story = data.get("story")
    if not isinstance(story, dict):
        raise ValueError("草稿 JSON 缺少 story 物件")
    for section in ("opening", "closing"):
        lines = story.get(section) or []
        if not lines or any(not isinstance(item, dict) or item.get("role") not in ("男", "女") or not str(item.get("text") or "").strip() for item in lines):
            raise ValueError(f"草稿 story.{section} 必須是非空的男女主持人對白")
    slides = story.get("slides") or []
    if not slides:
        raise ValueError("草稿 story.slides 不可為空")
    return data


def draft_output_path(topic, output_dir=None):
    directory = Path(output_dir) if output_dir else DEFAULT_OUTPUT_DIR
    return directory / f"mini_story_draft_{_slug(str(topic['id']))}.json"


def select_and_build_draft(*, topic_id=None, topics_path=None, used_path=None, output_dir=None, research_fn=None, mark_used=False):
    """選題 → 研究草稿 → 預製片 JSON 草稿；回傳選題、草稿路徑與研究狀態。"""
    topics = load_topics(topics_path)
    used = load_used_topic_ids(used_path)
    if topic_id:
        matches = [item for item in topics if str(item.get("id")) == topic_id]
        if not matches:
            raise ValueError(f"題目庫沒有這個 id：{topic_id}")
        if topic_id in used:
            raise ValueError(f"題目 {topic_id} 已用過，請選其他題目")
        topic = matches[0]
    else:
        topic = select_next_topic(topics, used)
    research = (research_fn or _default_research)(topic)
    draft = build_prebuilt_draft(topic, research if isinstance(research, dict) else {})
    path = draft_output_path(topic, output_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.resolve() == (ROOT / "CHATGPT_MINI_STORY.json").resolve():
        raise ValueError("草稿輸出路徑不可覆寫 CHATGPT_MINI_STORY.json")
    path.write_text(json.dumps(draft, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if mark_used:
        mark_topic_used(str(topic["id"]), used_path)
    print(f"[Mini Story Topic] 選題：{topic['id']}｜{topic['title']}")
    print(f"[Mini Story Topic] 研究草稿：{research.get('status') if isinstance(research, dict) else 'unknown'}；預製片草稿：{path}")
    return {"topic": topic, "draft_path": str(path), "research_status": research.get("status") if isinstance(research, dict) else "unknown", "draft": draft}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Mini Story 每週選題與研究草稿管線")
    parser.add_argument("--check-topics", action="store_true", help="只檢查題目庫是否有可用題目；沒有就報錯停下")
    parser.add_argument("--select", action="store_true", help="印出下一題，不產草稿")
    parser.add_argument("--build-draft", action="store_true", help="選題並產出研究草稿與預製片 JSON 草稿")
    parser.add_argument("--topic-id", default="")
    parser.add_argument("--topics-path", default=str(TOPICS_PATH))
    parser.add_argument("--used-path", default=str(USED_PATH))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    parser.add_argument("--mark-used", action="store_true", help="把本次選題記入已用清單")
    args = parser.parse_args(argv)
    if args.check_topics:
        result = check_topics_available(topics_path=args.topics_path, used_path=args.used_path)
        print(f"[Mini Story Topic] 可用題目 {result['available_count']} 題，下一題：{result['next_topic_id']}")
        return 0
    if args.select:
        topic = select_next_topic(topics_path=args.topics_path, used_path=args.used_path)
        print(json.dumps(topic, ensure_ascii=False, indent=2))
        return 0
    if args.build_draft:
        select_and_build_draft(
            topic_id=args.topic_id or None,
            topics_path=args.topics_path,
            used_path=args.used_path,
            output_dir=args.output_dir,
            mark_used=args.mark_used,
        )
        return 0
    parser.error("請指定 --check-topics、--select 或 --build-draft 其中之一")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
