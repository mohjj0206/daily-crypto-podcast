"""Daily 修正第四輪（2026-12-13）項目 7：無關 B-roll 與渲染時即時搜尋。

對照 run 49093969374 的 VERDICT（6/14）項目 4／11：
- 渲染時仍對外搜 Pixabay：daily_broll_audit.json 2,116 列稽核紀錄中
  24 次 request_source=network 的搜尋。上一輪只在 fetch_pixabay_broll
  （單支路徑）設了 BROLL_LOCAL_ONLY 關卡，Daily 實際走的
  fetch_pixabay_broll_reel（reel 路徑）完全沒檢查，旗標形同虛設。
- 被拒場景重疊：seg4／8／14 連兩輪被拒；reel 路徑完全不查黑名單，
  視覺拒絕也不進黑名單；assets/broll_history.json 本機根本沒有
  rejected_asset_ids，黑名單只有 coffee 一個種子。
- 無關 B-roll 新花樣：slide 12 綠幕佔位框（99048）、slide 13
  ADVERTISING／PLA 黑板（22134／22130）、slide 11 園藝 staking 照片
  （2448146）——圖片路徑完全不查黑名單。

每一項都測真正的呼叫路徑（resolve_scene_asset／fetch_broll_reel／
fetch_pixabay_broll_reel／fetch_pixabay_image_reel），不只測 helper。
舊程式上失敗、新程式上通過（stash 對照，見回報）。

執行：PYTHONPATH=. /home/hatch/.venv-test/bin/pytest tests/test_daily_round4_broll.py -q
"""
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from types import SimpleNamespace
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import broll_engine  # noqa: E402
from media.broll_policy import fetch_broll_reel  # noqa: E402
from media.broll_reporting import build_broll_report  # noqa: E402
from media.production_core import ProductionCore  # noqa: E402

ACCEPTED_CLIP = {
    "available": True, "accepted": True, "score": 0.28,
    "frame_scores": [0.27, 0.29, 0.28], "reason": "visual_match",
    "model": "test",
}


def _make_test_video(path, duration=8, with_audio=False):
    cmd = ["ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c=0x090d16:s=320x180:d={duration}"]
    if with_audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}", "-shortest"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p"]
    if with_audio:
        cmd += ["-c:a", "aac"]
    cmd += [str(path)]
    subprocess.run(cmd, check=True, capture_output=True, text=True)


def _make_test_image(path):
    cmd = [
        "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=0x2a4a6a:s=320x180:d=1",
        "-frames:v", "1", str(path),
    ]
    subprocess.run(cmd, check=True, capture_output=True, text=True)


def _good_library_clip(path):
    """一支內容正常的本地庫影片紀錄（金融行情畫面）。"""
    return {
        "asset_key": "goodkey308077",
        "path": str(path),
        "title": "stock market, finance, trading, investment, laptop, chart",
        "tags": "stock market, finance, trading, investment, laptop, chart",
        "search_query": "financial market chart",
        "keywords": "stock market, finance, trading",
        "creator": "test",
        "provider": "Pixabay",
        "source_id": "pixabay:308077:horizontal",
        "source_url": "https://pixabay.com/videos/id-308077/",
        "orientation": "horizontal",
        "duration_seconds": 8.0,
        "license": "Pixabay Content License",
        "license_url": "https://pixabay.com/service/license/",
        "attribution_required": False,
        "media_type": "video",
    }


def _greenscreen_library_clip(path):
    """run 49093969374 slide 12 的綠幕控制室片段（本地庫副本）。"""
    return {
        "asset_key": "db39a36d46e622e0bb54fb35cffe444b",
        "path": str(path),
        "title": "surveillance, control-room, security, operator, monitor",
        "tags": "police, swat, security, greenscreen, crime, government, terrorism",
        "search_query": "computer security",
        "keywords": "surveillance, control-room, security",
        "creator": "test",
        "provider": "Pixabay",
        "source_id": "pixabay:99048:horizontal",
        "source_url": "https://pixabay.com/videos/id-99048/",
        "orientation": "horizontal",
        "duration_seconds": 8.0,
        "license": "Pixabay Content License",
        "license_url": "https://pixabay.com/service/license/",
        "attribution_required": False,
        "media_type": "video",
    }


