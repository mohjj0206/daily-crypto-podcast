"""Pinned real-video library for Mini Story (M-R4, 2026-12-12).

Mo 2026-12-12 18:06/18:08/18:09（standing rule）：M 輪起 Muse 親自挑選並釘選
驗證過的真實影片，逐幕指定；渲染時素材只來自預先建好的本地庫＋釘選素材＋
程式圖表，渲染當下不再對外搜尋（Pixabay）配素材。

This module is the local library side of that rule:

- ``PINNED_VIDEO_CLIPS``：已驗證的 Mixkit 影片（逐支看過中段畫面、量過
  25%/75% 幀 PSNR 9.9–22.9 dB，確認是真實動態），裁成 8 秒、放在
  ``assets/pinned_videos/``（附 ``manifest.json``，Mixkit License，商業可用、
  不需署名）。檔案原則上在 repo 內；但 mp4 是二進位檔，GitHub connector
  的 snapshot push 推不上去（M2 前置：遠端只有 0 位元組佔位），所以
  ``ensure_pinned_videos()`` 會在渲染準備階段按 manifest 記載的
  ``source_url`` 把缺的同一支補抓回來——取回已驗證的檔案，不做搜尋。
- ``MVRV_PIN_SCHEDULE``：MVRV 這集的釘選排程——以大標前綴＋該標題下的
  beat 序號指定（切分後 beat 仍保留來源頁的 ``big``，所以排程在切分後、
  ``vary_beat_layouts`` 後套用才穩定）。每幕釘一支 8 秒全幅影片
  （``position=full_background``、``fit=cover``），其餘 beat 仍走原生圖表，
  形成「圖表幕／影片幕交錯」，同時解 M-R6（公式幕 150–210s 近乎相同）。
- ``apply_pinned_video_schedule(page_data)``：把排程寫進 beat 的
  ``manual_visual_assets``；Revide 端 ``book_manual``＋``full_background``
  會全幅播影片、只疊標題／逐句重點（不畫原生版型），符合 Mo 11:29
  「素材是主角就全幅顯示」。
- ``max_single_visual_hold``／``MAX_SINGLE_VISUAL_HOLD_SECONDS``（M-R2）：
  渲染前關卡——同一視覺（同一支釘選影片／同一種圖表／同一版型＋同一大標）
  連續出現不得超過 30 秒；超標在 TTS／渲染前擋下。主題頁（第 0 幕 Hook）
  是固定開場，不列入計算。

The schedule is episode-specific (MVRV titles). A future episode with
different titles simply matches nothing — no pins attached, no crash — until
its own schedule is added here.
"""

import json
import os
import shutil
import urllib.error
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PINNED_VIDEO_DIR = "assets/pinned_videos"
PINNED_VIDEO_MANIFEST = "assets/pinned_videos/manifest.json"
PINNED_VIDEO_MANIFEST_PATH = REPO_ROOT / PINNED_VIDEO_MANIFEST

# M-R2：單一視覺最長持有上限（秒）。切分把每幕壓到 ≤20 秒，所以
# 30 秒上限等價於「同一視覺最多連續兩幕、且第二幕必須短於 10 秒」；
# 實務上釘選影片交錯後，每段同一視覺都只有一幕（≤20 秒）。
MAX_SINGLE_VISUAL_HOLD_SECONDS = 30.0

