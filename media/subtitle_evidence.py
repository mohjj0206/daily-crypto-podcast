"""字幕證據生產端共用產出（Mo 2026-12-25 字幕完整呈現）。

閘門在 media/subtitle_gate.py；本模組負責各產線生產端把逐幕
旁白／燒入字幕／版型幾何／每 10 秒抽幀核對組裝成共用
subtitle_evidence 格式，寫 JSON 並自檢。日報／喵懂／新手
bundle、好書 QA、Shorts builders、比特汪、名人訪談共用
同一格式，不再各寫一份或繞過 bundle。

誠實邊界：
- subtitle_bbox／font_size_px／reserved_zone 必須來自該線
  實際版型常數（呼叫端傳 layout，或用下方有出處的 preset），
  不得為了過閘門編造幾何。
- frame_checks 三欄（visible/readable/occluded）必須由執行者
  逐張親眼看完每 10 秒截圖後填；本模組只產骨架（null），
  絕不自動填 True。未填時閘門 fail-closed。
- 字幕文字必須是實際燒入文字；呼叫端只有旁白時，字幕欄
  留空會被閘門擋下，提醒生產端補真字幕紀錄，不得拿旁白
  冒充字幕（allow_narration_as_subtitle 僅供字幕確實逐字
  燒入旁白的產線明示使用，並在證據標記來源）。
"""
from __future__ import annotations

import json
import os

# 版型 preset：值須對照各線 builder 實際常數，改版型時同步改
# 這裡並註明出處。bbox/reserved_zone 正規化 0-1。
LAYOUT_PRESETS = {
    # 比特汪 1280x720：字幕白字底部置中單行約 42px、底部邊距
    # 約 36px（sample3 layout-spec）；保留區 y 620-692。
    "bitdog_720p": {
        "frame_width": 1280, "frame_height": 720,
        "reserved_zone": [64/1280, 620/720, 1190/1280, 684/720],
        "subtitle_bbox": [80/1280, 626/720, 1200/1280, 680/720],
        "font_size_px": 42, "line_count": 1,
    },
    # 名人訪談 1280x720（erchuang_scaffold SUBTITLE_LAYOUT）：
    # margin_l/r 48、margin_v 28、評論黃字 64px、原片 58px、
    # 貓 overlay (992,340,260x260) 底 600 在字幕頂 615 上方。
    "erchuang_720p": {
        "frame_width": 1280, "frame_height": 720,
        "reserved_zone": [48/1280, 615/720, 1232/1280, 692/720],
        "subtitle_bbox": [48/1280, 615/720, 1232/1280, 692/720],
        "font_size_px": 64, "line_count": 1,
        "occluders": {"host": [992/1280, 340/720, 1252/1280, 600/720]},
    },
    # 日報/教學 broadcast ASS（media/broadcast_subtitles.py）：
    # 66pt、pos 中心 y=0.95H、MarginL/R 360 避主持、單行。
    "broadcast_ass": {
        "reserved_zone": [0.02, 0.80, 0.98, 0.99],
        "subtitle_bbox": [360/1920, 0.95-80/1080, 1560/1920, 0.95],
        "font_size_px": 66, "line_count": 1,
    },
    # 喵懂/好書 story ASS（media/story_subtitles.py build_ass）：
    # 54pt、MarginL/R 120、MarginV 18、單行輪播。
    "story_ass": {
        "reserved_zone": [0.02, 0.80, 0.98, 0.99],
        "subtitle_bbox": [120/1920, 0.99-72/1080, 1800/1920, 0.99],
        "font_size_px": 54, "line_count": 1,
    },
    # Shorts GROK v4 1080x1920：字幕 pill 左置 38+48 兩行、
    # 底 1534、center 480（v4Rr5apHPCE 量測）。
    "shorts_grok_1080x1920": {
        "frame_width": 1080, "frame_height": 1920,
        "reserved_zone": [0.02, 1330 / 1920, 0.98, 1560 / 1920],
        "subtitle_bbox": [48 / 1080, 1400 / 1920, 1032 / 1080,
                          1534 / 1920],
        "font_size_px": 48, "line_count": 2,
    },
}

_NARRATION_KEYS = ("narration_text", "narration", "anchor_text",
                   "spoken_text", "voice_text", "text")
