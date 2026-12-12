"""Manual image/video assets and narration anchors for Book Deep Dive episodes."""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "BOOK_DEEP_DIVE_ASSETS.json"
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
VIDEO_EXTENSIONS = {".mp4"}
ALLOWED_EXTENSIONS = IMAGE_EXTENSIONS | VIDEO_EXTENSIONS
ALLOWED_POSITIONS = {"left", "right", "left_wide", "right_wide", "full_background", "full_overlay"}
ALLOWED_MOTIONS = {"", "timeline", "process", "comparison", "data", "evidence", "focus"}


def _dialogue_match_text(value: str) -> str:
    """比對旁白錨點時，套用與分鏡標準化相同的口播清理。

    編輯器保存的是原稿，例如「第一個」；製片前會把中文數字轉成阿拉伯數字，
    變成「第1個」。兩邊先清理成同一種寫法，才能對上同一句口播。
    """
    from scripts.story_schema import _clean_dialogue_text

    return _clean_dialogue_text(str(value or "")).strip()


def _is_auto_curated_asset(entry: dict, asset_id: str) -> bool:
    """判斷是否為自動策展產生的素材（錨點／素材庫參照過期時可跳過不擋片）。

    新版策展器標 auto_generated / ai_auto；Mini Story 舊版策展器以
    mini_auto_c{章}_p{段} 機械命名（章節／段落座標），從未人工指定。
    人工編輯器指定的素材不帶這些標記，仍維持硬失敗。
    """
    if entry.get("auto_generated") is True:
        return True
    if str(entry.get("asset_origin") or "") == "ai_auto":
        return True
    return str(asset_id or "").startswith("mini_auto_")


def _stage_manual_asset(root: Path, episode_id: str, asset_id: str, media_path: Path) -> str:
    """把已驗證的人工素材複製一份到本次渲染專用 staging 目錄，並回傳相對路徑。

    根本問題（run 48898128167）：素材在 apply 驗證通過後、渲染到該幕之前，
    可能被素材庫容量管理（prune_library LRU）在同一輪製片中清掉，
    或被跨次快取輪替換掉。渲染全程只讀 staging 副本，library 原檔之後
    消失也不影響。Pixabay source_url 素材（media_path 為 None）不走這裡，
    它們稍後物化到 .cache/pixabay_manual_video，本就不受 library prune 影響。
    """
    staging_dir = Path(root) / "assets" / "manual_staging" / str(episode_id)
    staging_dir.mkdir(parents=True, exist_ok=True)
    staged = staging_dir / (str(asset_id) + media_path.suffix.lower())
    shutil.copy2(media_path, staged)
    return "assets/manual_staging/" + str(episode_id) + "/" + staged.name


