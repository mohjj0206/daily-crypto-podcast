"""Centralized, validated production thresholds for Daily and Mini Story."""
from __future__ import annotations

import argparse
import math
import os


def _raw(name):
    value = os.environ.get(name)
    return value.strip() if isinstance(value, str) else ""


# 長篇模式（一般 3000–10000 字／長篇 20000–22000 字／90 分鐘）預設關閉：
# Mini Story 只留一般模式 10–20 分鐘。長篇程式碼與 env 覆寫能力保留，
# 但 workflow 入口與本函式會拒絕明確要求長篇的執行。
LONG_FORM_ENABLED = False
LONG_FORM_DISABLED_REASON = (
    "長篇模式已關閉：Mini Story 只留一般模式 10–20 分鐘（3000–10000 字）；"
    "長篇 20000–22000 字／90 分鐘不接受。"
)


def require_long_form_disabled():
    """明確要求長篇時報錯停下；一般模式不受影響。"""
    if _raw("MINI_STORY_LONG_FORM_ENABLED").lower() == "true":
        raise ValueError(LONG_FORM_DISABLED_REASON)


def rule_int(name, default, minimum, maximum):
    raw = _raw(name)
    if not raw:
        return int(default)
    try:
        value = int(raw)
    except (TypeError, ValueError) as error:
        raise ValueError(f"製片規則 {name} 必須是整數，收到：{raw!r}") from error
    if value < minimum or value > maximum:
        raise ValueError(f"製片規則 {name}={value} 超出允許範圍 {minimum}～{maximum}。")
    return value


def rule_float(name, default, minimum, maximum):
    raw = _raw(name)
    if not raw:
        return float(default)
    try:
        value = float(raw)
    except (TypeError, ValueError) as error:
        raise ValueError(f"製片規則 {name} 必須是數字，收到：{raw!r}") from error
    if not math.isfinite(value) or value < minimum or value > maximum:
        raise ValueError(f"製片規則 {name}={raw!r} 超出允許範圍 {minimum}～{maximum}。")
    return value


def mini_story_rules():
    require_long_form_disabled()
    rules = {
        "source_min_chars": rule_int("MINI_STORY_SOURCE_MIN_CHARS", 100, 1, 10000),
        "small_source_max": rule_int("MINI_STORY_TARGET_SMALL_SOURCE_MAX", 8000, 1000, 100000),
        "medium_source_max": rule_int("MINI_STORY_TARGET_MEDIUM_SOURCE_MAX", 16000, 1001, 100000),
        "long_source_max": rule_int("MINI_STORY_TARGET_LONG_SOURCE_MAX", 30000, 1002, 100000),
        "small_min": rule_int("MINI_STORY_TARGET_SMALL_MIN_CHARS", 3000, 500, 30000),
        "small_max": rule_int("MINI_STORY_TARGET_SMALL_MAX_CHARS", 10000, 500, 100000),
        "medium_min": rule_int("MINI_STORY_TARGET_MEDIUM_MIN_CHARS", 3000, 500, 30000),
        "medium_max": rule_int("MINI_STORY_TARGET_MEDIUM_MAX_CHARS", 10000, 500, 100000),
        "long_min": rule_int("MINI_STORY_TARGET_LONG_MIN_CHARS", 3000, 500, 30000),
        "long_max": rule_int("MINI_STORY_TARGET_LONG_MAX_CHARS", 10000, 500, 100000),
        "very_long_min": rule_int("MINI_STORY_TARGET_VERY_LONG_MIN_CHARS", 3000, 500, 30000),
        "very_long_max": rule_int("MINI_STORY_TARGET_VERY_LONG_MAX_CHARS", 10000, 500, 100000),
        "minimum_ratio": rule_float("MINI_STORY_TRANSCRIPT_MIN_RATIO", 0.85, 0.50, 1.00),
        "maximum_overrun_percent": rule_float("MINI_STORY_TRANSCRIPT_MAX_OVERRUN_PERCENT", 0.0, 0.0, 100.0),
        "pre_tts_max_chars": rule_int("MINI_STORY_MAX_PRE_TTS_CHARS", 10000, 3000, 100000),
        "max_narration_minutes": (
            None if _raw("MINI_STORY_MAX_NARRATION_MINUTES").strip().lower() in {"unlimited", "none", "off"}
            else rule_float("MINI_STORY_MAX_NARRATION_MINUTES", 36.5, 20.0, 10000.0)
        ),
        "job_timeout_minutes": rule_int("MINI_STORY_JOB_TIMEOUT_MINUTES", 120, 30, 360),
    }
    if not (rules["small_source_max"] < rules["medium_source_max"] < rules["long_source_max"]):
        raise ValueError("Mini Story 原稿分段門檻必須依序遞增：small < medium < long。")
    for label in ("small", "medium", "long", "very_long"):
        if rules[f"{label}_min"] > rules[f"{label}_max"]:
            raise ValueError(f"Mini Story {label} 口播目標下限不可大於上限。")
    return rules


