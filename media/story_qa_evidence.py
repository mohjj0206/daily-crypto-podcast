"""Story／Book 主片 manifest QA 證據組裝（run 50941457994 修復）。

production_quality_audit.check_ending_cta 只認 manifest extra.ending；
Daily scene_engine／main_renderer 與 Shorts 都已接線，唯獨共用 Mini
Story 主片（Book Deep Dive 走此引擎）漏傳，核心維度 ending_cta 永遠
not_checked，2026-12-22 核心維度硬閘門上線後主片渲染成功仍被
qa_dimensions_not_checked 擋下（Publishing blocked）。

片尾實際由 media_engine.create_outro_frame() 以 ENDING_CTA_TITLE 繪製、
create_outro_video(outro_duration) 拼接，證據與成片一致，不是假裝通過。
subtitle_window 起點是旁白起點（片頭後），不是 0：寫 0 會讓字幕覆蓋率
把片頭算成空窗。
"""
from __future__ import annotations

from media.branding import ENDING_CTA_TITLE


def story_main_manifest_extra(*, applied_slides, subtitle_timeline,
                              narration_segments, slide_layout_audit,
                              intro_duration, dialogue_end, closing_chapter,
                              outro_duration):
    """組裝 story 主片 write_broll_output_report 的 extra 證據。"""
    return {
        "applied_slides": applied_slides,
        "subtitle_timeline": subtitle_timeline,
        "narration_segments": narration_segments,
        "slide_layout_audit": slide_layout_audit,
        "ending": {
            "outro_duration_seconds": round(float(outro_duration), 3),
            "closing_chapter": str(closing_chapter or "").strip()
            or "片尾互動與推薦影片",
            "outro_cta": ENDING_CTA_TITLE,
        },
        "subtitle_window": {
            "start_seconds": round(float(intro_duration), 3),
            "end_seconds": round(float(dialogue_end), 3),
        },
    }
