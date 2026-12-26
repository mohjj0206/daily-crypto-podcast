#!/usr/bin/env python3
"""比特汪長片上傳（參數化，預設 unlisted，絕不預設 public）。

由 .github/workflows/bitdog.yml 在 test_mode=false 時呼叫；也可手動用
環境變數呼叫。標題/說明/縮圖/tags 來源優先序：環境變數覆寫 >
episode JSON 的 publish 區塊 > episode title / 預設 tags。

環境變數：
  BITDOG_EPISODE            episode JSON 路徑（必填）
  BITDOG_VIDEO              成片 mp4 路徑（預設 out/bitdog/<episode_id>.mp4）
  BITDOG_OUT_DIR            渲染輸出目錄（預設 out/bitdog）
  BITDOG_TITLE              標題覆寫
  BITDOG_DESCRIPTION_FILE   說明檔路徑覆寫（repo 內）
  BITDOG_TAGS               tags 覆寫（逗號分隔）
  BITDOG_THUMBNAIL          縮圖路徑覆寫（預設 <out>/thumbnail.jpg）
  YT_PRIVACY_STATUS         unlisted（預設）/ private / public；
                            非法值由 youtube_uploader.env_privacy_status
                            退回 unlisted，絕不誤公開。
  TEST_MODE=true            直接拒絕上傳（fail-closed，workflow 另有閘門）

成功後印 VIDEO_ID=<id> 與 watch 連結，寫 bitdog_upload_result.json，
並把連結 append 到 $GITHUB_STEP_SUMMARY（若有）。
YouTube 授權只讀 repo Secrets 注入的 YT_* 環境變數，本程式不印出。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

DEFAULT_TAGS = ["比特汪", "比特幣", "BTC", "加密貨幣", "幣圈報報"]
# 與 bitdog_pipeline.BANNED_TERMS 同步的公開文字黑名單（上傳前最後一道）
BANNED_TERMS = [
    "鉤子", "hook", "衝突開場", "逗哏", "捧哏", "鬥嘴", "冷笑話", "笑話梗", "小樣", "版型", "素材",
    "分割", "圖卡", "數字卡", "字幕帶", "拆解", "腦洞大開", "逐幕",
    "證據清單", "嚴格審查", "引流", "訂閱率", "點閱率", "CTR",
]
BANNED_URL_PARTS = ("github.com", "bit.ly", "tinyurl.com", "reurl.cc")


def parse_tags(raw):
    if not raw:
        return []
    if isinstance(raw, (list, tuple)):
        return [str(t).strip() for t in raw if str(t).strip()]
    return [t.strip() for t in str(raw).replace("，", ",").split(",") if t.strip()]


def resolve_from(episode_dir: Path, value):
    """相對路徑：episode 目錄優先，其次 cwd（repo 根目錄）。"""
    if not value:
        return None
    p = Path(os.path.expanduser(str(value)))
    if p.is_absolute():
        return p
    by_episode = (episode_dir / p).resolve()
    if by_episode.exists():
        return by_episode
    by_cwd = (Path.cwd() / p).resolve()
    return by_cwd if by_cwd.exists() else by_episode


def load_publish(episode_path, env=None):
    """組出上傳 metadata；不碰網路、不 import youtube_uploader（可單元測試）。"""
    env = os.environ if env is None else env
    episode_path = Path(episode_path).resolve()
    ep = json.loads(episode_path.read_text(encoding="utf-8"))
    publish = ep.get("publish") or {}
    out_dir = Path(env.get("BITDOG_OUT_DIR") or "out/bitdog")

    title = (env.get("BITDOG_TITLE") or publish.get("title")
             or ep.get("title") or "").strip()

    description = ""
    desc_file = env.get("BITDOG_DESCRIPTION_FILE") or publish.get("description_file")
    if desc_file:
        desc_path = resolve_from(episode_path.parent, desc_file)
        if not desc_path.exists():
            raise SystemExit(f"說明檔不存在：{desc_path}")
        description = desc_path.read_text(encoding="utf-8").strip()
    if not description:
        description = str(publish.get("description") or "").strip()

    tags = (parse_tags(env.get("BITDOG_TAGS")) or parse_tags(publish.get("tags"))
            or list(DEFAULT_TAGS))

    video = env.get("BITDOG_VIDEO") or publish.get("video_path") or str(
        out_dir / f"{ep.get('episode_id', 'bitdog')}.mp4")
    thumbnail = (env.get("BITDOG_THUMBNAIL") or publish.get("thumbnail_path")
                 or str(out_dir / "thumbnail.jpg"))

    subtitle_evidence_path = (
        env.get("SUBTITLE_EVIDENCE_PATH")
        or publish.get("subtitle_evidence_path")
        or str(out_dir / "subtitle_evidence.json"))
    return {
        "subtitle_evidence_path": str(resolve_from(
            episode_path.parent, subtitle_evidence_path)),
        "episode_id": ep.get("episode_id", "bitdog"),
        "title": title,
        "description": description,
        "tags": tags,
        "video_path": str(resolve_from(episode_path.parent, video)),
        "thumbnail_path": str(resolve_from(episode_path.parent, thumbnail)),
    }


def validate_publish(meta):
    """上傳前閘門：缺標題/說明/成片/縮圖、公開文字含內部術語或禁用連結，
    一律擋下（不先上傳再補救，避免留下半成品影片）。"""
    errors = []
    if not meta["title"]:
        errors.append("缺標題（BITDOG_TITLE / publish.title / episode title）")
    if not meta["description"]:
        errors.append("缺說明（BITDOG_DESCRIPTION_FILE / publish.description_file"
                      " / publish.description）")
    if not Path(meta["video_path"]).exists():
        errors.append(f"成片不存在：{meta['video_path']}")
    if not Path(meta["thumbnail_path"]).exists():
        errors.append(f"縮圖不存在：{meta['thumbnail_path']}")
    for text in [meta["title"], meta["description"], *meta["tags"]]:
        for term in BANNED_TERMS:
            if term.lower() in text.lower():
                errors.append(f"公開文字含內部術語「{term}」：{text[:60]}")
        for part in BANNED_URL_PARTS:
            if part in text.lower():
                errors.append(f"公開文字不得含 {part} 連結：{text[:60]}")
    return errors


def main():
    if str(os.environ.get("TEST_MODE", "")).strip().lower() == "true":
        raise SystemExit("TEST_MODE=true：拒絕上傳（fail-closed）")
    episode = os.environ.get("BITDOG_EPISODE")
    if not episode:
        raise SystemExit("缺 BITDOG_EPISODE（episode JSON 路徑）")
    meta = load_publish(episode)
    errors = validate_publish(meta)
    if errors:
        for e in errors:
            print(f"[gate] {e}", file=sys.stderr)
        raise SystemExit(f"上傳閘門擋下：{len(errors)} 項錯誤（見上）")

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    import youtube_uploader

    privacy = youtube_uploader.env_privacy_status()  # 預設/非法值 -> unlisted
    # 字幕完整呈現閘門（Mo 2026-12-25）：公開必讀渲染端產出的
    # subtitle_evidence.json 過閘門，缺證據/未逐張填 frame_checks
    # 擋公開；不公開放行警告，先看片補證據。
    from media.subtitle_gate import subtitle_gate_reasons
    _evidence = None
    try:
        _evidence = json.loads(Path(
            meta["subtitle_evidence_path"]).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        _evidence = None
    _reasons = subtitle_gate_reasons(_evidence, "bitdog")
    if _reasons:
        if privacy.strip().lower() == "public":
            raise SystemExit("[Subtitle Gate] 字幕閘門擋公開："
                             + "；".join(_reasons))
        print("[Subtitle Gate] 比特汪字幕閘門未過（不公開放行，"
              "公開前必須補字幕證據）：" + "；".join(_reasons))
    youtube = youtube_uploader.build_youtube_client()
    if youtube is None:
        raise SystemExit("YouTube client 未建立（ENABLE_YOUTUBE_UPLOAD/TEST_MODE 設定）")
    video_id = youtube_uploader._insert_video(
        youtube, meta["video_path"], meta["title"], meta["description"],
        meta["tags"], "比特汪主片", privacy_status=privacy,
    )
    thumb_ok = youtube_uploader.upload_thumbnail(
        youtube, video_id, meta["thumbnail_path"], asset="比特汪縮圖")
    result = {
        "episode_id": meta["episode_id"],
        "video_id": video_id,
        "url": f"https://www.youtube.com/watch?v={video_id}",
        "privacy": privacy,
        "title": meta["title"],
        "tags": meta["tags"],
        "thumbnail_set": bool(thumb_ok),
    }
    Path("bitdog_upload_result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"VIDEO_ID={video_id}")
    print(f"Uploaded ({privacy}): {result['url']}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(f"## 比特汪上傳結果\n\n- episode: `{meta['episode_id']}`\n"
                     f"- video_id: `{video_id}`\n- privacy: `{privacy}`\n"
                     f"- url: {result['url']}\n"
                     f"- thumbnail_set: `{bool(thumb_ok)}`\n")
    if not thumb_ok:
        raise SystemExit(f"影片已上傳 {video_id} 但縮圖設定失敗，請用 set_thumbnail 補設")
    return result


if __name__ == "__main__":
    main()
