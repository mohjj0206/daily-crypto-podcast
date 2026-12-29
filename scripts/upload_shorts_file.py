"""上傳 repo 內一支已做好的 Shorts 檔案（引流 Shorts 用）。

環境變數：SHORTS_PATH、SHORTS_TITLE、SHORTS_DESCRIPTION、YT_PRIVACY_STATUS。
說明欄第一行應放主片連結（呼叫端負責組好）。

字幕完整呈現閘門（Mo 2026-12-25，media/subtitle_gate.py）：
公開上傳須以 SUBTITLE_EVIDENCE_PATH 提供字幕證據 JSON
（逐幕字幕／保留區幾何／每 10 秒抽幀核對），缺證據或未過
擋公開；不公開驗收上傳放行並警告，先看片補證據。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import youtube_uploader


def _subtitle_gate_check(privacy_status):
    from media.subtitle_gate import subtitle_gate_reasons
    evidence = None
    path = os.environ.get("SUBTITLE_EVIDENCE_PATH")
    if not path:
        # build_shorts_grok 把 subtitle_evidence.json 寫在成片旁；
        # workflow 未傳 SUBTITLE_EVIDENCE_PATH 時自動找同目錄證據。
        sibling = os.path.join(
            os.path.dirname(os.environ.get("SHORTS_PATH") or ""),
            "subtitle_evidence.json")
        if os.path.isfile(sibling):
            path = sibling
    if path:
        try:
            with open(path, encoding="utf-8") as handle:
                evidence = json.load(handle)
        except (OSError, ValueError):
            evidence = None
    reasons = subtitle_gate_reasons(evidence, "shorts")
    if not reasons:
        return
    if str(privacy_status or "").strip().lower() == "public":
        raise RuntimeError("[Subtitle Gate] 字幕閘門擋公開："
                           + "；".join(reasons))
    print("[Subtitle Gate] Shorts 字幕閘門未過（不公開放行，"
          "公開前必須補字幕證據）：" + "；".join(reasons))


def _freshness_gate_check(privacy_status):
    # 生產載體新鮮度（2026-12-29 下午審計）：舊集分支落後 main
    # 245 commit、字幕覆蓋閘門不在分支上仍公開。公開 fail-closed。
    from media.production_freshness import head_freshness_reasons
    reasons, checked = head_freshness_reasons()
    if not reasons:
        print(f"[Freshness Gate] checked={checked} behind_ok=True")
        return
    if str(privacy_status or "").strip().lower() == "public":
        raise RuntimeError("[Freshness Gate] " + "；".join(reasons))
    print("[Freshness Gate] 載體分支落後 main（不公開放行，"
          "公開前先合併 main）：" + "；".join(reasons))


def _quality_gate_check(privacy_status):
    from scripts.quality_gate import quality_gate_reasons
    evidence = None
    path = os.environ.get("QUALITY_EVIDENCE_PATH")
    if not path:
        sibling = os.path.join(os.path.dirname(
            os.environ.get("SHORTS_PATH") or ""), "quality_evidence.json")
        if os.path.isfile(sibling):
            path = sibling
    if path:
        try:
            with open(path, encoding="utf-8") as handle:
                evidence = json.load(handle)
        except (OSError, ValueError):
            evidence = None
    reasons = quality_gate_reasons(evidence)
    if not reasons:
        return
    if str(privacy_status or "").strip().lower() == "public":
        raise RuntimeError("[Quality Gate] 90分門檻擋公開：" + ";".join(reasons))
    print("[Quality Gate] 未達90/缺證據（不公開放行）：" + ";".join(reasons))


def main():
    path = os.environ["SHORTS_PATH"]
    title = os.environ["SHORTS_TITLE"]
    description = os.environ.get("SHORTS_DESCRIPTION") or ""
    privacy_status = youtube_uploader.env_privacy_status()
    _freshness_gate_check(privacy_status)
    _subtitle_gate_check(privacy_status)
    _quality_gate_check(privacy_status)
    youtube = youtube_uploader.build_youtube_client()
    video_id = youtube_uploader._insert_video(
        youtube, path, title, description,
        ["Shorts", "比特幣", "BTC", "加密貨幣", "幣圈晨報"],
        "引流 Shorts", privacy_status=privacy_status,
    )
    print(f"Uploaded funnel Shorts: {video_id}")
    print(f"https://youtube.com/shorts/{video_id}")


if __name__ == "__main__":
    main()