@pytest.fixture
def isolated_episode(tmp_path, monkeypatch):
    """每測一集：工作目錄切到 tmp（所有相對路徑寫入都在此），網路釘死。"""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PIXABAY_API_KEY", "dummy-test-key")
    monkeypatch.delenv("BROLL_LOCAL_ONLY", raising=False)
    broll_engine.reset_episode_rotation()
    monkeypatch.setattr(
        broll_engine, "score_video_relevance", lambda *a, **k: dict(ACCEPTED_CLIP)
    )
    monkeypatch.setattr(broll_engine.media_asset_library, "find_assets", lambda *a, **k: [])
    monkeypatch.setattr(
        broll_engine.media_asset_library, "find_assets_many",
        lambda queries, **k: {str(q): [] for q in (queries or [])},
    )
    monkeypatch.setattr(broll_engine.media_asset_library, "register_asset_file", lambda *a, **k: None)
    monkeypatch.setattr(broll_engine.media_asset_library, "mark_asset_used", lambda *a, **k: None)
    monkeypatch.setattr(
        broll_engine.media_asset_library, "get_visual_screening",
        lambda *a, **k: dict(ACCEPTED_CLIP),
    )
    monkeypatch.setattr(broll_engine.media_asset_library, "set_visual_screening", lambda *a, **k: None)
    monkeypatch.setattr(
        "scripts.wiki_entity_assets.fetch_wiki_entity_image_for_text",
        lambda *a, **k: None,
    )
    return tmp_path


@pytest.fixture
def network_tripwire(monkeypatch):
    """數對外連線次數：任何 urlopen 都記一次並拋錯（不真的連線）。"""
    calls = []

    def fake_urlopen(request, *args, **kwargs):
        url = request.full_url if hasattr(request, "full_url") else str(request)
        calls.append(url)
        raise urllib.error.URLError("network disabled in test")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    # _query_pixabay 失敗會重試並 sleep；測試不需等重試間隔。
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    return calls


# ---------------------------------------------------------------- 渲染時對外搜尋
def test_local_only_reel_makes_no_network_search(isolated_episode, network_tripwire, monkeypatch):
    """本地優先模式下，reel 路徑（Daily 實際路徑）零對外搜尋。

    舊程式：fetch_pixabay_broll_reel 完全不檢查旗標，8 組查詢一路打到
    _query_pixabay，tripwire 記到連線。run 49093969374 的 24 次搜尋
    就是這樣漏的。
    """
    monkeypatch.setenv("BROLL_LOCAL_ONLY", "1")
    monkeypatch.setattr(broll_engine.media_asset_library, "pick_assets", lambda *a, **k: [])
    result = broll_engine.fetch_pixabay_broll_reel(
        "financial market chart", 8.0,
        cache_dir=str(isolated_episode / "cache"),
        clip_seconds=4.0, max_clips=2,
    )
    assert result is None, f"本地庫無命中時應回 None，不該有素材：{result}"
    assert network_tripwire == [], f"本地優先模式仍對外連線：{network_tripwire}"
    audit = broll_engine.get_episode_audit()
    assert not [
        item for item in audit
        if item.get("event") == "search"
        and item.get("request_source", "network") == "network"
    ], "稽核仍有對外搜尋事件"
    assert any(
        item.get("event") == "search_skipped" and item.get("reason") == "local_only_mode"
        for item in audit
    ), "應留下 local_only_mode 跳過紀錄"


def test_query_pixabay_hard_blocked_under_local_only(isolated_episode, network_tripwire, monkeypatch):
    """_query_pixabay 本身在本地優先模式下硬擋（任何呼叫點的兜底）。"""
    monkeypatch.setenv("BROLL_LOCAL_ONLY", "1")
    assert broll_engine._query_pixabay("bitcoin", broll_engine.HORIZONTAL) == []
    assert network_tripwire == [], f"_query_pixabay 仍對外連線：{network_tripwire}"
    assert any(
        item.get("event") == "search_blocked_local_only"
        for item in broll_engine.get_episode_audit()
    )


