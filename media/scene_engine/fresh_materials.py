"""今日即時素材（Mo 2026-12-18）：日報素材依當天內容即時找新素材優先，
靜態 scene_library（37 項、2026-12-15 備好）只當備援。

根源：render 只讀事前備好的 37 項庫、從不即時搜尋，收集流程
（pixabay_asset_collector 每週）收進的是加密 media_library，
從未餵進 scene_library——所以每天看起來同一支。

本模組在規劃前（組裝前備料，不違反「render 只組裝」：抓取發生在
plan 之前、素材先落檔驗證存在才進庫）依當天分鏡主題向 Pixabay
搜尋影片，下載短片段到 fresh 目錄，以 fresh_daily 類別併入素材庫；
planner 對 fresh 給優先分、近 3 集用過硬排除優先。無 API key 或
抓取失敗就回空清單、走原庫備援，絕不擋片、絕不編素材。
"""
from __future__ import annotations

import json
import os
import subprocess
import urllib.parse
import urllib.request

# 分鏡主題詞 -> Pixabay 英文查詢（只查真實場景詞，不查幣種 logo 圖）
_TOPIC_QUERIES = (
    (("ETF", "機構", "資金流"), "wall street stock exchange building"),
    (("央行", "利率", "升息", "降息"), "central bank building city"),
    (("交易所", "搬走", "提領", "儲備"), "cryptocurrency trading screen"),
    (("市值", "排名", "超車"), "stock market chart screen"),
    (("監管", "法案", "國會", "借貸"), "washington dc capitol building"),
    (("恐懼", "情緒", "恐慌"), "stock market red chart falling"),
    (("反彈", "空單", "回補"), "stock chart rising green"),
    (("穩定幣", "泰達"), "us dollar banknotes counting"),
    (("日本", "東京"), "tokyo city skyline"),
    (("歐洲", "英國", "倫敦"), "london city financial district"),
    (("台灣", "台股", "半導體"), "taipei city skyline"),
    (("挖礦", "礦工"), "bitcoin mining facility"),
    (("錢包", "冷錢包"), "hardware wallet cryptocurrency"),
)
_DEFAULT_QUERIES = ("stock market trading screens",
                    "financial district city aerial",
                    "cryptocurrency bitcoin chart")


def queries_for_topics(topics: list[str], limit: int = 6) -> list[str]:
    """由當天分鏡標題挑查詢（決定性、去重）。"""
    picked: list[str] = []
    haystack = " ".join(topics or [])
    for triggers, query in _TOPIC_QUERIES:
        if any(t in haystack for t in triggers) and query not in picked:
            picked.append(query)
    for query in _DEFAULT_QUERIES:
        if len(picked) >= limit:
            break
        if query not in picked:
            picked.append(query)
    return picked[:limit]


def _search(query: str, api_key: str) -> list[dict]:
    params = {"key": api_key, "q": query, "video_type": "film",
              "orientation": "horizontal", "safesearch": "true",
              "per_page": 10, "page": 1}
    url = "https://pixabay.com/api/videos/?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(
        url, headers={"User-Agent": "daily-crypto-podcast/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8")).get("hits") or []


def _download_clip(hit: dict, out_path: str) -> bool:
    videos = hit.get("videos") or {}
    url = ""
    for quality in ("medium", "large", "small"):
        if (videos.get(quality) or {}).get("url"):
            url = videos[quality]["url"]
            break
    if not url:
        return False
    cmd = ["ffmpeg", "-y", "-v", "error", "-rw_timeout", "20000000",
           "-i", url, "-t", "12",
           "-vf", "scale=1920:1080:force_original_aspect_ratio=increase,"
                  "crop=1920:1080,fps=30,setsar=1,format=yuv420p",
           "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
           out_path]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=150)
    except (OSError, subprocess.SubprocessError):
        return False
    return os.path.isfile(out_path) and os.path.getsize(out_path) > 10000


def fetch_fresh_items(topics: list[str], dest_dir: str,
                      *, max_items: int = 8,
                      recent_ids: set[str] | None = None) -> list[dict]:
    """回傳可併入素材庫的 manifest dict 清單；失敗回空（走備援庫）。"""
    api_key = (os.environ.get("PIXABAY_API_KEY") or "").strip()
    if not api_key:
        print("[FreshMaterials] 無 PIXABAY_API_KEY，走靜態素材庫備援")
        return []
    os.makedirs(dest_dir, exist_ok=True)
    items: list[dict] = []
    seen: set[str] = set(recent_ids or ())
    for query in queries_for_topics(topics):
        if len(items) >= max_items:
            break
        try:
            hits = _search(query, api_key)
        except Exception as exc:  # 網路失敗不擋片
            print(f"[FreshMaterials] 搜尋失敗 {query}: {exc}")
            continue
        for hit in hits:
            if len(items) >= max_items:
                break
            item_id = f"fresh_pixabay_{hit.get('id')}"
            if item_id in seen:
                continue
            seen.add(item_id)
            out_path = os.path.join(dest_dir, f"{item_id}.mp4")
            if not _download_clip(hit, out_path):
                continue
            tags = [t.strip() for t in str(hit.get("tags") or "").split(",")]
            items.append({
                "id": item_id, "type": "video", "file": out_path,
                "title_zh": f"今日素材：{query}",
                "keywords": tags + query.split(),
                "entities": [], "categories": ["fresh_daily"],
                "source_url": hit.get("pageURL") or "",
                "creator": hit.get("user") or "",
                "license": "Pixabay License",
                "credit_line": f"Video by {hit.get('user', '')} on Pixabay",
                "duration_sec": 12,
            })
            break  # 每組查詢最多 1 支，確保主題分散
    print(f"[FreshMaterials] 今日即時素材 {len(items)} 支："
          f"{[i['id'] for i in items]}")
    return items