def daily_rules():
    rules = {
        "rss_min_articles": rule_int("DAILY_RSS_MIN_ARTICLES", 5, 1, 20),
        "rss_min_publishers": rule_int("DAILY_RSS_MIN_PUBLISHERS", 3, 1, 20),
        "rss_max_per_publisher": rule_int("DAILY_RSS_MAX_ARTICLES_PER_PUBLISHER", 4, 1, 20),
        "rss_candidate_limit": rule_int("DAILY_RSS_CANDIDATE_LIMIT", 10, 1, 30),
        "rss_freshness_hours": rule_int("DAILY_RSS_FRESHNESS_HOURS", 36, 1, 168),
        "rss_min_body_chars": rule_int("DAILY_RSS_MIN_BODY_CHARS", 120, 20, 5000),
        "rss_leading_selection_count": rule_int("DAILY_RSS_LEADING_SELECTION_COUNT", 4, 1, 20),
        "rss_min_substantive_articles": rule_int("DAILY_RSS_MIN_SUBSTANTIVE_ARTICLES", 3, 1, 20),
        "rss_min_research_items": rule_int("DAILY_RSS_MIN_RESEARCH_ITEMS", 1, 1, 12),
        "rss_research_window_days": rule_int("DAILY_RSS_RESEARCH_WINDOW_DAYS", 7, 1, 30),
        "job_timeout_minutes": rule_int("DAILY_JOB_TIMEOUT_MINUTES", 180, 30, 360),
    }
    if rules["rss_min_articles"] > rules["rss_candidate_limit"]:
        raise ValueError("每日晨報 RSS 最低新聞數不可大於候選新聞上限。")
    if rules["rss_leading_selection_count"] > rules["rss_candidate_limit"]:
        raise ValueError("每日晨報 RSS 前段檢查數不可大於候選新聞上限。")
    if rules["rss_min_substantive_articles"] > rules["rss_leading_selection_count"]:
        raise ValueError("每日晨報 RSS 深度新聞最低數不可大於前段檢查數。")
    return rules


