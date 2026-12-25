"""素材庫載入＋關鍵字／實體匹配。

鐵則：render 只讀事前備好的素材庫，不呼叫外部搜尋；配不到相關素材
就降級，絕不拿無關 B-roll 充數——因此 match 有相關性門檻，門檻以下
不回傳（寧缺勿濫）。

支援兩種 manifest 格式，統一成 LibraryItem：
1. assets/scene_library/manifest.json
   {schema_version, items:[{id,type,file,title_zh,keywords[],entities[],
    source_url,creator,license,attribution_required,credit_line,width,
    height,duration_sec,usable_range_sec,subject_box,text_safe_side,sha256}]}
2. assets/pinned_photos/manifest.json（既有 photos 格式，轉成同一結構，
   pinned=True）
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

# 計分（可解釋）：實體精確命中是最強訊號；單一泛用關鍵字不足以通過門檻。
SCORE_ENTITY_EXACT = 10
SCORE_PINNED_BONUS = 2
SCORE_PREFER_TYPE_BONUS = 2
MIN_MATCH_SCORE = 6
# 泛用幣種/資產名：旁白幾乎每集都提，不算特定實體命中。
# 泛用關鍵字：幾乎每集旁白都會出現，單獨或互相疊加都不構成相關性。
# 2026-12-14 Mo 否決硬湊素材：伺服器/代碼類畫面靠「區塊鏈＋網路＋
# 科技」疊分上片。泛用詞只給 1 分，且匹配必須至少有一個具體命中。
GENERIC_KEYWORDS = {
    "市場", "資金", "機構", "金融", "價格", "行情", "盤面", "區塊鏈",
    "網路", "科技", "資產", "投資人", "交易所", "美元", "流動性",
    "情緒", "城市", "安全", "持有", "買入", "長期", "數字",
    "基礎設施", "政府", "政策", "監管", "銀行", "股市", "美股",
    "crypto", "market", "price", "network", "technology",
    # 泛用幣種名同 GENERIC_ENTITIES（2026-12-25 素材多樣性根因）：
    # 旁白幾乎每幕都提比特幣，過去「比特幣」不在泛用詞表、被算成
    # 「具體命中」解鎖泛用詞疊分，比特幣圓圖每幕都過門檻
    # （41 幕 25 幕 bitcoin）。幣種名只給 1 分、不構成具體命中；
    # 「比特幣交易/比特幣挖礦」等複合詞仍是具體關鍵字。
    "比特幣", "以太幣", "以太坊", "加密貨幣", "硬幣", "金幣",
    "bitcoin", "btc", "ethereum", "eth", "coin", "coins",
}
GENERIC_ENTITIES = {
    "比特幣", "以太幣", "以太坊", "bitcoin", "ethereum", "btc", "eth",
    "sol", "索拉納", "solana", "瑞波幣", "xrp", "狗狗幣", "doge",
    "加密貨幣", "crypto", "黃金", "gold", "美元", "usd",
}


def _keyword_score(keyword: str) -> int:
    """越長越具體的關鍵字分數越高（比特幣=3、比特幣挖礦機房=5）。"""
    kw = keyword.strip()
    if kw.lower() in GENERIC_KEYWORDS:
        return 1
    length = len(kw)
    if length < 2:
        return 1
    return 2 + min(length, 8) // 2


def _contains(haystack: str, needle: str) -> bool:
    """英文縮寫用字界比對，避免 AI 命中 available、App 命中 apple。"""
    import re as _re
    n = needle.strip().lower()
    if not n:
        return False
    if n.isascii() and n.replace(" ", "").isalpha() and len(n) <= 4:
        return _re.search(r"(?<![a-z])" + _re.escape(n) + r"(?![a-z])",
                          haystack) is not None
    return n in haystack


@dataclass
class LibraryItem:
    id: str
    type: str                      # 'video' | 'photo'
    file: str                      # manifest 內的相對路徑
    title_zh: str = ""
    keywords: list[str] = field(default_factory=list)
    entities: list[str] = field(default_factory=list)
    source_url: str = ""
    creator: str = ""
    license: str = ""
    license_url: str = ""
    attribution_required: bool = False
    credit_line: str = ""
    width: int | None = None
    height: int | None = None
    duration_sec: float | None = None
    usable_range_sec: list | None = None
    subject_box: dict | None = None
    text_safe_side: str | None = None
    sha256: str = ""
    pinned: bool = False
    path: str = ""                 # 解析後的絕對路徑（給 compose 用）
    exclude_keywords: list[str] = field(default_factory=list)
    # 主題類別標籤（事前備好）：抽象旁白配不到關鍵字時，planner 用
    # 同分鏡主題＋類別擴大匹配；entity_specific/person 表示特定人物/
    # 機構，未被旁白提及時不得只靠類別上片。
    categories: list[str] = field(default_factory=list)
    # 視覺主體（material_system.visual_subject_for_asset 分類；
    # catalog 有宣告值時帶入，空字串由 planner 依 title/keywords 推）。
    visual_subject: str = ""

    def to_dict(self) -> dict:
        from dataclasses import asdict
        return asdict(self)


@dataclass
class Match:
    item: LibraryItem
    score: float
    reasons: list[str] = field(default_factory=list)

    @property
    def has_entity_hit(self) -> bool:
        return any(r.startswith("entity_exact:") for r in self.reasons)


@dataclass
class Library:
    items: list[LibraryItem] = field(default_factory=list)
    root: str = ""
    warnings: list[str] = field(default_factory=list)

    def __len__(self) -> int:
        return len(self.items)

    def __iter__(self):
        return iter(self.items)

    def get(self, item_id: str) -> LibraryItem | None:
        for item in self.items:
            if item.id == item_id:
                return item
        return None

    def by_type(self, item_type: str) -> list[LibraryItem]:
        return [i for i in self.items if i.type == item_type]

    def match(self, text: str, *, prefer_type: str | None = None,
              exclude_ids=(), limit: int = 5,
              min_score: float = MIN_MATCH_SCORE) -> list[Match]:
        """依關鍵字／實體命中計分；低於 min_score 不回傳。

        min_score 參數供 planner 降級路徑查弱匹配用，預設門檻勿調低
        用於正常選材（寧缺勿濫）。
        """
        return _match_items(self.items, text, prefer_type=prefer_type,
                            exclude_ids=exclude_ids, limit=limit,
                            min_score=min_score)


def _match_items(items, text, *, prefer_type, exclude_ids, limit, min_score):
    if not text:
        return []
    haystack = text.lower()
    excluded = set(exclude_ids or ())
    results: list[Match] = []
    for item in items:
        if item.id in excluded:
            continue
        if any(kw and kw.lower() in haystack for kw in item.exclude_keywords):
            continue
        score = 0.0
        reasons: list[str] = []
        entity_hits: set[str] = set()
        for entity in item.entities:
            if entity and len(entity.strip()) >= 2 and _contains(haystack, entity):
                if entity.lower() in entity_hits:
                    continue
                entity_hits.add(entity.lower())
                # 泛用幣種名不是「特定實體」：每集旁白都提比特幣，若給實體
                # 高分，礦機/錢包會贏過塞勒照片與盤面影片（2026-12-14
                # 真實劇本實測）。泛用名只給關鍵字分，特定人名/機構才給
                # 實體分，且越長越具體分數越高。
                if entity.strip().lower() in GENERIC_ENTITIES:
                    entity_hits.discard(entity.lower())
                    gained = _keyword_score(entity.strip())
                    score += gained
                    reasons.append(f"generic_entity:{entity}(+{gained})")
                else:
                    gained = SCORE_ENTITY_EXACT + min(len(entity.strip()), 6)
                    score += gained
                    reasons.append(f"entity_exact:{entity}")
        seen_kw: set[str] = set()
        for keyword in item.keywords:
            kw = (keyword or "").strip()
            if not kw or kw.lower() in seen_kw or kw.lower() in entity_hits:
                continue  # 與實體命中同字串不重複計分
            seen_kw.add(kw.lower())
            if _contains(haystack, kw):
                gained = _keyword_score(kw)
                score += gained
                reasons.append(f"keyword:{kw}(+{gained})")
        if score <= 0:
            continue
        # 寧缺勿濫：沒有實體命中、也沒有具體關鍵字（泛用詞以外）就不算
        # 相關，泛用詞疊再多也不上片。
        has_specific = any(
            r.startswith("entity_exact:")
            or (r.startswith("keyword:")
                and r.split("keyword:", 1)[1].split("(+")[0].strip().lower()
                not in GENERIC_KEYWORDS)
            for r in reasons)
        if not has_specific:
            continue
        if item.pinned:
            score += SCORE_PINNED_BONUS
            reasons.append(f"pinned(+{SCORE_PINNED_BONUS})")
        if prefer_type and item.type == prefer_type:
            score += SCORE_PREFER_TYPE_BONUS
            reasons.append(f"prefer_type:{prefer_type}(+{SCORE_PREFER_TYPE_BONUS})")
        if score >= min_score:
            results.append(Match(item=item, score=score, reasons=reasons))
    results.sort(key=lambda m: (-m.score, not m.item.pinned, m.item.id))
    return results[:limit]


def match(library: Library, text: str, *, prefer_type: str | None = None,
          exclude_ids=(), limit: int = 5,
          min_score: float = MIN_MATCH_SCORE) -> list[Match]:
    """模組層級便利函式，等同 library.match(...)。"""
    if library is None:
        return []
    return library.match(text, prefer_type=prefer_type, exclude_ids=exclude_ids,
                         limit=limit, min_score=min_score)


def _scene_item(raw: dict, manifest_dir: Path) -> LibraryItem | None:
    item_id = str(raw.get("id") or "").strip()
    file_name = str(raw.get("file") or "").strip()
    if not item_id or not file_name:
        return None
    item_type = str(raw.get("type") or "").strip().lower()
    if item_type == "image":
        item_type = "photo"
    if item_type not in ("video", "photo"):
        return None
    return LibraryItem(
        id=item_id, type=item_type, file=file_name,
        title_zh=str(raw.get("title_zh") or raw.get("title") or ""),
        keywords=[str(k) for k in raw.get("keywords") or []],
        entities=[str(e) for e in raw.get("entities") or []],
        source_url=str(raw.get("source_url") or ""),
        creator=str(raw.get("creator") or ""),
        license=str(raw.get("license") or ""),
        license_url=str(raw.get("license_url") or ""),
        attribution_required=bool(raw.get("attribution_required")),
        credit_line=str(raw.get("credit_line") or raw.get("credit") or ""),
        width=raw.get("width"), height=raw.get("height"),
        duration_sec=raw.get("duration_sec"),
        usable_range_sec=raw.get("usable_range_sec"),
        subject_box=raw.get("subject_box"),
        text_safe_side=raw.get("text_safe_side"),
        sha256=str(raw.get("sha256") or ""),
        pinned=bool(raw.get("pinned")),
        path=str((manifest_dir / file_name).resolve()),
        exclude_keywords=[str(k) for k in raw.get("exclude_keywords") or []],
        categories=[str(c) for c in raw.get("categories") or []],
        visual_subject=str(raw.get("visual_subject") or ""),
    )


def _pinned_item(raw: dict, manifest_dir: Path) -> LibraryItem | None:
    """既有 pinned_photos photos 格式 -> LibraryItem（pinned=True）。"""
    item_id = str(raw.get("pinned_id") or raw.get("id") or "").strip()
    file_name = str(raw.get("file") or "").strip()
    if not item_id or not file_name:
        return None
    aliases = [str(a) for a in raw.get("aliases") or []]
    entities = [str(raw.get(k)) for k in ("entity", "entity_zh") if raw.get(k)]
    entities.extend(aliases)
    keywords = list(aliases)
    if raw.get("entity_zh"):
        keywords.append(str(raw["entity_zh"]))
    return LibraryItem(
        id=item_id, type="photo", file=file_name,
        title_zh=str(raw.get("entity_zh") or raw.get("entity") or item_id),
        keywords=keywords, entities=entities,
        source_url=str(raw.get("source_url") or ""),
        creator=str(raw.get("creator") or ""),
        license=str(raw.get("license") or ""),
        license_url=str(raw.get("license_url") or ""),
        attribution_required=bool(raw.get("attribution_required")),
        credit_line=str(raw.get("credit") or raw.get("credit_line") or ""),
        width=raw.get("width"), height=raw.get("height"),
        sha256=str(raw.get("sha256") or ""),
        pinned=True,
        path=str((manifest_dir / file_name).resolve()),
        categories=[str(c) for c in raw.get("categories") or []],
    )


def _load_manifest(path: Path, library: Library, seen_ids: set[str],
                   seen_sha: set[str] | None = None) -> None:
    seen_sha = seen_sha if seen_sha is not None else set()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        library.warnings.append(f"manifest_unreadable:{path}:{exc}")
        return
    if not isinstance(data, dict):
        library.warnings.append(f"manifest_not_object:{path}")
        return
    for raw in data.get("items") or data.get("assets") or []:
        if isinstance(raw, dict):
            item = _scene_item(raw, path.parent)
            if item is None:
                library.warnings.append(f"item_skipped:{path}:{raw.get('id')}")
            elif item.id not in seen_ids and not (
                    item.sha256 and item.sha256 in seen_sha):
                # 同一張照片在 scene_library 與 pinned 各一份時只留一份，
                # 避免重用上限被雙 id 繞過（2026-12-14 高盛/聯準會實測）。
                seen_ids.add(item.id)
                if item.sha256:
                    seen_sha.add(item.sha256)
                library.items.append(item)
    for raw in data.get("photos") or []:
        if isinstance(raw, dict):
            item = _pinned_item(raw, path.parent)
            if item is None:
                library.warnings.append(f"photo_skipped:{path}:{raw.get('pinned_id')}")
            elif item.id not in seen_ids and not (
                    item.sha256 and item.sha256 in seen_sha):
                # 同一張照片在 scene_library 與 pinned 各一份時只留一份，
                # 避免重用上限被雙 id 繞過（2026-12-14 高盛/聯準會實測）。
                seen_ids.add(item.id)
                if item.sha256:
                    seen_sha.add(item.sha256)
                library.items.append(item)


def _media_library_items(repo_root: Path, seen_ids, seen_sha):
    """收集庫（media_library catalog）轉 LibraryItem（Mo 2026-12-18）。

    收集流程每天多次把素材收進加密 media_library；日報過去只讀
    37 項 scene_library、從未讀收集庫，是素材天天重複根源。
    現在收集庫為唯一素材資料庫：授權白名單外不上片、帶中文
    關鍵字展開（旁白中文才配得上）、具名人物/機構標
    entity_specific（未被點名不靠類別上片，守衛在 planner）。
    """
    from media.material_system import (GROUP_MAP, license_allowed,
                                       zh_keywords_for)
    catalog = repo_root / "assets" / "media_library" / "catalog"
    items = []
    if not catalog.is_dir():
        return items
    for rec_path in sorted(catalog.glob("*.json")):
        try:
            rec = json.loads(rec_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(rec, dict) or not rec.get("asset_key"):
            continue
        if not rec.get("auto_reuse", True):
            continue
        if not license_allowed(rec.get("license", ""),
                               rec.get("license_status", "")):
            continue
        rel = str(rec.get("relative_path") or "")
        path = repo_root / "assets" / "media_library" / rel
        if not rel or not path.is_file():
            continue
        item_id = f"lib_{rec['asset_key']}"
        sha = str(rec.get("sha256") or "")
        if item_id in seen_ids or (sha and sha in seen_sha):
            continue
        media_type = str(rec.get("media_type") or "").lower()
        item_type = "video" if media_type == "video" else "photo"
        group = str(rec.get("editorial_group") or "")
        cats, group_zh = GROUP_MAP.get(group, ([], []))
        query = str(rec.get("search_query") or "")
        tags = str(rec.get("tags") or "")
        title = str(rec.get("title") or "")
        keywords = list(dict.fromkeys(
            [str(t) for t in rec.get("tags_zh") or []]
            + group_zh + zh_keywords_for(query, tags, title, group)
            + [t for t in tags.replace(",", " ").split() if len(t) > 2][:8]
            + query.split()))
        entities = []
        for name in ("Michael Saylor", "Vitalik Buterin", "Tom Lee",
                     "Kevin Warsh", "European Central Bank",
                     "Bank of England", "Bank of Japan",
                     "Federal Reserve", "United States Capitol"):
            if name.lower() in f"{query} {title}".lower():
                entities.append(name)
        seen_ids.add(item_id)
        if sha:
            seen_sha.add(sha)
        items.append(LibraryItem(
            id=item_id, type=item_type, file=str(path),
            title_zh=title or query, keywords=keywords,
            entities=entities, source_url=str(rec.get("source_url") or ""),
            creator=str(rec.get("creator") or ""),
            license=str(rec.get("license") or ""),
            license_url=str(rec.get("license_url") or ""),
            attribution_required=bool(rec.get("attribution_required")),
            duration_sec=rec.get("duration_seconds"),
            sha256=sha, pinned=bool(rec.get("hand_prepared")),
            path=str(path.resolve()),
            categories=list(dict.fromkeys(
                cats + ["collected_library",
                        f"orientation_{rec.get('orientation') or 'any'}"])),
            visual_subject=str(rec.get("visual_subject") or ""),
        ))
    return items


def prune_missing_files(library: Library) -> list[str]:
    """移除檔案已不存在的素材，回傳被移除的 id。

    規劃只能用「現在真的在磁碟上」的素材：收集庫容量管理
    （media_asset_library.prune_library）在即時素材入庫時會淘汰
    最久未用素材並刪檔，若 library 是入庫前載入的，裡面就留著
    已刪檔的項目，planner 選中後 compose ffprobe 直接炸掉整集
    （2026-12-18 run 50199338176：lib_2c6373… 入庫淘汰 19 支後
    仍被選中）。入庫後重規劃前必須先呼叫本函式。
    """
    kept: list[LibraryItem] = []
    removed: list[str] = []
    for item in library.items:
        candidate = item.path or item.file
        if candidate and Path(candidate).is_file():
            kept.append(item)
        else:
            removed.append(item.id)
    if removed:
        library.items = kept
        library.warnings.append(
            f"missing_files_dropped:{len(removed)}:{','.join(removed[:10])}")
    return removed


def load_library(root) -> Library:
    """載入素材庫。root 可為 repo 根目錄、scene_library 目錄或 manifest 路徑。

    同時合併 scene_library 與 pinned_photos（id 重複時 scene_library 優先）。
    找不到任何 manifest 時回傳空 Library 並在 warnings 說明，不 raise——
    planner 會據此走降級路徑，由上層決定是否大聲失敗。
    """
    root_path = Path(root).expanduser()
    library = Library(root=str(root_path))
    candidates: list[Path] = []
    if root_path.is_file() and root_path.suffix == ".json":
        candidates.append(root_path)
        candidates.append(root_path.parent.parent / "pinned_photos" / "manifest.json")
    else:
        candidates.extend([
            root_path / "assets" / "scene_library" / "manifest.json",
            root_path / "scene_library" / "manifest.json",
            root_path / "manifest.json",
            root_path / "assets" / "pinned_photos" / "manifest.json",
            root_path / "pinned_photos" / "manifest.json",
            root_path.parent / "pinned_photos" / "manifest.json",
        ])
    seen_paths: set[Path] = set()
    seen_ids: set[str] = set()
    seen_sha: set[str] = set()
    loaded_any = False
    for candidate in candidates:
        resolved = candidate.resolve() if candidate.exists() else candidate
        if resolved in seen_paths or not candidate.is_file():
            continue
        seen_paths.add(resolved)
        loaded_any = True
        _load_manifest(candidate, library, seen_ids, seen_sha)
    if not loaded_any:
        library.warnings.append(f"no_manifest_found:{root_path}")
    # 收集庫併入（唯一素材資料庫）：root 可能是 scene_library 目錄，
    # repo 根 = 其上兩層；逐一試候選根，找到 catalog 就用。
    for repo_root in (root_path, root_path.parent, root_path.parent.parent,
                      Path.cwd()):
        try:
            extra = _media_library_items(repo_root.resolve(),
                                         seen_ids, seen_sha)
        except Exception as exc:  # 收集庫壞掉不擋片，走種子庫
            library.warnings.append(f"media_library_skip:{exc}")
            extra = []
        if extra:
            library.items.extend(extra)
            library.warnings.append(
                f"media_library_merged:{len(extra)}")
            break
    return library


def attribution_lines(items) -> list[str]:
    """產生說明欄署名行（去重、只列需要署名者）。

    items 可為 LibraryItem、Match 或含 credit_line/creator 的 dict。
    CC BY 類授權即使 attribution_required 未標也列入（授權要求優先）。
    """
    lines: list[str] = []
    seen: set[str] = set()
    for entry in items or []:
        item = entry.item if isinstance(entry, Match) else entry
        if isinstance(item, dict):
            get = item.get
            item_id = str(get("id") or "")
            required = bool(get("attribution_required"))
            credit = str(get("credit_line") or get("credit") or "")
            creator = str(get("creator") or "")
            title = str(get("title_zh") or get("title") or "")
            license_name = str(get("license") or "")
            source_url = str(get("source_url") or "")
        else:
            item_id = getattr(item, "id", "")
            required = bool(getattr(item, "attribution_required", False))
            credit = getattr(item, "credit_line", "") or ""
            creator = getattr(item, "creator", "") or ""
            title = getattr(item, "title_zh", "") or ""
            license_name = getattr(item, "license", "") or ""
            source_url = getattr(item, "source_url", "") or ""
        license_requires = license_name.upper().startswith("CC BY")
        if not (required or license_requires):
            continue
        if item_id and item_id in seen:
            continue
        seen.add(item_id)
        line = credit or " / ".join(p for p in (title, creator) if p)
        if not line:
            continue
        if license_name and license_name not in line:
            line = f"{line}（{license_name}）"
        if source_url and source_url not in line:
            line = f"{line} {source_url}"
        lines.append(line)
    return lines