PINNED_VIDEO_CLIPS = {
    "mixkit_btc_magnifier_chart_47790": {
        "file": "assets/pinned_videos/btc_magnifier_chart_47790.mp4",
        "duration_seconds": 8.0,
        "content": "放大鏡在 K 線圖上移動檢視比特幣走勢",
    },
    "mixkit_btc_coins_spinning_38731": {
        "file": "assets/pinned_videos/btc_coins_spinning_38731.mp4",
        "duration_seconds": 8.0,
        "content": "金色比特幣在桌面旋轉",
    },
    "mixkit_btc_cash_chart_45704": {
        "file": "assets/pinned_videos/btc_cash_chart_45704.mp4",
        "duration_seconds": 6.72,
        "content": "比特幣與現金擺在股市圖表前",
    },
    "mixkit_btc_stack_rotating_46991": {
        "file": "assets/pinned_videos/btc_stack_rotating_46991.mp4",
        "duration_seconds": 8.0,
        "content": "一疊比特幣在桌上旋轉",
    },
    "mixkit_market_screens_9607": {
        "file": "assets/pinned_videos/market_screens_9607.mp4",
        "duration_seconds": 8.0,
        "content": "多面板市場行情螢幕",
    },
    "mixkit_candlestick_falling_47012": {
        "file": "assets/pinned_videos/candlestick_falling_47012.mp4",
        "duration_seconds": 8.0,
        "content": "下跌的 K 線圖",
    },
    "mixkit_investor_tablet_charts_45706": {
        "file": "assets/pinned_videos/investor_tablet_charts_45706.mp4",
        "duration_seconds": 8.0,
        "content": "投資人用平板查看股市圖表（僅手部）",
    },
    "mixkit_analyst_realtime_47214": {
        "file": "assets/pinned_videos/analyst_realtime_47214.mp4",
        "duration_seconds": 8.0,
        "content": "分析師即時看盤（側臉可見）",
    },
    "mixkit_numbers_on_glasses_47792": {
        "file": "assets/pinned_videos/numbers_on_glasses_47792.mp4",
        "duration_seconds": 8.0,
        "content": "數字倒映在眼鏡上",
    },
}

# MVRV 釘選排程：(大標前綴, 該標題下的 beat 序號, 影片 id)。
# 相鄰兩幕釘選絕不用同一支（關卡 identity 會把相鄰同片算成連續持有）；
# 每個長段（歷史 4 幕、實戰 5 幕、限制 4 幕）至少每隔一幕釘一支，
# 保證同一視覺連續不超過一幕。
MVRV_PIN_SCHEDULE = [
    # Q-R4：主題頁（page_data[0]，19.6–69s）是前三場景的第一幕；P 輪
    # 它是 native、零真實素材，第一支看得見的影片拖到 269s。Q-R5 把
    # 主題頁切成 ≤20s 的 beats 後，這三個序號各釘一支不同影片（與下一
    # 組「先分清楚」首支放大鏡不同支，不違反相鄰不同片規則）。
    ("MVRV 估值溫度計", 0, "mixkit_btc_coins_spinning_38731"),
    ("MVRV 估值溫度計", 1, "mixkit_market_screens_9607"),
    ("MVRV 估值溫度計", 2, "mixkit_btc_stack_rotating_46991"),
    ("先分清楚", 0, "mixkit_btc_magnifier_chart_47790"),
    ("先分清楚", 2, "mixkit_btc_coins_spinning_38731"),
    # N-R2：草稿大標是「2個市值」（阿拉伯數字 2），舊前綴「兩個市值」
    # 永遠對不上——M 輪公式幕因此一支釘選影片都沒拿到，M-R6 形同未做。
    ("2個市值", 0, "mixkit_market_screens_9607"),
    ("2個市值", 2, "mixkit_btc_cash_chart_45704"),
    ("冷熱區間", 0, "mixkit_btc_stack_rotating_46991"),
    ("冷熱區間", 2, "mixkit_btc_coins_spinning_38731"),
    ("歷史案例", 0, "mixkit_market_screens_9607"),
    ("歷史案例", 2, "mixkit_candlestick_falling_47012"),
    ("Z-Score", 1, "mixkit_numbers_on_glasses_47792"),
    ("實戰三步驟", 1, "mixkit_investor_tablet_charts_45706"),
    ("實戰三步驟", 3, "mixkit_analyst_realtime_47214"),
    ("限制與用法", 1, "mixkit_btc_coins_spinning_38731"),
    ("限制與用法", 2, "mixkit_numbers_on_glasses_47792"),
    ("MVRV 是溫度計", 1, "mixkit_btc_stack_rotating_46991"),
]