def visual_qa_rules():
    """Numeric thresholds that can turn rendered-frame diagnostics into a publish blocker."""
    return {
        "black_mean_threshold": rule_float("PRODUCTION_VISUAL_BLACK_MEAN_THRESHOLD", 7.0, 3.0, 15.0),
        "black_std_threshold": rule_float("PRODUCTION_VISUAL_BLACK_STD_THRESHOLD", 5.0, 2.0, 12.0),
        "duplicate_difference_threshold": rule_float("PRODUCTION_VISUAL_DUPLICATE_DIFFERENCE_THRESHOLD", 1.0, 0.1, 5.0),
        "stall_ratio_threshold": rule_float("PRODUCTION_VISUAL_STALL_RATIO_THRESHOLD", 0.85, 0.60, 0.99),
        "main_still_run_warning_seconds": rule_float("PRODUCTION_VISUAL_MAIN_STILL_WARNING_SECONDS", 15.0, 6.0, 90.0),
        "luma_average_floor": rule_float("PRODUCTION_VISUAL_LUMA_AVERAGE_FLOOR", 40.0, 20.0, 80.0),
        "luma_minimum_floor": rule_float("PRODUCTION_VISUAL_LUMA_MINIMUM_FLOOR", 10.0, 5.0, 60.0),
        # 近靜止／空框量測（第五輪驗收方法，以實際幀像素差計算）：
        # 連續相鄰幀差低於此值且持續達近靜止最短秒數，計為近靜止時段；
        # 該段平均亮度低於空框亮度門檻，計為疑似空框時段。
        "near_static_difference_threshold": rule_float("PRODUCTION_VISUAL_NEAR_STATIC_DIFFERENCE_THRESHOLD", 2.0, 0.5, 5.0),
        "near_static_min_seconds": rule_float("PRODUCTION_VISUAL_NEAR_STATIC_MIN_SECONDS", 9.0, 3.0, 30.0),
        "empty_box_luma_threshold": rule_float("PRODUCTION_VISUAL_EMPTY_BOX_LUMA_THRESHOLD", 30.0, 15.0, 60.0),
    }


def _format_rows(rows):
    return "\n".join(f"| {name} | {value} | {description} |" for name, value, description in rows)