def test_local_only_reel_still_uses_library(isolated_episode, monkeypatch):
    """回歸：關掉搜尋不能把成片變全空底——本地庫命中仍要出片。

    這項在舊程式上也通過（本地優先本來就是先查庫）；它是護欄，
    防止修搜尋時把正常素材覆蓋一起修掉。
    """
    monkeypatch.setenv("BROLL_LOCAL_ONLY", "1")
    clip = isolated_episode / "libclip.mp4"
    _make_test_video(clip, duration=8)
    record = _good_library_clip(clip)
    monkeypatch.setattr(
        broll_engine.media_asset_library, "find_assets_many",
        lambda queries, **k: {
            str(q): [dict(record)] if str(q) == "financial market chart" else []
            for q in (queries or [])
        },
    )
    result = broll_engine.fetch_pixabay_broll_reel(
        "financial market chart", 8.0,
        cache_dir=str(isolated_episode / "cache"),
        clip_seconds=4.0, max_clips=2,
    )
    assert result is not None and os.path.isfile(result), "本地庫有命中卻沒出片"
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", result],
        check=True, capture_output=True, text=True,
    )
    assert float(probe.stdout.strip()) >= 3.0, "本地出片長度不足 3 秒"


def test_prep_mode_search_still_allowed(isolated_episode, network_tripwire, monkeypatch):
    """備料模式（旗標關閉）不受影響：搜尋仍可發出，本地庫仍優先。

    關卡只擋渲染模式；備料流程不設旗標，必須還能累積素材庫。
    """
    monkeypatch.delenv("BROLL_LOCAL_ONLY", raising=False)
    broll_engine._query_pixabay("bitcoin", broll_engine.HORIZONTAL)
    assert network_tripwire, "備料模式下 _query_pixabay 應仍嘗試連線（被 tripwire 擋下）"


# ---------------------------------------------------------------- 黑名單
def test_rejected_assets_in_blacklist(isolated_episode):
    """run 49093969374 被拒素材（Pixabay ID＋本地庫 key＋照片 ID）都在黑名單。"""
    for asset_id in (
        "99048", "db39a36d46e622e0bb54fb35cffe444b",  # slide 12 綠幕控制室
        "22134", "d9f2b7d46d6ee0cf4233bf98c74df1f9",  # slide 13 ADVERTISING 黑板
        "22130", "e81826e87256db2792fe5e0a5f86f89d",  # slide 13/14 PLAN/PLA 黑板
        "2448146", "pixabay-image:photo:2448146",  # slide 11 園藝 staking 照片
        "1797135822607",  # 舊種子：喝咖啡片段，仍在
    ):
        assert broll_engine.is_broll_rejected(asset_id) is True, f"{asset_id} 不在黑名單"
    assert broll_engine.is_broll_rejected("https://pixabay.com/videos/id-99048/") is True
    assert broll_engine.is_broll_rejected("1797135426860") is False, "不相關的 ID 被誤判"


def test_blacklisted_library_asset_skipped_in_reel(isolated_episode, monkeypatch):
    """reel 路徑的本地庫選材也要查黑名單（舊程式只在單支路徑查）。

    只給一支黑名單素材：新程式應跳過它、回 None；舊程式會直接選上出片。
    """
    monkeypatch.setenv("BROLL_LOCAL_ONLY", "1")
    clip = isolated_episode / "greenscreen.mp4"
    _make_test_video(clip, duration=8)
    record = _greenscreen_library_clip(clip)
    monkeypatch.setattr(
        broll_engine.media_asset_library, "find_assets_many",
        lambda queries, **k: {
            str(q): [dict(record)] for q in (queries or [])
        },
    )
    monkeypatch.setattr(broll_engine.media_asset_library, "pick_assets", lambda *a, **k: [])
    result = broll_engine.fetch_pixabay_broll_reel(
        "computer security", 8.0,
        cache_dir=str(isolated_episode / "cache"),
        clip_seconds=4.0, max_clips=2,
    )
    assert result is None, f"黑名單素材仍被選用出片：{result}"
    assert any(
        item.get("event") == "candidate_skipped"
        and item.get("reason") == "blacklisted_rejected_before"
        for item in broll_engine.get_episode_audit()
    ), "應留下黑名單跳過紀錄"