_SUBTITLE_KEYS = ("subtitle_text", "subtitle", "burned_subtitle",
                  "subtitle_lines", "caption", "caption_text")
_EMPHASIS_KEYS = ("emphasis_text", "flame_text", "flame")


def _first(scene, keys):
    for key in keys:
        value = scene.get(key)
        if isinstance(value, (list, tuple)):
            joined = " ".join(str(v) for v in value if str(v).strip())
            if joined.strip():
                return joined
        elif value is not None and str(value).strip():
            return str(value)
    return ""


def _seconds(scene, *keys):
    for key in keys:
        value = scene.get(key)
        if isinstance(value, (int, float)):
            return float(value)
    return None


def normalize_scene(scene, index, layout=None,
                    allow_narration_as_subtitle=False):
    """把各線逐幕 dict 正規化成 subtitle_evidence scene。"""
    layout = layout or {}
    narration = _first(scene, _NARRATION_KEYS)
    subtitle = _first(scene, _SUBTITLE_KEYS)
    subtitle_source = scene.get("subtitle_source") \
        or ("burned" if subtitle else "")
    if not subtitle and allow_narration_as_subtitle and narration:
        subtitle = narration
        subtitle_source = "narration_verbatim_burned"
    start = _seconds(scene, "start_seconds", "start", "t_start")
    end = _seconds(scene, "end_seconds", "end", "t_end")
    duration = _seconds(scene, "duration_seconds", "seconds",
                        "duration")
    if start is not None and end is None and duration:
        end = start + duration
    emphasis_text = _first(scene, _EMPHASIS_KEYS)
    emphasis = bool(scene.get("emphasis") or scene.get("is_emphasis")
                    or emphasis_text
                    or str(scene.get("subtitle_mode") or "").lower()
                    in ("emphasis", "flame"))
    out = {
        "scene": scene.get("scene", scene.get("id", index + 1)),
        "narration_text": narration,
        "subtitle_text": subtitle,
        "emphasis": emphasis,
    }
    if subtitle_source:
        out["subtitle_source"] = subtitle_source
    if emphasis_text:
        out["emphasis_text"] = emphasis_text
    if start is not None:
        out["start_seconds"] = start
    if end is not None:
        out["end_seconds"] = end
    if duration:
        out["duration_seconds"] = duration
    bbox = scene.get("subtitle_bbox") or scene.get("bbox") \
        or layout.get("subtitle_bbox")
    if bbox is not None:
        out["subtitle_bbox"] = bbox
    font = scene.get("font_size_px") or scene.get("font_size") \
        or layout.get("font_size_px")
    if font:
        out["font_size_px"] = font
    lines = scene.get("line_count") or scene.get("lines") \
        or layout.get("line_count")
    if isinstance(lines, (list, tuple)):
        lines = len(lines)
    if lines:
        out["line_count"] = lines
    if scene.get("reserved_zone") is not None:
        out["reserved_zone"] = scene["reserved_zone"]
    occluders = scene.get("occluders") or layout.get("occluders")
    if occluders:
        out["occluders"] = occluders
    return out


def frame_check_skeleton(duration_seconds, frame_dir="frames"):
    """每 10 秒抽幀骨架；三欄 null 待逐張親眼核對填寫。"""
    duration = float(duration_seconds or 0)
    times = list(range(5, int(duration), 10)) \
        or [round(max(0.0, duration / 2), 3)]
    return [{
        "time_seconds": t,
        "frame": os.path.join(frame_dir, f"t{int(t):04d}.jpg"),
        "subtitle_visible": None,
        "subtitle_readable": None,
        "subtitle_occluded": None,
    } for t in times]