# Q-R4：Shorts 三段背景捲軸（按 beat 序號）。H7：Shorts 背景影片必須
# 蓋滿整個 beat，絕不循環播一支 8 秒短片；因此每段串「各用一次」的
# 不同影片，總長蓋過該段口播（beat 0 約 13.5s→16s、beat 1 約 11.5s→16s、
# beat 2 約 26.6s→30.7s），再由 build_shorts_pinned_reel 裁到段長。
# 來源只限 manifest 已驗證的釘選影片；捲軸建不出來時 Shorts 退回
# 原生動態背景，不炸整支片。
SHORTS_PINNED_REELS = (
    ("mixkit_btc_coins_spinning_38731", "mixkit_btc_stack_rotating_46991"),
    ("mixkit_btc_magnifier_chart_47790", "mixkit_market_screens_9607"),
    (
        "mixkit_btc_coins_spinning_38731",
        "mixkit_market_screens_9607",
        "mixkit_btc_cash_chart_45704",
        "mixkit_candlestick_falling_47012",
    ),
)


def load_pinned_manifest(manifest_path=None):
    """讀 manifest.json，回傳 [{id, file, source_url}]（跳過缺 file 的條目）。

    manifest 是唯一權威來源：9 支影片的檔名與 Mixkit CDN 連結都在裡面；
    ``PINNED_VIDEO_CLIPS`` 只管排程用的 id→檔名對照，不含連結。
    """
    path = Path(manifest_path) if manifest_path is not None else PINNED_VIDEO_MANIFEST_PATH
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    clips = []
    for entry in (data or {}).get("clips") or []:
        if not isinstance(entry, dict) or not entry.get("file"):
            continue
        clips.append({
            "id": str(entry.get("id") or ""),
            "file": str(entry["file"]),
            "source_url": str(entry.get("source_url") or ""),
        })
    return clips


def _is_valid_mp4(path):
    """檔案存在、大小 >0、且前 32 位元組含 MP4 ftyp box 才算有效影片。

    遠端佔位檔是 0 位元組、下載一半的殘檔沒有 ftyp——兩種都要觸發補抓，
    不能只看 is_file()。
    """
    try:
        if Path(path).stat().st_size <= 0:
            return False
        with open(path, "rb") as handle:
            return b"ftyp" in handle.read(32)
    except OSError:
        return False


