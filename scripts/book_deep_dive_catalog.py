"""Book Deep Dive episode catalog and title-derived ID management."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = ROOT / "episodes" / "catalog.json"


def normalize_title(title: str) -> str:
    return re.sub(r"\\s+", " ", unicodedata.normalize("NFKC", str(title or "")).strip()).casefold()


def make_episode_id(title: str) -> str:
    """Create a stable ID from the book title; preserve readable Latin slugs."""
    normalized = normalize_title(title)
    if not normalized:
        raise ValueError("書名不可空白")
    ascii_words = re.findall(r"[a-z0-9]+", normalized)
    if ascii_words:
        slug = "-".join(ascii_words)[:48].strip("-")
        return slug or "book-" + hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:12]
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:12]
    return "book-" + digest


def load_catalog() -> dict:
    if not CATALOG_PATH.is_file():
        return {"schema_version": 1, "episodes": []}
    data = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    if data.get("schema_version") != 1 or not isinstance(data.get("episodes"), list):
        raise ValueError("episodes/catalog.json 格式錯誤")
    ids = set()
    titles = set()
    for item in data["episodes"]:
        episode_id = str(item.get("episode_id") or "")
        title = str(item.get("title_zh") or "")
        if not episode_id or episode_id in ids or not title or normalize_title(title) in titles:
            raise ValueError("集數目錄存在重複或空白的 episode_id／書名")
        ids.add(episode_id)
        titles.add(normalize_title(title))
    return data


def resolve_episode(title: str, catalog: dict | None = None) -> dict:
    key = normalize_title(title)
    matches = []
    for item in (catalog or load_catalog())["episodes"]:
        aliases = [item.get("title_zh"), item.get("title_original")]
        if any(normalize_title(value) == key for value in aliases if value):
            matches.append(item)
    if len(matches) != 1:
        known = "、".join(str(x.get("title_zh")) for x in (catalog or load_catalog())["episodes"])
        raise ValueError(f"找不到唯一對應的書名：{title!r}。目前已登錄：{known}")
    return matches[0]


def register_episode(title: str, original_title: str = "", author: str = "") -> dict:
    title = str(title or "").strip()
    catalog = load_catalog()
    for item in catalog["episodes"]:
        if normalize_title(title) in {normalize_title(item.get("title_zh")), normalize_title(item.get("title_original"))}:
            return item
    episode_id = make_episode_id(title)
    if any(item["episode_id"] == episode_id for item in catalog["episodes"]):
        raise ValueError(f"自動產生的 Episode ID 已存在：{episode_id}；請檢查同名／相近書名")
    number = max([int(x.get("episode_number") or 0) for x in catalog["episodes"]] or [0]) + 1
    entry = {
        "episode_id": episode_id,
        "episode_number": number,
        "title_zh": title,
        "title_original": str(original_title or "").strip(),
        "author": str(author or "").strip(),
        "status": "draft",
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "paths": {
            "episode": f"episodes/{episode_id}",
            "assets": f"assets/book_deep_dive/{episode_id}",
            "output": f"book_deep_dive_output/{episode_id}",
        },
    }
    episode_dir = ROOT / "episodes" / episode_id
    asset_dir = ROOT / "assets" / "book_deep_dive" / episode_id
    if episode_dir.exists() or asset_dir.exists():
        raise FileExistsError(f"資料夾已存在，為避免覆蓋而停止：{episode_id}")
    episode_dir.mkdir(parents=True)
    asset_dir.mkdir(parents=True)
    research = {
        "schema_version": 1,
        "episode_id": episode_id,
        "research_as_of": datetime.now().date().isoformat(),
        "book": {
            "title_zh": title,
            "title_original": str(original_title or "").strip(),
            "author": str(author or "").strip(),
            "publisher": "",
            "publication_date": "",
        },
        "editorial_policy": {"format": "book_deep_dive", "target_minutes": 20},
        "claims": [],
        "sources": [],
        "fact_check_notes": [],
    }
    (episode_dir / "BOOK_DEEP_DIVE_RESEARCH.json").write_text(
        json.dumps(research, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8"
    )
    (episode_dir / "BOOK_DEEP_DIVE_SUBJECT.TXT").write_text(
        f"好書深潛新集數企劃\\n書名：{title}\\n原文書名：{original_title}\\n作者：{author}\\n"
        "目標片長：20 分鐘\\n固定結構：開場、書本簡介、六幕主章節、結尾。\\n",
        encoding="utf-8",
    )
    (episode_dir / "BOOK_DEEP_DIVE_SCRIPT.TXT").write_text(
        f"主題：好書深潛 EP{number:02d}｜{title}\\n書名：{title}\\n原著：{original_title}\\n作者：{author}\\n"
        "目標片長：20 分鐘\\n\\n【開場】\\n\\n【書本簡介】\\n\\n"
        "第一幕：待編輯\\n\\n第二幕：待編輯\\n\\n第三幕：待編輯\\n\\n"
        "第四幕：待編輯\\n\\n第五幕：待編輯\\n\\n第六幕：待編輯\\n\\n【結尾】\\n",
        encoding="utf-8",
    )
    (asset_dir / "assets.json").write_text(
        json.dumps({"schema_version": 1, "pipeline": "book_deep_dive", "episode_id": episode_id, "assets": []},
                   ensure_ascii=False, indent=2) + "\\n", encoding="utf-8"
    )
    catalog["episodes"].append(entry)
    CATALOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CATALOG_PATH.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")
    return entry


def episode_number(episode_id: str) -> str:
    for item in load_catalog()["episodes"]:
        if item["episode_id"] == episode_id:
            return f"{int(item['episode_number']):02d}"
    raise ValueError(f"Episode ID 未登錄：{episode_id}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Book Deep Dive episode catalog")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--resolve-title")
    group.add_argument("--register-title")
    group.add_argument("--list", action="store_true")
    parser.add_argument("--original-title", default="")
    parser.add_argument("--author", default="")
    args = parser.parse_args()
    if args.resolve_title:
        print(resolve_episode(args.resolve_title)["episode_id"])
    elif args.register_title:
        print(json.dumps(register_episode(args.register_title, args.original_title, args.author),
                         ensure_ascii=False, indent=2))
    else:
        print(json.dumps(load_catalog(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
