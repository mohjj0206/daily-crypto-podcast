"""Reusable VTuber sprite & 3D cinematic B-roll asset library resolver.

Supports:
- Zero-API Library Mode (default): resolves local reusable assets from assets/asset_manifest.json.
- Optional Video-Gen API Mode: if VIDEO_GEN_API_URL + VIDEO_GEN_API_KEY are set and mode == 'api',
  allows plugging in an external video generator while falling back cleanly to the reusable library.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


class AssetLibrary:
    def __init__(self, repo_root: str | Path | None = None) -> None:
        self.repo_root = Path(repo_root) if repo_root else Path(__file__).resolve().parent.parent
        self.manifest_path = self.repo_root / "assets" / "asset_manifest.json"
        with self.manifest_path.open("r", encoding="utf-8") as fp:
            self.manifest: dict[str, Any] = json.load(fp)

    @property
    def vtuber_sprite_dir(self) -> Path:
        return self.repo_root / self.manifest["vtuber"]["sprite_dir"]

    def get_broll_by_id(self, clip_id: str) -> Path:
        for item in self.manifest.get("broll_3d", []):
            if item["id"] == clip_id:
                p = self.repo_root / item["path"]
                if not p.exists():
                    raise FileNotFoundError(f"Missing reusable B-roll asset: {p}")
                return p
        raise KeyError(f"Unknown reusable B-roll clip id: {clip_id}")

    def find_broll_by_tags(self, tags: list[str]) -> Path:
        tag_set = {t.lower() for t in tags}
        best_item = None
        best_score = -1
        for item in self.manifest.get("broll_3d", []):
            item_tags = {t.lower() for t in item.get("tags", [])}
            score = len(tag_set & item_tags)
            if score > best_score:
                best_score = score
                best_item = item
        if best_item is None:
            raise RuntimeError("No B-roll items registered in assets/asset_manifest.json")
        return self.repo_root / best_item["path"]

    def api_mode_available(self) -> bool:
        hook = self.manifest.get("api_hook", {})
        return bool(os.environ.get(hook.get("env_url", "")) and os.environ.get(hook.get("env_key", "")))