def _download_file(url, dest, timeout=120):
    """下載單一檔案到 dest（支援 http(s)／file://），原子寫入。

    先寫 ``<dest>.tmp-fetch`` 再 rename，避免失敗殘檔被誤認成有效影片。
    """
    request = urllib.request.Request(
        url, headers={"User-Agent": "daily-crypto-podcast pinned-video fetch (M2)"}
    )
    tmp = Path(dest).with_suffix(Path(dest).suffix + ".tmp-fetch")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            with open(tmp, "wb") as out:
                shutil.copyfileobj(response, out)
        tmp.replace(dest)
    except Exception:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def ensure_pinned_videos(manifest_path=None, video_dir=None, download=None, timeout=120):
    """M2：釘選影片缺檔時自動補抓（渲染準備階段呼叫）。

    逐支檢查 manifest 列出的影片：本地已是有效 MP4 就跳過；缺檔、0 位元組、
    或不是有效 MP4，就從該支 manifest 記載的 ``source_url`` 下載同一支
    到 ``assets/pinned_videos/<file>``，下載後再驗一次檔頭。

    這不是渲染時對外搜尋：9 支都是 Muse 事先逐支看過、驗證過、寫死在
    manifest 裡的，補抓只是取回已選定的檔案，不做關鍵字匹配、不走 Pixabay。
    任何一支補抓失敗就 raise RuntimeError（附上 clip、URL、錯誤），
    絕不靜默跳過、絕不退回 Pixabay 搜尋——缺素材寧可讓渲染在準備階段
    就明確失敗，也不要出缺畫面的成品。

    ``download`` 可注入 ``(url, dest, timeout)`` 簽名的下載函式（小測試用）。
    回傳 ``{"fetched": [...], "already_present": [...], "failed": [...]}``。
    """
    fetch = download or _download_file
    base = Path(video_dir) if video_dir is not None else REPO_ROOT / PINNED_VIDEO_DIR
    fetched, present, failed = [], [], []
    for clip in load_pinned_manifest(manifest_path):
        clip_id = clip["id"]
        dest = base / clip["file"]
        if _is_valid_mp4(dest):
            present.append(clip_id)
            continue
        url = clip["source_url"]
        if not url:
            failed.append({
                "clip": clip_id, "file": clip["file"], "url": url,
                "error": "manifest 未記載 source_url，無法補抓",
            })
            print(f"[PinnedVideo M2] 補抓失敗：{clip_id}（{clip['file']}）：manifest 未記載 source_url")
            continue
        try:
            print(f"[PinnedVideo M2] 缺檔補抓：{clip_id} ← {url}")
            fetch(url, dest, timeout)
            if not _is_valid_mp4(dest):
                raise RuntimeError("下載後驗證失敗：檔案不存在、大小為 0 或不是有效 MP4")
            fetched.append(clip_id)
        except Exception as exc:  # noqa: BLE001
            failed.append({
                "clip": clip_id, "file": clip["file"], "url": url,
                "error": f"{type(exc).__name__}: {exc}",
            })
            print(f"[PinnedVideo M2] 補抓失敗：{clip_id} ← {url}：{type(exc).__name__}: {exc}")
    print(
        "[PinnedVideo M2] 釘選影片就緒："
        + json.dumps(
            {"fetched": fetched, "already_present": present, "failed": [f["clip"] for f in failed]},
            ensure_ascii=False,
        )
    )
    if failed:
        raise RuntimeError(
            "[PinnedVideo M2] 釘選影片缺檔補抓失敗（不退回 Pixabay 搜尋）："
            + json.dumps(failed, ensure_ascii=False)
        )
    return {"fetched": fetched, "already_present": present, "failed": failed}


def pinned_video_path(clip_id):
    """Repo-relative path of a pinned clip; empty when unknown."""
    clip = PINNED_VIDEO_CLIPS.get(str(clip_id or ""))
    return str(clip.get("file") or "") if clip else ""


def local_materials_only():
    """P 輪：渲染只用本地庫＋釘選素材＋程式圖表，不對外搜尋。

    環境變數 ``MINI_STORY_LOCAL_MATERIALS_ONLY`` 只有在明確設為
    ``0``／``false``／``no``／``off`` 時才關閉；未設定或任何其他值
    都開啟——P 輪起 Mini Story 預設就是本地素材模式（Mo 2026-12-12
    18:08–18:09 常駐規則：全部素材事前備妥、渲染時不准外部搜尋；
    O 輪 run 48982929067 仍有 24 次 Pixabay 額度用完、毒素材全數來自
    渲染時搜尋）。本地照片庫仍近乎為空時，缺場景寧可走程式圖表或
    已釘選影片，也不要回退到渲染時搜尋。
    釘選影片不走這條開關——它們本來就是本地檔案。
    """
    raw = str(os.environ.get("MINI_STORY_LOCAL_MATERIALS_ONLY") or "").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _pinned_clip_id(item):
    """A beat's pinned video id, if it has exactly one pinned video asset."""
    page = (item or {}).get("page") or {}
    for asset in page.get("manual_visual_assets") or []:
        if isinstance(asset, dict) and str(asset.get("id") or "").startswith("pinned_video:"):
            return str(asset["id"]).split(":", 1)[1]
    return ""