def build_subtitle_evidence(scenes, duration_seconds=None,
                            frame_width=None, frame_height=None,
                            layout=None, layout_preset=None,
                            frame_checks=None, pipeline="",
                            allow_narration_as_subtitle=False):
    """組裝共用 subtitle_evidence dict（不寫檔、不填抽幀結論）。"""
    merged_layout = {}
    if layout_preset:
        if layout_preset not in LAYOUT_PRESETS:
            raise ValueError(f"未知 layout_preset：{layout_preset}")
        merged_layout.update(LAYOUT_PRESETS[layout_preset])
    if layout:
        merged_layout.update(layout)
    normalized = [
        normalize_scene(scene, index, merged_layout,
                        allow_narration_as_subtitle)
        for index, scene in enumerate(scenes or [])
        if isinstance(scene, dict)
    ]
    # 逐幕時間缺漏時依序累計 duration 補 start/end（只用既有
    # 時長，不編造）；總時長缺漏時以逐幕加總。
    cursor = 0.0
    for scene in normalized:
        if "start_seconds" not in scene and scene.get("duration_seconds"):
            scene["start_seconds"] = cursor
            scene["end_seconds"] = cursor + scene["duration_seconds"]
        if scene.get("end_seconds") is not None:
            cursor = max(cursor, float(scene["end_seconds"]))
        elif scene.get("duration_seconds"):
            cursor += float(scene["duration_seconds"])
    duration = duration_seconds or (cursor or None)
    evidence = {
        "pipeline": pipeline,
        "duration_seconds": duration,
        "frame_width": frame_width or merged_layout.get("frame_width"),
        "frame_height": frame_height
        or merged_layout.get("frame_height"),
        "scenes": normalized,
        "frame_checks": frame_checks if frame_checks is not None
        else frame_check_skeleton(duration or 0),
    }
    if merged_layout.get("reserved_zone") is not None:
        evidence["reserved_zone"] = merged_layout["reserved_zone"]
    if layout_preset:
        evidence["layout_preset"] = layout_preset
    return evidence


def subtitle_evidence_reasons(evidence, pipeline=""):
    from media.subtitle_gate import subtitle_gate_reasons
    return subtitle_gate_reasons(evidence, pipeline)


