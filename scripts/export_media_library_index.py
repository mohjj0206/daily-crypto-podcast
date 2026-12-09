"""Export a safe, compact browser index for the encrypted reusable media library.

Only metadata and tiny preview derivatives are exported. Original stock-media files
remain inside the encrypted Actions cache and are never published to GitHub Pages.
"""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

import sys

# Running this script by path sets sys.path[0] to scripts/, not the checkout root.
# Add the repository root so the shared media_asset_library module is importable.
_REPOSITORY_ROOT = str(Path(__file__).resolve().parents[1])
if _REPOSITORY_ROOT not in sys.path:
    sys.path.insert(0, _REPOSITORY_ROOT)

ROOT = Path(__file__).resolve().parents[1]
PREVIEW_SIZE = (320, 180)
MAX_PREVIEW_BYTES = 90 * 1024


def _preview_image(source: Path, destination: Path, media_type: str) -> bool:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if media_type == "video":
        command = [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-ss", "1", "-i", str(source), "-frames:v", "1",
            "-vf", "scale=320:180:force_original_aspect_ratio=decrease,pad=320:180:(ow-iw)/2:(oh-ih)/2",
            "-q:v", "7", str(destination),
        ]
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
        return result.returncode == 0 and destination.is_file()
    try:
        from PIL import Image
        with Image.open(source) as image:
            image.thumbnail(PREVIEW_SIZE)
            canvas = Image.new("RGB", PREVIEW_SIZE, (12, 18, 26))
            if image.mode not in ("RGB", "RGBA"):
                image = image.convert("RGBA")
            x = (PREVIEW_SIZE[0] - image.width) // 2
            y = (PREVIEW_SIZE[1] - image.height) // 2
            canvas.paste(image, (x, y), image if image.mode == "RGBA" else None)
            canvas.save(destination, "JPEG", quality=68, optimize=True)
        return destination.is_file()
    except Exception:
        return False


def export_index(output_dir: Path, root: Path = ROOT) -> dict:
    import media_asset_library

    output_dir.mkdir(parents=True, exist_ok=True)
    preview_dir = output_dir / "previews"
    records = media_asset_library._read_records()
    assets = []
    for record in records:
        if not isinstance(record, dict):
            continue
        if not record.get("auto_reuse", True):
            continue
        if record.get("license_status") not in ("commercial_allowed_with_restrictions", "original"):
            continue
        key = str(record.get("asset_key") or "")
        if len(key) != 32 or any(ch not in "0123456789abcdef" for ch in key.lower()):
            continue
        relative = str(record.get("relative_path") or "").replace("\\", "/")
        source = (root / "assets" / "media_library" / relative).resolve()
        library_root = (root / "assets" / "media_library").resolve()
        if library_root not in source.parents or not source.is_file():
            continue
        media_type = str(record.get("media_type") or "")
        if media_type not in ("video", "image"):
            continue
        preview_name = key + ".jpg"
        preview_path = preview_dir / preview_name
        if not _preview_image(source, preview_path, media_type):
            continue
        if preview_path.stat().st_size > MAX_PREVIEW_BYTES:
            preview_path.unlink(missing_ok=True)
            continue
        assets.append({
            "asset_key": key,
            "media_type": media_type,
            "provider": str(record.get("provider") or ""),
            "source_id": str(record.get("source_id") or ""),
            "title": str(record.get("title") or ""),
            "creator": str(record.get("creator") or ""),
            "source_url": str(record.get("source_url") or ""),
            "search_query": str(record.get("search_query") or ""),
            "keywords": list(record.get("keywords") or []),
            "tags": str(record.get("tags") or ""),
            "orientation": str(record.get("orientation") or ""),
            "duration_seconds": record.get("duration_seconds"),
            "file_size_bytes": int(record.get("file_size_bytes") or 0),
            "license": str(record.get("license") or ""),
            "license_url": str(record.get("license_url") or ""),
            "license_status": str(record.get("license_status") or ""),
            "usage_count": int(record.get("usage_count") or 0),
            "preview_path": "previews/" + preview_name,
        })
    assets.sort(key=lambda item: (item["media_type"], item["title"].lower(), item["asset_key"]))
    index = {
        "schema_version": 1,
        "generated_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
        "asset_count": len(assets),
        "assets": assets,
    }
    (output_dir / "index.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"[Media Library Index] 已輸出 {len(assets)} 筆可人工挑選素材；原始素材未匯出。")
    return index


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", default="media-library-index")
    args = parser.parse_args()
    export_index(Path(args.output_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