def beat_visual_identity(item):
    """One beat's visual identity for the max-hold gate (M-R2).

    釘選影片用影片 id；有圖表的用圖表種類；其餘用版型；再加該幕大標——
    同一張圖表在不同章節不算同一視覺，但同一章節內連續兩幕同版型
    （vary 沒換掉時）仍算連續持有，必須被釘選影片打斷。
    """
    page = (item or {}).get("page") or {}
    clip_id = _pinned_clip_id(item)
    if clip_id:
        visual = "pinned_video:" + clip_id
    elif isinstance(page.get("chart_spec"), dict) and page["chart_spec"].get("kind"):
        kind = str(page["chart_spec"]["kind"])
        # N-R1：圖表 identity 認「狀態」不只認 kind——同一張圖逐態揭示
        # 時，每個 beat 是不同視覺（chart:mvrv_formula#s0、#s1…）。
        # 舊路徑（沒有 chart_state）沿用 chart:<kind>，行為不變。
        state = page.get("chart_state") or {}
        try:
            stage = int(state.get("stage"))
            stages = int(state.get("stages"))
        except (TypeError, ValueError):
            stage = stages = None
        if stage is not None and stages:
            visual = f"chart:{kind}#s{stage}"
        else:
            visual = "chart:" + kind
    elif page.get("chart_path") or page.get("chart"):
        visual = "chart:attached"
    else:
        visual = "layout:" + str(page.get("layout") or page.get("slide_type") or "unknown")
    return (visual, str(page.get("big") or ""))


def max_single_visual_hold(page_data):
    """Longest run of consecutive beats sharing one visual identity.

    第 0 幕（主題頁／Hook）是固定開場，不列入。回傳
    ``{"max_hold_seconds", "worst": {"start_beat", "beats", "identity",
    "hold_seconds"}, "runs": [...]}``。
    """
    runs = []
    current = None
    for index, item in enumerate(page_data or []):
        if index == 0:
            continue
        identity = beat_visual_identity(item)
        duration = float(item.get("dur") or 0)
        if current is not None and current["identity"] == identity:
            current["beats"] += 1
            current["hold_seconds"] = round(current["hold_seconds"] + duration, 3)
        else:
            if current is not None:
                runs.append(current)
            current = {
                "start_beat": index,
                "beats": 1,
                "identity": identity,
                "hold_seconds": round(duration, 3),
            }
    if current is not None:
        runs.append(current)
    worst = max(runs, key=lambda run: run["hold_seconds"]) if runs else None
    return {
        "max_hold_seconds": round(worst["hold_seconds"], 3) if worst else 0.0,
        "worst": worst,
        "runs": runs,
    }


def pinned_video_seconds(page_data):
    """Total seconds of pinned-video windows in the final beat list."""
    total = 0.0
    for item in page_data or []:
        page = (item or {}).get("page") or {}
        for asset in page.get("manual_visual_assets") or []:
            if isinstance(asset, dict) and str(asset.get("id") or "").startswith("pinned_video:"):
                total += float(asset.get("duration_seconds") or 0)
    return round(total, 3)


def visible_pinned_video_seconds(page_data):
    """Seconds of pinned video the audience can actually see.

    P 輪（O 輪第 11 項）：``pinned_video_seconds`` 只計「有放進時間軸」，
    O 輪宣稱 95.184 秒、逐秒像素差＋逐幀目視只證實約 24 秒——其餘釘選
    影片在不透明投影片後方播放，觀眾完全看不到。這個函式只計「看得見」
    的窗口：

    - ``full_background``：P 輪起疊層計畫在釘選影片窗口內只放標題列
      （見 media/slide_overlay_plan.build_overlay_plan 的
      ``full_background_video_until``），影片全幅可見，窗口全計。
    - 側欄（``left``／``right``／``left_wide``／``right_wide``）：影片
      在自己的面板裡播放，不被投影片蓋住，窗口全計。
    - ``full_overlay``：影片以 0.34 透明度壓在投影片下，只計 0——
      觀眾看到的是投影片，不是影片。
    - 其他／未知位置：不計。
    - Q-R2：渲染器端 data-slide guard（episode.tsx）會作廢數據投影片
      上非 book_manual 的影片節點；釘選影片是 book_manual（Q-R1 後
      豁免），影片節點存在且疊層計畫在窗口內只放標題列，全幅可見。
      資產字典沒有 media_role 時視為 book_manual（_select_source_media
      對人工素材的判定）；若將來有非 book_manual 的釘選影片出現在
      數據投影片上，它會被 guard 作廢，這裡不計。

    前提是疊層計畫確實做到標題列模式——小測試 P-R2 直接驗疊層計畫
    的矩形（影片窗口內不得有不透明大面板），不是只信這個加總。
    """
    total = 0.0
    for item in page_data or []:
        page = (item or {}).get("page") or {}
        for asset in page.get("manual_visual_assets") or []:
            if not isinstance(asset, dict):
                continue
            if not str(asset.get("id") or "").startswith("pinned_video:"):
                continue
            position = str(asset.get("position") or "")
            if position not in ("full_background", "left", "right", "left_wide", "right_wide"):
                continue
            media_role = str(asset.get("media_role") or "book_manual")
            if is_data_slide_layout(page) and media_role != "book_manual":
                continue
            total += float(asset.get("duration_seconds") or 0)
    return round(total, 3)


