"""防詐騙宣導公開階段字幕閘門（Mo 2026-12-25 字幕完整呈現；
2026-12-29 早上寫死版型審計補洞）。

背景：build_anti_scam_episode.py 公開階段原本只查 review.json
自評 >=90 與 version 相符，就自行把主片/引流 Shorts 翻 public，
完全繞過 media/subtitle_gate（與 2026-12-28 下午 set_youtube_privacy
同形狀的繞道）。本模組讓翻公開與公開上傳同標準：主片與 Shorts
各自須有字幕證據且 subtitle_gate_reasons 為空，缺證據/未過
fail-closed 擋下，state 不變、影片維持 unlisted。

證據來源（不需改 workflow，任一即可；主片/Shorts 分開查，
同一份證據不得同時充當兩支）：
1. review.json 內 subtitle_evidence_main / subtitle_evidence_shorts
   （dict），或 subtitle_evidence: {"main": {...}, "shorts": {...}}。
2. 集目錄 subtitle_evidence_main.json / subtitle_evidence_shorts.json。
3. episodes/subtitle_evidence/<video_id>.json（與
   set_youtube_privacy 相同慣例）。
4. 環境變數 SUBTITLE_EVIDENCE_MAIN_PATH /
   SUBTITLE_EVIDENCE_SHORTS_PATH 指向的 JSON 檔。

證據格式見 media/subtitle_gate.py docstring（逐幕字幕逐字覆蓋
旁白、保留區幾何、每 10 秒抽幀逐張填寫）。
"""
from __future__ import annotations

import json
import os
from pathlib import Path


def _load_json_file(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def _evidence_for(kind, review, ep_dir, root, video_id, environ):
    """依序找 kind（main/shorts）的字幕證據 dict；找不到回 None。"""
    if isinstance(review, dict):
        direct = review.get(f"subtitle_evidence_{kind}")
        if isinstance(direct, dict) and direct:
            return direct
        nested = review.get("subtitle_evidence")
        if isinstance(nested, dict):
            per_kind = nested.get(kind)
            if isinstance(per_kind, dict) and per_kind:
                return per_kind
    env_path = environ.get(f"SUBTITLE_EVIDENCE_{kind.upper()}_PATH")
    if env_path:
        evidence = _load_json_file(env_path)
        if isinstance(evidence, dict) and evidence:
            return evidence
    if ep_dir is not None:
        evidence = _load_json_file(
            Path(ep_dir) / f"subtitle_evidence_{kind}.json")
        if isinstance(evidence, dict) and evidence:
            return evidence
    if root is not None and video_id:
        evidence = _load_json_file(
            Path(root) / "episodes" / "subtitle_evidence"
            / f"{video_id}.json")
        if isinstance(evidence, dict) and evidence:
            return evidence
    return None


def anti_scam_subtitle_gate_reasons(review, ep_dir, root, main_id,
                                    shorts_id, environ=None):
    """主片+Shorts 翻公開前的字幕閘門；空 list＝通過。

    任一支缺 video_id、缺證據或證據未過 subtitle_gate，
    都回理由（fail-closed），呼叫端不得翻 public。
    """
    from media.subtitle_gate import subtitle_gate_reasons

    environ = os.environ if environ is None else environ
    reasons = []
    for kind, video_id in (("main", main_id), ("shorts", shorts_id)):
        if not video_id:
            reasons.append(
                f"{kind}:subtitle_evidence_missing:缺 {kind} video_id，"
                "無法核對字幕證據，不得公開")
            continue
        evidence = _evidence_for(
            kind, review, ep_dir, root, video_id, environ)
        for reason in subtitle_gate_reasons(evidence, f"anti_scam_{kind}"):
            reasons.append(f"{kind}:{reason}")
    return reasons