def test_blacklisted_image_skipped_in_reel(isolated_episode, monkeypatch):
    """圖片路徑也要查黑名單：園藝 staking 照片（2448146）不得再進片。"""
    monkeypatch.delenv("BROLL_LOCAL_ONLY", raising=False)
    photo_dir = isolated_episode / "assets" / "media_library"
    photo_dir.mkdir(parents=True)
    photo = photo_dir / "staking.jpg"
    _make_test_image(photo)
    photo_path = os.path.join("assets", "media_library", "staking.jpg")
    calls = {"n": 0}

    def fake_fetch_pixabay_image(*args, **kwargs):
        calls["n"] += 1
        return photo_path if calls["n"] == 1 else None

    monkeypatch.setattr(
        broll_engine.media_asset_library, "fetch_pixabay_image", fake_fetch_pixabay_image
    )
    monkeypatch.setattr(
        broll_engine.media_asset_library, "_read_records",
        lambda: [{
            "relative_path": "staking.jpg",
            "asset_key": "stakingkey",
            "source_id": "pixabay-image:photo:2448146",
            "provider": "Pixabay",
            "title": "gardening, garden soil, rope, cord, staking",
            "tags": "gardening, garden soil, rope, cord, staking, job, nature",
            "search_query": "staking",
            "creator": "",
        }],
    )
    result = broll_engine.fetch_pixabay_image_reel("staking", 4.0)
    assert result is None, f"黑名單照片仍被做成動態圖片：{result}"
    assert any(
        item.get("event") == "image_rejected"
        and item.get("reason") == "blacklisted_rejected_before"
        for item in broll_engine.get_episode_audit()
    ), "應留下圖片黑名單拒絕紀錄"


# ---------------------------------------------------------------- 無關類別過濾
def test_irrelevant_stock_category_blocked():
    """綠幕／ADVERTISING／黑板類素材：關鍵字過關也要擋。"""
    greenscreen = broll_engine._editor_keyword_decision(
        {"title": "surveillance, control-room, security, operator, monitor",
         "tags": "police, swat, security, greenscreen, crime, government",
         "search_query": "computer security"},
        "computer security",
    )
    assert greenscreen["accepted"] is False
    assert greenscreen["reason"] == "irrelevant_stock_category"
    advertising = broll_engine._editor_keyword_decision(
        {"title": "ADVERTISING MARKET SALES PROMOTION",
         "tags": "hand, chalk, blackboard, writing, marketing, customer, analysis",
         "search_query": "cash flow financial analysis"},
        "cash flow financial analysis",
    )
    assert advertising["accepted"] is False
    assert advertising["reason"] == "irrelevant_stock_category"
    control = broll_engine._editor_keyword_decision(
        {"title": "stock market, finance, trading, investment, laptop, chart",
         "tags": "stock market, finance, trading, investment, laptop, chart",
         "search_query": "financial market chart analysis"},
        "financial market chart analysis",
    )
    assert control["accepted"] is True, f"正常金融素材被誤擋：{control}"


def test_local_only_image_reel_uses_library_only(isolated_episode, monkeypatch):
    """本地優先模式下圖片備援只讀本地庫，絕不呼叫對外圖片搜尋。"""
    monkeypatch.setenv("BROLL_LOCAL_ONLY", "1")
    photo = isolated_episode / "bitcoin.jpg"
    _make_test_image(photo)
    record = {
        "asset_key": "imgkey3024280",
        "path": str(photo),
        "title": "bitcoin, crypto, virtual, money",
        "tags": "bitcoin, crypto, virtual, money, electronic, currency",
        "search_query": "bitcoin coin",
        "keywords": "bitcoin, crypto",
        "creator": "test",
        "provider": "Pixabay",
        "source_id": "pixabay-image:photo:3024280",
        "media_type": "image",
        "orientation": "horizontal",
    }
    monkeypatch.setattr(
        broll_engine.media_asset_library, "pick_assets",
        lambda *a, **k: [dict(record)],
    )
    monkeypatch.setattr(
        broll_engine.media_asset_library, "fetch_pixabay_image",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("本地優先模式不得呼叫對外圖片搜尋")),
    )
    result = broll_engine.fetch_pixabay_image_reel("bitcoin coin", 4.0)
    assert result is not None and os.path.isfile(result), "本地圖片應做成動態圖片"
    assert any(
        item.get("event") == "image_selected"
        for item in broll_engine.get_episode_audit()
    )


