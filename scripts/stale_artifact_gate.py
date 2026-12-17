"""舊產物發布閘門（Mo 2026-12-17 09:48 CST）。

近期功能與簡報技巧大幅更新，舊影片不得直接公開；相關影片必須
重做並重新檢查。本模組以「管線版本紀元」為界：紀元之前產出的
成片，公開上傳或由不公開轉公開一律擋下，必須以新管線重做。

產出時間判定順序（mtime 不可信：artifact 下載會刷新）：
1. 呼叫端明確傳入 produced_at（publish_bundle.json 戳記）
2. 環境變數 ARTIFACT_PRODUCED_AT（ISO8601）
3. 旁車檔 <影片路徑>.produced.json 的 produced_at
4. 本機檔案 mtime（僅限非 GitHub Actions 環境）
GitHub Actions 上無戳記＝無法證明是新管線產物，公開直接擋下。

唯一例外：Mo 本人核准時設 MO_APPROVED_STALE_PUBLISH=1。
"""
import json
import os
from datetime import datetime, timezone

# 管線版本紀元：Mo 定版時刻 2026-12-17 09:48 Asia/Taipei。
PIPELINE_EPOCH = datetime(2026, 12, 17, 1, 48, tzinfo=timezone.utc)
PIPELINE_EPOCH_ISO = "2026-12-17T09:48:00+08:00"


class StaleArtifactError(RuntimeError):
    pass


def _parse(value):
    if not value:
        return None
    text = str(value).strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def stamp_fields():
    """write_publish_bundle 用的產出戳記。"""
    return {
        "produced_at": datetime.now(timezone.utc).isoformat(),
        "pipeline_epoch": PIPELINE_EPOCH_ISO,
        "git_sha": os.environ.get("GITHUB_SHA") or "",
    }


def _produced_at(path, produced_at=None):
    parsed = _parse(produced_at) or _parse(os.environ.get("ARTIFACT_PRODUCED_AT"))
    if parsed:
        return parsed, "戳記"
    sidecar = f"{path}.produced.json" if path else ""
    if sidecar and os.path.isfile(sidecar):
        try:
            with open(sidecar, encoding="utf-8") as fh:
                parsed = _parse(json.load(fh).get("produced_at"))
        except (OSError, ValueError, AttributeError):
            parsed = None
        if parsed:
            return parsed, "旁車戳記"
    if os.environ.get("GITHUB_ACTIONS") == "true":
        # 同一 run 內渲染＋上傳（render/book/special/minimal workflow 標記）
        # 產物必然是新管線；跨 run 下載 artifact 發布無此標記，必須帶戳記。
        if os.environ.get("FRESH_RENDER_IN_THIS_RUN") == "1":
            return datetime.now(timezone.utc), "同 run 渲染"
        return None, "GitHub 上無產出戳記（下載 mtime 不可信）"
    if path and os.path.isfile(path):
        return datetime.fromtimestamp(os.path.getmtime(path), timezone.utc), "檔案 mtime"
    return None, "無產出時間證據"


def assert_public_fresh(path, privacy_status, produced_at=None, asset="影片"):
    """公開前檢查；unlisted/private 不擋（驗收流程照常）。"""
    if str(privacy_status or "").strip().lower() != "public":
        return
    if os.environ.get("MO_APPROVED_STALE_PUBLISH") == "1":
        print(f"[舊產物閘門] {asset} 經 Mo 核准例外公開：{path}")
        return
    produced, source = _produced_at(path, produced_at)
    if produced is None or produced < PIPELINE_EPOCH:
        when = produced.isoformat() if produced else "不明"
        raise StaleArtifactError(
            f"{asset} 是管線紀元（{PIPELINE_EPOCH_ISO}）之前的舊產物"
            f"（產出時間 {when}，依據：{source}），不得直接公開。"
            "請以新管線重做並重新檢查後再發布（Mo 2026-12-17 規則）。"
        )
    print(f"[舊產物閘門] {asset} 產出時間 {produced.isoformat()}（{source}），通過。")


def assert_existing_video_public_fresh(published_at, privacy_status, video_id=""):
    """已上傳影片轉公開檢查：上傳時間早於紀元＝舊產物，擋下。"""
    if str(privacy_status or "").strip().lower() != "public":
        return
    if os.environ.get("MO_APPROVED_STALE_PUBLISH") == "1":
        print(f"[舊產物閘門] {video_id} 經 Mo 核准例外公開。")
        return
    uploaded = _parse(published_at)
    if uploaded is None or uploaded < PIPELINE_EPOCH:
        raise StaleArtifactError(
            f"影片 {video_id} 上傳時間 {published_at or '不明'} 早於管線紀元"
            f"（{PIPELINE_EPOCH_ISO}），屬舊產物，不得轉公開。"
            "請重做新版上傳（Mo 2026-12-17 規則）。"
        )
