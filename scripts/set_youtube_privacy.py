"""把已上傳影片的隱私狀態改為指定值（Mo 驗收後公開用）。

環境變數：YT_VIDEO_IDS（逗號分隔）、YT_PRIVACY_STATUS（public/unlisted/private）。
只改 status.privacyStatus，不動標題/說明/其他欄位；改完讀回確認。

字幕閘門（Mo 2026-12-25；2026-12-28 下午審計補洞）：改為
public 與公開上傳同標準，須以 SUBTITLE_EVIDENCE_PATH 提供
字幕證據 JSON 且 subtitle_gate_reasons 為空，缺證據或未過
fail-closed 擋下（先前 unlisted 上傳只警告、再由此翻公開
可完全繞過字幕閘門，今日 Shorts mIZ0hSNpXTg 即此形狀：
frame_checks 全 null、字幕重點句濃縮仍公開）。改為
unlisted/private 不受限（下架／收回永遠放行）。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import youtube_uploader
from scripts.stale_artifact_gate import assert_existing_video_public_fresh


def _load_evidence(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def _subtitle_gate_check(privacy_status, video_ids=()):
    if str(privacy_status or "").strip().lower() != "public":
        return
    from media.subtitle_gate import subtitle_gate_reasons
    env_path = os.environ.get("SUBTITLE_EVIDENCE_PATH")
    # 證據來源：SUBTITLE_EVIDENCE_PATH（共用），或逐支
    # episodes/subtitle_evidence/<video_id>.json（workflow 無法
    # 傳 env 時把證據 commit 進 repo 即可，不需改 workflow）。
    targets = list(video_ids) or [""]
    for video_id in targets:
        evidence = _load_evidence(env_path) if env_path else None
        if evidence is None and video_id:
            evidence = _load_evidence(os.path.join(
                "episodes", "subtitle_evidence", f"{video_id}.json"))
        reasons = subtitle_gate_reasons(evidence, "set_privacy")
        if reasons:
            raise RuntimeError(
                "[Subtitle Gate] 字幕閘門擋公開（翻公開與公開上傳"
                "同標準，須 SUBTITLE_EVIDENCE_PATH 或 "
                "episodes/subtitle_evidence/<video_id>.json "
                f"證據通過）{video_id}: " + "；".join(reasons))


def _quality_gate_check(privacy_status, video_ids=()):
    if str(privacy_status or "").strip().lower() != "public":
        return
    from scripts.quality_gate import quality_gate_reasons
    env_path = os.environ.get("QUALITY_EVIDENCE_PATH")
    for video_id in list(video_ids) or [""]:
        evidence = _load_evidence(env_path) if env_path else None
        if evidence is None and video_id:
            evidence = _load_evidence(os.path.join(
                "episodes", "quality_evidence", f"{video_id}.json"))
        reasons = quality_gate_reasons(evidence)
        if reasons:
            raise RuntimeError("[Quality Gate] 90分門檻擋公開 "
                f"{video_id}: " + ";".join(reasons))


def main():
    ids = [v.strip() for v in str(os.environ.get("YT_VIDEO_IDS") or "").split(",") if v.strip()]
    privacy = youtube_uploader.env_privacy_status()
    if not ids:
        raise SystemExit("YT_VIDEO_IDS 為空")
    _subtitle_gate_check(privacy, ids)
    _quality_gate_check(privacy, ids)
    youtube = youtube_uploader.build_youtube_client()
    import time

    for video_id in ids:
        # 先讀現有 status，保留其他欄位（embeddable/license 等）只改隱私，
        # 避免部分更新被 API 拒絕或重置。
        cur = youtube.videos().list(part="status,snippet", id=video_id).execute()
        items = cur.get("items") or []
        if not items:
            raise SystemExit(f"{video_id} 找不到影片")
        assert_existing_video_public_fresh(
            (items[0].get("snippet") or {}).get("publishedAt"), privacy, video_id)
        status = dict(items[0].get("status") or {})
        title = items[0]["snippet"]["title"]
        print(f"{video_id} before={status.get('privacyStatus')} title={title}")
        if status.get("privacyStatus") != privacy:
            status["privacyStatus"] = privacy
            status.pop("publishAt", None)
            resp = youtube.videos().update(
                part="status", body={"id": video_id, "status": status}
            ).execute()
            print(f"{video_id} update_response={resp.get('status')}")
        actual = None
        for _ in range(12):
            resp = youtube.videos().list(part="status", id=video_id).execute()
            items = resp.get("items") or []
            actual = items[0]["status"]["privacyStatus"] if items else "unknown"
            if actual == privacy:
                break
            time.sleep(5)
        print(f"{video_id} privacy={actual} title={title}")
        if actual != privacy:
            raise SystemExit(f"{video_id} 隱私狀態未改為 {privacy}（實際 {actual}）")


if __name__ == "__main__":
    main()