# Q-R2：數據投影片判定——與 revideo_engine/src/scenes/episode.tsx 的
# DATA_SLIDE_TOKENS 及 media/revideo_renderer._is_data_slide_scene 同規則
#（版型 token／chart_spec／chart points ≥2）。三處任一改規則，其餘兩處
# 必須同步改；小測試 Q-R2 直接對照三邊在 MVRV 最終場景清單上的判定。
DATA_SLIDE_LAYOUT_TOKENS = (
    "comparison", "versus", "document", "news", "data", "metric", "bar", "chart",
)


def is_data_slide_layout(page):
    """這一頁在渲染器眼中是不是數據投影片（comparison/document/news/
    metrics/chart 等）。數據投影片上的影片節點只有 book_manual 能存活，
    其餘會被 episode.tsx 的 data-slide guard 作廢。"""
    page = page if isinstance(page, dict) else {}
    direction = page.get("visual_direction") or {}
    layout = str(
        direction.get("layout") or page.get("layout") or page.get("layout_type")
        or page.get("slide_type") or "evidence"
    ).strip().lower()
    range_chart = page.get("range_chart") or {}
    if isinstance(range_chart, dict) and len(range_chart.get("zones") or []) >= 2:
        layout = "comparison"
    if any(layout == token or layout.startswith(token) for token in DATA_SLIDE_LAYOUT_TOKENS):
        return True
    if page.get("chart_spec"):
        return True
    chart = page.get("chart")
    if isinstance(chart, dict) and len(chart.get("points") or []) >= 2:
        return True
    return False


def build_shorts_pinned_reel(clip_ids, duration_seconds, output_path):
    """Q-R4：把已驗證的釘選影片串成一支 Shorts 背景捲軸。

    H7：Shorts 背景影片必須蓋滿整個 beat，絕不循環播一支 8 秒短片；
    因此按 clip_ids 順序串「各用一次」的不同影片，總長蓋過
    duration_seconds 後裁到該長度，再 cover-crop 成 1080×1920 直式。
    來源只限 manifest 裡已驗證的釘選影片（先跑 ensure_pinned_videos
    補抓缺檔），不做關鍵字匹配、不走 Pixabay。輸出只有畫面、沒有音軌
    （Shorts 音訊是旁白混音，背景影片的原音不應混進來）。
    任何失敗（缺檔、ffmpeg 失敗、總長不足）都回傳 None、不 raise——
    Shorts 退回原生動態背景，絕不因此炸掉整支片。
    """
    import subprocess
    import tempfile

    from media.ffmpeg_utils import write_concat_manifest

    try:
        ensure_pinned_videos()
    except Exception:  # noqa: BLE001 - 補抓失敗就退回原生背景，不炸 Shorts
        return None
    entries = []
    covered = 0.0
    for clip_id in clip_ids or []:
        clip = PINNED_VIDEO_CLIPS.get(str(clip_id))
        if not clip:
            continue
        absolute = REPO_ROOT / clip["file"]
        if not absolute.is_file():
            continue
        seconds = float(clip.get("duration_seconds") or 0)
        if seconds <= 0:
            continue
        entries.append((str(absolute), seconds))
        covered += seconds
        if covered >= float(duration_seconds or 0):
            break
    if not entries or covered < float(duration_seconds or 0) or float(duration_seconds or 0) <= 0:
        return None
    try:
        with tempfile.TemporaryDirectory(prefix="shorts_reel_") as tmpdir:
            list_path = os.path.join(tmpdir, "reel.txt")
            write_concat_manifest(entries, list_path)
            subprocess.run(
                [
                    "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_path,
                    "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920",
                    "-t", str(float(duration_seconds)),
                    "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
                    str(output_path),
                ],
                check=True,
                capture_output=True,
                timeout=300,
            )
    except Exception:  # noqa: BLE001 - 任何 ffmpeg 失敗都退回原生背景
        return None
    if not os.path.isfile(str(output_path)) or os.path.getsize(str(output_path)) <= 0:
        return None
    return str(output_path)


