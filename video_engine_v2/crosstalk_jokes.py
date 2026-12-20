"""相聲雙人搭檔（逗哏 × 捧哏）Humor & Cold-Joke Engine for 幣圈報報.

Wires into the repo's existing HOST_PERSONA_BIBLE.md,
knowledge_base/host_catchphrases.json, and knowledge_base/crosstalk_jokes.json.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class CrosstalkJokeEngine:
    """Context-aware 逗哏 × 捧哏 joke & catchphrase selector with anti-repeat tracking."""

    def __init__(self, repo_root: str | Path | None = None) -> None:
        self.repo_root = Path(repo_root) if repo_root else Path(__file__).resolve().parent.parent
        kb = self.repo_root / "knowledge_base"
        self.catchphrases: dict[str, Any] = self._load_json(kb / "host_catchphrases.json", {})
        self.jokes_db: dict[str, Any] = self._load_json(kb / "crosstalk_jokes.json", {"pairs": []})
        self.used_ids: set[str] = set()

    @staticmethod
    def _load_json(path: Path, default: Any) -> Any:
        if not path.exists():
            return default
        with path.open("r", encoding="utf-8") as fp:
            return json.load(fp)

    def select_for_regime(self, regime: str, kind: str | None = None) -> dict[str, Any] | None:
        """Pick an unused topical 逗哏 × 捧哏 joke pair matching the market regime."""
        pairs = self.jokes_db.get("pairs", [])
        candidates = [
            p for p in pairs
            if p.get("regime") == regime
            and p.get("id") not in self.used_ids
            and (kind is None or p.get("kind") == kind)
        ]
        if not candidates:
            candidates = [p for p in pairs if p.get("id") not in self.used_ids]
        if not candidates:
            return None
        chosen = candidates[0]
        self.used_ids.add(chosen["id"])
        return chosen

    def get_catchphrase(self, host_zh: str, category: str, idx: int = 0) -> str:
        """Fetch an authentic repo catchphrase from knowledge_base/host_catchphrases.json."""
        host_map = self.catchphrases.get(host_zh, {})
        items = host_map.get(category, [])
        if not items:
            return ""
        return items[idx % len(items)]

    def audit_script_humor(self, beats: list[dict[str, Any]]) -> dict[str, Any]:
        """Verify that an episode script has healthy 相聲 pacing without off-topic spam."""
        joke_beats = [b for b in beats if b.get("crosstalk_role") in ("dougen", "penggen", "cold_joke")]
        total_beats = max(1, len(beats))
        speakers = {b.get("speaker") for b in beats}
        has_cat_pun = any("他喵的" in b.get("text", "") or "罐罐" in b.get("text", "") for b in beats)
        has_dog_pun = any("本汪" in b.get("text", "") or "牽繩" in b.get("text", "") or "汪" in b.get("text", "") for b in beats)
        return {
            "total_beats": len(beats),
            "crosstalk_beats": len(joke_beats),
            "crosstalk_ratio": round(len(joke_beats) / total_beats, 3),
            "two_host_banter": {"cat", "dog"}.issubset(speakers),
            "has_cat_pun": has_cat_pun,
            "has_dog_pun": has_dog_pun,
        }