def render_summary(pipeline):
    if pipeline == "daily":
        r = daily_rules()
        rows = [
            ("有效新聞最低數", r["rss_min_articles"], "不足即停止晨報製片"),
            ("獨立來源最低數", r["rss_min_publishers"], "來源多樣性門檻"),
            ("每來源最多採用", r["rss_max_per_publisher"], "避免單一媒體壟斷"),
            ("候選新聞上限", r["rss_candidate_limit"], "抓取與挑選範圍"),
            ("新聞新鮮度窗口", f'{r["rss_freshness_hours"]} 小時', "超出窗口的新聞不納入"),
            ("新聞正文最低字數", r["rss_min_body_chars"], "標題不能當成完整新聞"),
            ("前段新聞檢查數", r["rss_leading_selection_count"], "深度門檻實際檢查的前段數量"),
            ("前段深度新聞最低數", r["rss_min_substantive_articles"], "不足即停止晨報製片"),
            ("研究 RSS 最低篇數", r["rss_min_research_items"], "不足即停止晨報製片"),
            ("研究 RSS 新鮮度", f'{r["rss_research_window_days"]} 天', "研究來源回溯窗口"),
            ("Workflow 最長執行時間", f'{r["job_timeout_minutes"]} 分鐘', "超時由 GitHub Actions 終止"),
        ]
        heading = "Render and Upload Podcast｜本次有效製片規則"
    else:
        r = mini_story_rules()
        rows = [
            ("CHATGPT.TXT 最低字數", r["source_min_chars"], "不足即停止；不改用其他腳本"),
            ("小型原稿分段上限", r["small_source_max"], "≤ 此值套用小型原稿目標"),
            ("中型原稿分段上限", r["medium_source_max"], "≤ 此值套用中型原稿目標"),
            ("大型原稿分段上限", r["long_source_max"], "≤ 此值套用大型原稿目標；以上套用超大型"),
            ("小型口播目標", f'{r["small_min"]}～{r["small_max"]}', "字元"),
            ("中型口播目標", f'{r["medium_min"]}～{r["medium_max"]}', "字元"),
            ("大型口播目標", f'{r["long_min"]}～{r["long_max"]}', "字元"),
            ("超大型口播目標", f'{r["very_long_min"]}～{r["very_long_max"]}', "字元"),
            ("逐幕濃縮最低完成比例", f'{r["minimum_ratio"]:.0%}', "低於目標下限比例即停止"),
            ("逐幕濃縮最高超出比例", f'{r["maximum_overrun_percent"]:.0f}%', "僅作目標容許值；實際硬上限與 TTS 前字數上限取較低值"),
            ("TTS 前口播字數上限", r["pre_tts_max_chars"], "逐幕濃縮與 TTS 共用硬上限；超過會在產生語音前停止"),
            ("實際 TTS 最長時間", (f'{r["max_narration_minutes"]:g} 分鐘' if r["max_narration_minutes"] is not None else "不設上限"), "Book Deep Dive 可不設上限；其他流程沿用各自設定"),
            ("Workflow 最長執行時間", f'{r["job_timeout_minutes"]} 分鐘', "超時由 GitHub Actions 終止"),
        ]
        heading = "Minimal Story｜本次有效製片規則"

    visual = visual_qa_rules()
    rows.extend([
        ("近乎全黑影格平均亮度門檻", visual["black_mean_threshold"], "低於此值且標準差也低於門檻，會標記黑畫面"),
        ("近乎全黑影格標準差門檻", visual["black_std_threshold"], "與平均亮度門檻同時成立才判定近乎全黑"),
        ("相鄰影格近似差異門檻", visual["duplicate_difference_threshold"], "低於此值視為近似重複影格"),
        ("停格影格比例門檻", f'{visual["stall_ratio_threshold"]:.0%}', "近似重複影格比例達此值即警告"),
        ("主影片連續停格警告秒數", f'{visual["main_still_run_warning_seconds"]:g} 秒', "達到此時長即警告；主影片警告會阻擋發布"),
        ("主影片平均亮度下限", f'{visual["luma_average_floor"]:g}', "平均亮度低於此值即警告（畫面偏暗）"),
        ("主影片最低亮度下限", f'{visual["luma_minimum_floor"]:g}', "單一抽樣影格亮度低於此值即警告"),
        ("近靜止相鄰影格差異門檻", visual["near_static_difference_threshold"], "連續相鄰幀差低於此值計為近靜止"),
        ("近靜止最短持續秒數", f'{visual["near_static_min_seconds"]:g} 秒', "近靜止持續達此秒數才列入時段"),
        ("疑似空框平均亮度門檻", visual["empty_box_luma_threshold"], "近靜止段平均亮度低於此值計為疑似空框"),
    ])
    fixed = [
        ("原稿章節完整性", "鎖定", "不可刪除章節或以其他來源替代"),
        ("旁白／投影片錨點與時間軸", "鎖定", "避免錯配、漏播或字幕失同步"),
        ("輸出影音檔有效性（FFprobe）", "鎖定", "缺影音串流、空檔或損壞檔不得發布"),
        ("主影片視覺品質阻擋條件", "鎖定", "可調整偵測門檻，但不能略過品質閘門"),
        ("主影片正式發布 QA 與發布素材檢查", "鎖定", "不提供關閉選項"),
    ]
    return (
        f"## {heading}\n\n"
        "| 規則 | 本次設定 | 說明 |\n|---|---:|---|\n"
        + _format_rows(rows)
        + "\n\n### 不開放調低或關閉的完整性／發布安全檢查\n\n"
        + "| 規則 | 狀態 | 原因 |\n|---|---|---|\n"
        + _format_rows(fixed)
        + "\n\n> 本次設定只影響本次 Workflow 執行。若要永久改變預設值，請修改 workflow_dispatch.inputs 預設值；不得把鎖定檢查改成可略過。\n"
    )


def main():
    parser = argparse.ArgumentParser(description="Validate and summarize effective production thresholds.")
    parser.add_argument("--pipeline", choices=("daily", "mini_story"), required=True)
    parser.add_argument("--github-summary", action="store_true")
    args = parser.parse_args()
    summary = render_summary(args.pipeline)
    print(summary)
    if args.github_summary:
        path = _raw("GITHUB_STEP_SUMMARY")
        if path:
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(summary + "\n")


if __name__ == "__main__":
    main()