def apply_manual_image_assets(
    package: dict,
    manifest_path: Path | None = None,
    root: Path = ROOT,
    episode_id: str | None = None,
    pipeline: str = "book_deep_dive",
    source_sha256: str | None = None,
) -> dict:
    """Load episode-scoped manual media and bind it to a unique narration anchor.

    The historic function name is retained for compatibility with existing callers;
    entries may now be JPG/PNG/WebP images or MP4 video clips.
    """
    pipeline = str(pipeline or "book_deep_dive").strip().lower()
    if pipeline not in {"book_deep_dive", "mini_story"}:
        raise ValueError("不支援的人工素材 pipeline")
    episode_id = str(episode_id or package.get("episode_id") or "").strip()
    if not episode_id or not all(ch.isalnum() or ch in "_-" for ch in episode_id):
        raise ValueError("人工素材 episode_id 缺少或格式不合法")
    if manifest_path is None:
        episode_manifest = root / "assets" / pipeline / episode_id / "assets.json"
        if episode_manifest.is_file():
            manifest_path = episode_manifest
        elif pipeline == "book_deep_dive" and DEFAULT_MANIFEST.is_file():
            legacy = json.loads(DEFAULT_MANIFEST.read_text(encoding="utf-8-sig"))
            if legacy.get("episode_id") == episode_id:
                manifest_path = DEFAULT_MANIFEST
            else:
                return {"status": "not_configured", "episode_id": episode_id, "asset_count": 0, "assets": []}
        else:
            return {"status": "not_configured", "episode_id": episode_id, "asset_count": 0, "assets": []}
    if not manifest_path.is_file():
        return {"status": "not_configured", "episode_id": episode_id, "asset_count": 0, "assets": []}
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"視覺素材設定檔無法讀取：{exc}") from exc
    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
        raise ValueError("素材設定 schema_version 必須為 1")
    if manifest.get("episode_id") != episode_id:
        raise ValueError(f"素材設定 episode_id 不符：預期 {episode_id}，實際 {manifest.get('episode_id')}")
    declared_source_hash = str(manifest.get("source_sha256") or "").strip().lower()
    if pipeline == "mini_story" and (not source_sha256 or declared_source_hash != str(source_sha256).lower()):
        raise ValueError("Mini Story 人工素材與目前原稿版本不符（CHATGPT_MINI_STORY.json source.sha256 不一致）；請重新載入編輯器並確認素材")
    entries = manifest.get("assets") or []
    if not isinstance(entries, list):
        raise ValueError("每集視覺素材必須是陣列")
    story_data = package.get("story") if isinstance(package.get("story"), dict) else package
    slides = (story_data or {}).get("slides") or []
    seen, seen_anchors, audit, skipped = set(), set(), [], []
    # 自動策展重跑時段落位移會讓同一 id 出現兩次：舊筆錨點已過期、新筆
    # 才對得上目前腳本（run 48839999332 即因此整支失敗）。自動素材以
    # 後出現者為準，舊筆跳過不擋整支片；人工素材 id 重複仍是設定錯誤，
    # 維持硬失敗。
    last_auto_index = {}
    for index, item in enumerate(entries):
        if isinstance(item, dict):
            item_id = str(item.get("id") or "").strip()
            if item_id and _is_auto_curated_asset(item, item_id):
                last_auto_index[item_id] = index
    for entry_index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise ValueError("視覺素材每筆設定都必須是 JSON 物件")
        asset_id = str(entry.get("id") or "").strip()
        relative = str(entry.get("file") or "").strip().replace("\\", "/")
        source_url = str(entry.get("source_url") or "").strip()
        library_asset_key = str(entry.get("library_asset_key") or "").strip().lower()
        anchor = str(entry.get("anchor_text") or "").strip()
        # 自動策展產生的素材（auto_generated / ai_auto；Mini Story 舊版
        # 策展器以 mini_auto_c{章}_p{段} 機械命名）錨點會隨腳本修改而過期；
        # 過期時跳過並記錄，不擋整支片。人工指定的素材錨點對不上仍是硬錯誤。
        is_auto = _is_auto_curated_asset(entry, asset_id)
        if not asset_id:
            raise ValueError("視覺素材 id 不可空白或重複")
        if is_auto and last_auto_index.get(asset_id) != entry_index:
            skipped.append({"id": asset_id, "chapter": entry.get("chapter"), "anchor_text": anchor, "reason": "duplicate_auto_id_superseded"})
            print(f"[Manual Assets] 跳過被取代的自動素材 {asset_id}：同一 id 已由較新的策展紀錄取代")
            continue
        if asset_id in seen:
            raise ValueError("視覺素材 id 不可空白或重複")
        seen.add(asset_id)
        expected_prefix = f"assets/{pipeline}/{episode_id}/"
        asset_root = (root / "assets" / pipeline).resolve()
        media_path = None
        library_record = None
        if library_asset_key:
            if source_url or relative:
                raise ValueError(f"素材庫素材 {asset_id} 不可同時指定 file 或 source_url")
            if len(library_asset_key) != 32 or any(ch not in "0123456789abcdef" for ch in library_asset_key):
                raise ValueError(f"素材 {asset_id} 的 library_asset_key 格式不合法")
            catalog_root = (root / "assets" / "media_library" / "catalog").resolve()
            library_record = None
            if catalog_root.is_dir():
                for catalog_file in catalog_root.glob("*.json"):
                    try:
                        candidate = json.loads(catalog_file.read_text(encoding="utf-8"))
                    except (OSError, UnicodeError, json.JSONDecodeError):
                        continue
                    if isinstance(candidate, dict) and str(candidate.get("asset_key") or "") == library_asset_key:
                        library_record = candidate
                        break
            if not library_record:
                # 素材庫是跨次快取還原的加密包（Actions cache），key 會隨快取
                # 輪替而消失（run 48892059024：064bec37… 在 48864577133 存的
                # 快取裡已不存在，整支製片在開頭即硬失敗）。自動策展素材跳過
                # 並記錄，改用自動視覺；人工指定素材仍硬失敗。
                if is_auto:
                    skipped.append({"id": asset_id, "chapter": entry.get("chapter"), "anchor_text": anchor, "library_asset_key": library_asset_key, "reason": "library_asset_not_found"})
                    print(f"[Manual Assets] 跳過自動素材 {asset_id}：素材庫找不到 {library_asset_key}（快取已輪替），改用自動視覺")
                    continue
                raise ValueError(f"素材庫找不到素材 {library_asset_key}；請重新載入素材清單")
            if not library_record.get("auto_reuse", True) or library_record.get("license_status") not in ("commercial_allowed_with_restrictions", "original"):
                # 自動策展素材的授權狀態不允許人工使用時跳過、改用自動視覺；
                # 人工指定素材仍是設定錯誤，維持硬失敗。
                if is_auto:
                    skipped.append({"id": asset_id, "chapter": entry.get("chapter"), "anchor_text": anchor, "library_asset_key": library_asset_key, "reason": "library_license_not_allowed"})
                    print(f"[Manual Assets] 跳過自動素材 {asset_id}：素材庫授權狀態不允許人工使用，改用自動視覺")
                    continue
                raise ValueError(f"素材 {asset_id} 的授權狀態不允許人工使用")
            library_relative = str(library_record.get("relative_path") or "").replace("\\\\", "/")
            library_root = (root / "assets" / "media_library").resolve()
            media_path = (root / "assets" / "media_library" / library_relative).resolve()
            if library_root not in media_path.parents:
                raise ValueError(f"素材庫素材 {asset_id} 的快取檔案不存在或路徑不合法")
            if not media_path.is_file():
                # catalog 紀錄還在、檔案已被快取輪替／容量管理刪掉：自動素材跳過，
                # 人工素材仍硬失敗（run 48892059024 只攔了 key 找不到，沒攔檔案缺失）。
                if is_auto:
                    skipped.append({"id": asset_id, "chapter": entry.get("chapter"), "anchor_text": anchor, "library_asset_key": library_asset_key, "reason": "library_file_missing"})
                    print(f"[Manual Assets] 跳過自動素材 {asset_id}：素材庫檔案已不存在（快取輪替或已被清掉），改用自動視覺")
                    continue
                raise ValueError(f"素材庫素材 {asset_id} 的快取檔案不存在或路徑不合法")
            relative = "assets/media_library/" + library_relative
            media_type = str(library_record.get("media_type") or "")
            if media_type not in ("video", "image"):
                raise ValueError(f"素材庫素材 {asset_id} 的媒體類型不支援")
            expected_digest = str(library_record.get("sha256") or "").strip().lower()
            if expected_digest:
                digest = hashlib.sha256()
                with media_path.open("rb") as media_file:
                    for chunk in iter(lambda: media_file.read(1024 * 1024), b""):
                        digest.update(chunk)
                if digest.hexdigest() != expected_digest:
                    # 檔案內容已被快取輪替換成別的東西：自動素材跳過，人工素材硬失敗。
                    if is_auto:
                        skipped.append({"id": asset_id, "chapter": entry.get("chapter"), "anchor_text": anchor, "library_asset_key": library_asset_key, "reason": "library_sha_mismatch"})
                        print(f"[Manual Assets] 跳過自動素材 {asset_id}：素材庫檔案 SHA-256 不符（快取已輪替），改用自動視覺")
                        continue
                    raise ValueError(f"素材庫素材 {asset_id} 與 catalog SHA-256 不符")
        elif source_url:
            if relative:
                raise ValueError(f"Pixabay 素材 {asset_id} 不可同時指定 file 與 source_url")
            from scripts.pixabay_manual_video import parse_pixabay_video_url
            video_id = parse_pixabay_video_url(source_url)
            relative = f"{expected_prefix}.pixabay_{video_id}.mp4"
            media_type = "video"
        else:
            rel_parts = Path(relative).parts
            if not relative.startswith(expected_prefix) or ".." in rel_parts:
                raise ValueError(f"素材 {asset_id} 必須放在 {expected_prefix} 之下")
            media_path = (root / relative).resolve()
            extension = media_path.suffix.lower()
            if asset_root not in media_path.parents or extension not in ALLOWED_EXTENSIONS:
                raise ValueError(f"素材 {asset_id} 路徑或格式不允許：{relative}")
            if not media_path.is_file() or media_path.stat().st_size <= 0:
                raise ValueError(f"素材 {asset_id} 不存在或為空檔：{relative}")
            media_type = "video" if extension in VIDEO_EXTENSIONS else "image"
        if media_path is not None:
            size_limit = 25 * 1024 * 1024 if media_type == "video" else 10 * 1024 * 1024
            if media_path.stat().st_size > size_limit:
                raise ValueError(
                    f"素材 {asset_id} 超過大小上限：{media_type} 最多 {size_limit // (1024 * 1024)} MB"
                )
        try:
            chapter = int(entry["chapter"]) if entry.get("chapter") is not None else None
            duration = float(entry.get("duration_seconds", 8))
            start_seconds = float(entry["start_seconds"]) if entry.get("start_seconds") is not None else None
            source_start = float(entry.get("source_start_seconds", 0) or 0)
            source_end = float(entry["source_end_seconds"]) if entry.get("source_end_seconds") is not None else None
        except (TypeError, ValueError):
            raise ValueError(f"素材 {asset_id} 的章節或時間設定必須是數字")
        if chapter is not None and not 0 <= chapter < len(slides):
            if is_auto:
                skipped.append({"id": asset_id, "chapter": chapter, "anchor_text": anchor, "reason": "chapter_out_of_range"})
                print(f"[Manual Assets] 跳過過期自動素材 {asset_id}：chapter {chapter} 超出分鏡範圍（共 {len(slides)} 幕）")
                continue
            raise ValueError(f"素材 {asset_id} 的 chapter 超出分鏡範圍")
        if anchor:
            anchor_key = (chapter, anchor)
            if anchor_key in seen_anchors:
                raise ValueError(f"同一幕不可重複使用相同旁白錨點：{asset_id}")
            seen_anchors.add(anchor_key)
        max_duration = 3600 if pipeline == "book_deep_dive" else 180
        if not 0.5 <= duration <= max_duration:
            raise ValueError(
                f"素材 {asset_id} duration_seconds 必須介於 0.5～{max_duration} 秒"
            )
        if start_seconds is not None and not 0 <= start_seconds <= 1800:
            raise ValueError(f"素材 {asset_id} start_seconds 必須介於 0～1800 秒")
        if media_type == "image" and (source_start > 0 or source_end is not None):
            raise ValueError(f"圖片素材 {asset_id} 不可設定影片來源裁切時間")
        if source_start < 0 or source_start > 3600:
            raise ValueError(f"影片 {asset_id} source_start_seconds 必須介於 0～3600 秒")
        if source_end is not None and (source_end <= source_start or source_end > 3600):
            raise ValueError(f"影片 {asset_id} source_end_seconds 必須大於來源起點且不超過 3600 秒")
        position = str(entry.get("position") or "right").lower()
        fit = str(entry.get("fit") or "contain").lower()
        motion = str(entry.get("motion") or "evidence").lower()
        if position not in ALLOWED_POSITIONS or fit not in {"contain", "cover"} or motion not in ALLOWED_MOTIONS:
            raise ValueError(f"素材 {asset_id} 的 position/fit/motion 設定不支援")
        if pipeline == "mini_story" and entry.get("use_as_thumbnail"):
            raise ValueError(f"Mini Story 素材 {asset_id} 不支援書籍封面縮圖設定")
        if entry.get("use_as_thumbnail") and media_type != "image":
            raise ValueError(f"影片 {asset_id} 目前不可直接用作 YouTube 縮圖，請另外上傳封面圖片")
        matches = []
        match_anchor = _dialogue_match_text(anchor) if anchor else ""
        for index, slide in enumerate(slides):
            if chapter is not None and chapter != index:
                continue
            dialogue = slide.get("dialogue") or []
            dialogue_text = []
            for line in dialogue:
                if isinstance(line, dict):
                    dialogue_text.append(_dialogue_match_text(line.get("text") or ""))
                elif isinstance(line, (list, tuple)) and len(line) >= 2:
                    dialogue_text.append(_dialogue_match_text(line[1] or ""))
            joined = " ".join(part for part in dialogue_text if part)
            if (match_anchor and match_anchor in joined) or (not anchor and chapter == index):
                matches.append((index, slide, joined))
        if len(matches) != 1:
            if is_auto:
                skipped.append({"id": asset_id, "chapter": chapter, "anchor_text": anchor, "reason": f"anchor_matches_{len(matches)}"})
                print(f"[Manual Assets] 跳過過期自動素材 {asset_id}：anchor_text 對應 {len(matches)} 幕（腳本修改後錨點已失效）")
                continue
            raise ValueError(f"素材 {asset_id} 的 anchor_text 必須唯一對應一幕；目前找到 {len(matches)} 幕")
        _, slide, joined = matches[0]
        if match_anchor and joined.count(match_anchor) != 1:
            if is_auto:
                skipped.append({"id": asset_id, "chapter": chapter, "anchor_text": anchor, "reason": "anchor_duplicate_in_scene"})
                print(f"[Manual Assets] 跳過過期自動素材 {asset_id}：旁白錨點在該幕出現不只一次")
                continue
            raise ValueError(f"素材 {asset_id} 的旁白錨點必須在該幕口播中只出現一次")
        fraction = joined.find(match_anchor) / max(1, len(joined)) if match_anchor else 0.0
        content_sha256 = None
        source_relative = relative
        if media_path is not None:
            digest = hashlib.sha256()
            with media_path.open("rb") as media_file:
                for chunk in iter(lambda: media_file.read(1024 * 1024), b""):
                    digest.update(chunk)
            content_sha256 = digest.hexdigest()
            # 釘選：驗證通過後立刻複製一份到本次渲染專用 staging 目錄，之後
            # library 原檔被 prune／快取輪替刪掉也不影響渲染（run 48898128167
            # 的 mini_auto_c6_p4 就是通過驗證後、在渲染前被清掉）。
            # source_url 的 Pixabay 素材 media_path 為 None，不走這裡。
            relative = _stage_manual_asset(root, episode_id, asset_id, media_path)
        manual_asset = {
            "id": asset_id,
            "path": relative,
            "source_path": source_relative,
            "content_sha256": content_sha256,
            "media_type": media_type,
            # 渲染階段據此判斷檔案在製片中途遺失時可否跳過：自動策展素材
            # （run 48898128167：mini_auto_c6_p4 通過 apply 後，被素材庫容量
            # 管理在同一輪製片中清掉，第 7 幕渲染時檔案已不存在）。
            "auto_curated": bool(is_auto),
            "source_url": source_url or None,
            "library_asset_key": library_asset_key or None,
            "library_metadata": ({key: library_record.get(key) for key in ("provider", "source_id", "title", "creator", "source_url", "license", "license_url", "license_status", "search_query", "tags")} if library_record else None),
            "anchor_text": anchor,
            "start_fraction": round(fraction, 5),
            "start_seconds": start_seconds,
            "duration_seconds": duration,
            "source_start_seconds": source_start,
            "source_end_seconds": source_end,
            "position": position,
            "fit": fit,
            "motion": motion,
        }
        if not isinstance(slide.get("manual_visual_assets"), list):
            slide["manual_visual_assets"] = []
        slide["manual_visual_assets"].append(manual_asset)
        # Keep the legacy single-asset field for old consumers and manifests.
        if not isinstance(slide.get("book_manual_image"), dict):
            slide["book_manual_image"] = manual_asset
        audit.append({
            "id": asset_id,
            "file": relative if not source_url else None,
            "source_path": source_relative if not source_url else None,
            "content_sha256": content_sha256,
            "source_url": source_url or None,
            "library_asset_key": library_asset_key or None,
            "media_type": media_type,
            "chapter": matches[0][0],
            "anchor_text": anchor,
            "estimated_start_fraction": round(fraction, 5),
            "start_seconds_override": start_seconds,
            "duration_seconds": duration,
            "source_start_seconds": source_start,
            "source_end_seconds": source_end,
            "position": position,
            "fit": fit,
            "status": "validated",
        })
    return {
        "status": "passed",
        "episode_id": episode_id,
        "pipeline": pipeline,
        "source_sha256": source_sha256,
        "manifest": str(manifest_path.relative_to(root)),
        "asset_count": len(audit),
        "assets": audit,
        "skipped_stale_auto_assets": skipped,
    }


# New generic alias; retain the old function name for all existing production callers.
apply_manual_media_assets = apply_manual_image_assets