def write_subtitle_evidence(path, scenes, **kwargs):
    """組裝＋寫 JSON＋自檢，回 (evidence, reasons)。

    reasons 非空代表證據未過閘門（常見：frame_checks 未逐張
    填寫）；呼叫端須把 reasons 寫進 bundle/QA，不得宣稱通過。
    """
    evidence = build_subtitle_evidence(scenes, **kwargs)
    reasons = subtitle_evidence_reasons(
        evidence, kwargs.get("pipeline", ""))
    evidence["subtitle_gate_reasons"] = reasons
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(evidence, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return evidence, reasons


def attach_to_bundle(bundle, evidence_path, reasons):
    """把字幕證據掛進 publish bundle（公開複核讀這兩個欄位）。"""
    bundle["subtitle_evidence"] = str(evidence_path)
    bundle["subtitle_evidence_path"] = str(evidence_path)
    bundle["subtitle_gate_reasons"] = list(reasons or [])
    return bundle


def _ass_time(value):
    parts = str(value).strip().split(":")
    if len(parts) != 3:
        return None
    try:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 \
            + float(parts[2])
    except ValueError:
        return None


def parse_ass_subtitles(path):
    """解析 ASS 燒入字幕：回 (scenes, play_res_x, play_res_y)。

    Dialogue 事件是實際燒入文字與時間；旁白欄以字幕文字填
    （字幕即旁白逐句燒入的產線），並標 subtitle_source=ass。
    Style 字級取 Default/第一個 style 的 Fontsize。
    """
    import re
    scenes = []
    play_x = play_y = None
    font_size = None
    style_fields = []
    event_fields = []
    section = ""
    with open(path, encoding="utf-8", errors="replace") as handle:
        for raw in handle:
            line = raw.strip()
            if line.startswith("[") and line.endswith("]"):
                section = line.lower()
                continue
            if line.lower().startswith("playresx:"):
                play_x = int(float(line.split(":", 1)[1]))
            elif line.lower().startswith("playresy:"):
                play_y = int(float(line.split(":", 1)[1]))
            elif section.startswith("[v4") and line.startswith("Format:"):
                style_fields = [f.strip() for f in
                                line.split(":", 1)[1].split(",")]
            elif section.startswith("[v4") and line.startswith("Style:"):
                values = line.split(":", 1)[1].split(",")
                row = dict(zip(style_fields, values))
                if font_size is None and row.get("Fontsize"):
                    try:
                        font_size = float(row["Fontsize"])
                    except ValueError:
                        pass
            elif section == "[events]" and line.startswith("Format:"):
                event_fields = [f.strip() for f in
                                line.split(":", 1)[1].split(",")]
            elif section == "[events]" and line.startswith("Dialogue:"):
                payload = line.split(":", 1)[1]
                # Text 欄可含逗號：只切前 len(fields)-1 個逗號。
                parts = payload.split(",", max(len(event_fields) - 1, 0))
                row = dict(zip(event_fields, parts))
                text = re.sub(r"\{[^}]*\}", "",
                              row.get("Text", "")).strip()
                text = text.replace("\\N", "\n").replace("\\n", "\n")
                if not text:
                    continue
                start = _ass_time(row.get("Start", ""))
                end = _ass_time(row.get("End", ""))
                scene = {
                    "scene": len(scenes) + 1,
                    "narration_text": text.replace("\n", ""),
                    "subtitle_text": text.replace("\n", ""),
                    "subtitle_source": "ass",
                    "line_count": text.count("\n") + 1,
                }
                if start is not None:
                    scene["start_seconds"] = start
                if end is not None:
                    scene["end_seconds"] = end
                if font_size:
                    scene["font_size_px"] = font_size
                scenes.append(scene)
    return scenes, play_x, play_y


def evidence_from_ass(ass_path, duration_seconds=None, layout=None,
                      layout_preset=None, frame_checks=None,
                      pipeline=""):
    """由 ASS 字幕檔組裝 subtitle_evidence（幾何由 layout 補）。"""
    scenes, play_x, play_y = parse_ass_subtitles(ass_path)
    if duration_seconds is None and scenes:
        duration_seconds = max(
            (s.get("end_seconds") or 0) for s in scenes) or None
    evidence = build_subtitle_evidence(
        scenes, duration_seconds=duration_seconds,
        frame_width=play_x, frame_height=play_y, layout=layout,
        layout_preset=layout_preset, frame_checks=frame_checks,
        pipeline=pipeline)
    evidence["subtitle_source_file"] = str(ass_path)
    return evidence


def write_evidence_from_ass(path, ass_path, **kwargs):
    evidence = evidence_from_ass(ass_path, **kwargs)
    reasons = subtitle_evidence_reasons(
        evidence, kwargs.get("pipeline", ""))
    evidence["subtitle_gate_reasons"] = reasons
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(evidence, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return evidence, reasons


def produce_for_bundle(ass_path, out_path="subtitle_evidence.json",
                       layout_preset=None, pipeline="",
                       duration_seconds=None, frame_checks=None):
    """生產端一鍵產證據：回 (evidence_path_or_None, reasons)。

    ASS 不存在／解析失敗不假裝通過：回 None＋missing 理由，
    呼叫端照樣寫進 bundle，公開 fail-closed。
    """
    if not ass_path or not os.path.isfile(ass_path):
        return None, [f"subtitle_evidence_missing:找不到字幕檔 "
                      f"{ass_path}，無法產出字幕證據"]
    try:
        _evidence, reasons = write_evidence_from_ass(
            out_path, ass_path, layout_preset=layout_preset,
            pipeline=pipeline, duration_seconds=duration_seconds,
            frame_checks=frame_checks)
    except Exception as exc:  # 解析失敗同樣 fail-closed，不吞
        return None, [f"subtitle_gate_error:字幕證據產出失敗：{exc}"]
    return str(out_path), reasons


def enforce_subtitle_gate(evidence_path, privacy, pipeline=""):
    """上傳端複核：公開缺證據/未過擋下，不公開警告放行。

    回 reasons list。名人訪談/比特汪等繞 bundle 的上傳路徑
    共用，避免各寫一份或繞過閘門。
    """
    evidence = None
    if evidence_path and os.path.isfile(str(evidence_path)):
        try:
            with open(evidence_path, encoding="utf-8") as handle:
                evidence = json.load(handle)
        except (OSError, ValueError):
            evidence = None
    reasons = subtitle_evidence_reasons(evidence, pipeline)
    if reasons:
        if str(privacy or "").strip().lower() == "public":
            raise RuntimeError(
                "[Subtitle Gate] 字幕閘門擋公開：" + "；".join(reasons))
        print("[Subtitle Gate] 字幕閘門未過（不公開放行，公開前"
              "必須補字幕證據）：" + "；".join(reasons))
    return reasons