def apply_pinned_video_schedule(page_data, schedule=None):
    """Attach pinned videos to the scheduled beats (after split + vary).

    以大標前綴分組、同組內按順序取 beat 序號；排程指定到的 beat 寫入
    ``manual_visual_assets``（全幅、cover、從 beat 起點播 8 秒）。
    已有不同位置人工素材的 beat 跳過（不讓 _manual_asset_schedule
    報「同一幕多筆素材版型不同」炸掉整支片），並在回傳結果裡註明。
    回傳 ``{"applied": [...], "skipped": [...]}``。

    M2：套用排程前先跑 ``ensure_pinned_videos()``——遠端缺檔（0 位元組
    佔位）時先按 manifest 補抓已驗證的同一支，檔案齊了才套排程；
    補抓失敗會直接 raise，不會在這裡靜默跳過整段釘選。
    """
    ensure_pinned_videos()
    schedule = list(MVRV_PIN_SCHEDULE if schedule is None else schedule)
    wanted = {}
    for title_prefix, ordinal, clip_id in schedule:
        wanted.setdefault(str(title_prefix), {})[int(ordinal)] = str(clip_id)
    groups = {}
    order = []
    for item in page_data or []:
        big = str(((item or {}).get("page") or {}).get("big") or "")
        key = next((prefix for prefix in wanted if big.startswith(prefix)), None)
        if key is None:
            continue
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(item)
    applied, skipped = [], []
    for key in order:
        for ordinal, clip_id in sorted(wanted[key].items()):
            beats = groups[key]
            if ordinal >= len(beats):
                skipped.append({"title": key, "ordinal": ordinal, "clip": clip_id, "reason": "beat 不存在"})
                continue
            item = beats[ordinal]
            page = item["page"]
            existing = page.get("manual_visual_assets") or []
            if any(
                isinstance(asset, dict) and str(asset.get("position") or "right") != "full_background"
                for asset in existing
            ):
                skipped.append({"title": key, "ordinal": ordinal, "clip": clip_id, "reason": "已有不同位置人工素材"})
                continue
            clip = PINNED_VIDEO_CLIPS.get(clip_id)
            if not clip:
                skipped.append({"title": key, "ordinal": ordinal, "clip": clip_id, "reason": "未知影片 id"})
                continue
            absolute = REPO_ROOT / clip["file"]
            if not absolute.is_file():
                skipped.append({"title": key, "ordinal": ordinal, "clip": clip_id, "reason": "檔案不存在：" + clip["file"]})
                continue
            duration = min(float(clip["duration_seconds"]), float(item.get("dur") or 0))
            page["manual_visual_assets"] = [
                {
                    "id": "pinned_video:" + clip_id,
                    "path": clip["file"],
                    "position": "full_background",
                    "fit": "cover",
                    "motion": "evidence",
                    "media_role": "book_manual",
                    "start_seconds": 0,
                    "duration_seconds": round(duration, 3),
                }
            ]
            applied.append({
                "title": key, "ordinal": ordinal, "clip": clip_id,
                "duration_seconds": round(duration, 3),
            })
    return {"applied": applied, "skipped": skipped}