# ---------------------------------------------------------------- 政策層／解析層／報告層
def test_policy_image_fallback_skipped_under_local_only(isolated_episode, monkeypatch):
    """政策層：本地優先時，沒有內建圖片備援的引擎也不得再對外補抓圖片。

    注意：舊程式會呼叫 fallback，但把例外吞掉後仍回 None——所以這裡
    用計次型 tripwire（記下呼叫、回 None）而非拋錯型，否則舊程式也會通過。
    """
    monkeypatch.setenv("BROLL_LOCAL_ONLY", "1")
    calls = []
    engine = SimpleNamespace(
        IMAGE_FALLBACK_IN_REEL=False,
        fetch_pixabay_broll_reel=lambda *a, **k: None,
        fetch_pixabay_image_reel=lambda *a, **k: calls.append(1) or None,
        broll_local_only_enabled=broll_engine.broll_local_only_enabled,
    )
    assert fetch_broll_reel(engine, "bitcoin etf trading", 8.0, "horizontal") is None
    assert calls == [], "本地優先模式下政策層仍呼叫圖片備援"


def test_production_core_resolve_blocks_blacklisted_asset(isolated_episode, monkeypatch, tmp_path):
    """解析層防禦縱深：引擎漏放的黑名單素材，resolve_scene_asset 再攔一次。"""
    from unittest.mock import Mock

    reel = tmp_path / "reel.mp4"
    _make_test_video(reel, duration=8)
    blacklisted_row = {
        "asset_id": "99048",
        "source_url": "https://pixabay.com/videos/id-99048/",
        "local_file": "horizontal_99048.mp4",
    }
    engine = SimpleNamespace(
        get_episode_manifest=Mock(side_effect=[[], [dict(blacklisted_row)]]),
        is_broll_rejected=broll_engine.is_broll_rejected,
    )
    monkeypatch.setattr(
        "media.production_core.fetch_broll_reel", lambda *a, **k: str(reel)
    )
    core = ProductionCore("daily", broll_engine=engine)
    assert core.resolve_scene_asset("computer security", 8.0, "horizontal") is None

    clean_row = {
        "asset_id": "308077",
        "source_url": "https://pixabay.com/videos/id-308077/",
        "local_file": "horizontal_308077.mp4",
    }
    engine2 = SimpleNamespace(
        get_episode_manifest=Mock(side_effect=[[], [dict(clean_row)]]),
        is_broll_rejected=broll_engine.is_broll_rejected,
    )
    core2 = ProductionCore("daily", broll_engine=engine2)
    assert core2.resolve_scene_asset("financial market chart", 8.0, "horizontal") == str(reel)


def test_report_compliance_block(isolated_episode, monkeypatch):
    """報告頂層直接寫出渲染期搜尋合規結論，不必逐列翻稽核檔。"""
    monkeypatch.setenv("BROLL_LOCAL_ONLY", "1")
    engine = SimpleNamespace(
        broll_local_only_enabled=broll_engine.broll_local_only_enabled,
    )
    audit = [
        {"event": "search", "provider": "Pixabay", "query": "bitcoin",
         "request_source": "network"},
        {"event": "search_skipped", "provider": "Pixabay", "query": "bitcoin",
         "reason": "local_only_mode"},
        {"event": "candidate_skipped", "provider": "Pixabay", "query": "bitcoin",
         "reason": "blacklisted_rejected_before"},
        # 快取場景帶回的歷史搜尋不算本輪。
        {"event": "search", "provider": "Pixabay", "query": "old",
         "request_source": "network", "restored_from_cache": True},
    ]
    report = build_broll_report(
        engine, "daily", source_assets=[], search_audit=audit,
        search_audit_summary={}, stats={},
    )
    compliance = report["render_search_compliance"]
    assert compliance["local_only_mode"] is True
    assert compliance["network_video_searches"] == 1
    assert compliance["network_video_search_queries"] == ["bitcoin"]
    assert compliance["blacklisted_skips"] == 1
    assert compliance["compliant"] is False, "本地優先＋本輪對外搜尋應判不合規"

    clean = build_broll_report(
        engine, "daily", source_assets=[],
        search_audit=[{"event": "search_skipped", "reason": "local_only_mode"}],
        search_audit_summary={}, stats={},
    )
    assert clean["render_search_compliance"]["network_video_searches"] == 0
    assert clean["render_search_compliance"]["compliant"] is True
