"""Manual image assets and narration anchors for Book Deep Dive episodes."""
from __future__ import annotations
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "BOOK_DEEP_DIVE_ASSETS.json"
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_POSITIONS = {"left", "right"}
ALLOWED_MOTIONS = {"", "timeline", "process", "comparison", "data", "evidence", "focus"}

def apply_manual_image_assets(package: dict, manifest_path: Path | None = None, root: Path = ROOT, episode_id: str | None = None) -> dict:
    """Load an episode-scoped manifest (with a legacy EP01 fallback) and bind images to narration."""
    episode_id = str(episode_id or package.get("episode_id") or "").strip()
    if not episode_id or not all(ch.isalnum() or ch in "_-" for ch in episode_id):
        raise ValueError("Book Deep Dive episode_id 缺少或格式不合法")
    if manifest_path is None:
        episode_manifest = root / "assets" / "book_deep_dive" / episode_id / "assets.json"
        if episode_manifest.is_file():
            manifest_path = episode_manifest
        elif DEFAULT_MANIFEST.is_file():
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
        raise ValueError(f"圖片素材設定檔無法讀取：{exc}") from exc
    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
        raise ValueError("素材設定 schema_version 必須為 1")
    if manifest.get("episode_id") != episode_id:
        raise ValueError(f"素材設定 episode_id 不符：預期 {episode_id}，實際 {manifest.get('episode_id')}")
    entries = manifest.get("assets") or []
    if not isinstance(entries, list) or len(entries) > 30:
        raise ValueError("每集圖片素材必須是陣列，最多 30 張")
    slides = (package.get("story") or {}).get("slides") or []
    seen, audit = set(), []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("圖片素材每筆設定都必須是 JSON 物件")
        asset_id = str(entry.get("id") or "").strip()
        relative = str(entry.get("file") or "").strip().replace("\\", "/")
        anchor = str(entry.get("anchor_text") or "").strip()
        if not asset_id or asset_id in seen:
            raise ValueError("圖片素材 id 不可空白或重複")
        seen.add(asset_id)
        rel_parts = Path(relative).parts
        expected_prefix = f"assets/book_deep_dive/{episode_id}/"
        if not relative.startswith(expected_prefix) or ".." in rel_parts:
            raise ValueError(f"圖片 {asset_id} 必須放在 {expected_prefix} 之下")
        image_path = (root / relative).resolve()
        asset_root = (root / "assets" / "book_deep_dive").resolve()
        if asset_root not in image_path.parents or image_path.suffix.lower() not in ALLOWED_EXTENSIONS:
            raise ValueError(f"圖片 {asset_id} 路徑或格式不允許：{relative}")
        if not image_path.is_file() or image_path.stat().st_size <= 0:
            raise ValueError(f"圖片 {asset_id} 不存在或為空檔：{relative}")
        try:
            chapter = int(entry["chapter"]) if entry.get("chapter") is not None else None
            duration = float(entry.get("duration_seconds", 8))
            start_seconds = float(entry["start_seconds"]) if entry.get("start_seconds") is not None else None
        except (TypeError, ValueError):
            raise ValueError(f"圖片 {asset_id} 的章節或時間設定必須是數字")
        if chapter is not None and not 0 <= chapter < len(slides):
            raise ValueError(f"圖片 {asset_id} 的 chapter 超出分鏡範圍；0 代表書本簡介，1～6 代表六個主章節")
        if not 0.5 <= duration <= 180:
            raise ValueError(f"圖片 {asset_id} duration_seconds 必須介於 0.5～180 秒")
        if start_seconds is not None and not 0 <= start_seconds <= 1800:
            raise ValueError(f"圖片 {asset_id} start_seconds 必須介於 0～1800 秒")
        position = str(entry.get("position") or "right").lower()
        fit = str(entry.get("fit") or "contain").lower()
        motion = str(entry.get("motion") or "evidence").lower()
        if position not in ALLOWED_POSITIONS or fit not in {"contain", "cover"} or motion not in ALLOWED_MOTIONS:
            raise ValueError(f"圖片 {asset_id} 的 position/fit/motion 設定不支援")
        matches = []
        for index, slide in enumerate(slides):
            if chapter is not None and chapter != index:
                continue
            dialogue = slide.get("dialogue") or []
            joined = " ".join(str(line.get("text") or "") for line in dialogue if isinstance(line, dict))
            if (anchor and anchor in joined) or (not anchor and chapter == index):
                matches.append((index, slide, joined))
        if len(matches) != 1:
            raise ValueError(f"圖片 {asset_id} 的 anchor_text 必須唯一對應一幕；目前找到 {len(matches)} 幕")
        _, slide, joined = matches[0]
        fraction = joined.find(anchor) / max(1, len(joined)) if anchor else 0.0
        if slide.get("book_manual_image"):
            raise ValueError(f"同一幕目前只允許指定一張手動圖片：{asset_id}")
        slide["book_manual_image"] = {
            "id": asset_id, "path": relative, "anchor_text": anchor,
            "start_fraction": round(fraction, 5), "start_seconds": start_seconds,
            "duration_seconds": duration, "position": position, "fit": fit, "motion": motion,
        }
        audit.append({
            "id": asset_id, "file": relative, "chapter": matches[0][0],
            "anchor_text": anchor, "estimated_start_fraction": round(fraction, 5),
            "start_seconds_override": start_seconds, "duration_seconds": duration,
            "position": position, "fit": fit, "status": "validated",
        })
    return {"status": "passed", "episode_id": episode_id, "manifest": str(manifest_path.relative_to(root)), "asset_count": len(audit), "assets": audit}
