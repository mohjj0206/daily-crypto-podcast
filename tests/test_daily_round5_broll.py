"""Daily 修正第五輪（2026-12-13）項目 11：素材相關性——被拒素材照樣上片。

對照 run 49108840641 的 VERDICT（5/14）項目 11 與根因第 5 點：
- 相關性 7/12 通過、5 拒（上輪 8/11、3 拒）；seg1 0.2052、seg5 0.211、
  seg11 0.200、seg13 0.2115、seg15 0.2077；ETF（seg11／13）與 Ledger
  （seg15）再度被拒。
- 被拒素材照樣上片：7 個低於 0.22 門檻的資產（28.0s）在成片時間軸內；
  其中 3 個與上輪被拒資產完全相同（同 key、同分數：14747d8f 0.1744、
  4cc5edaf 0.1391、eb5c20d2 0.1728）——黑名單已存在但未覆蓋這 3 個。
- Gate 用兩套門檻：0.214 被拒、0.2061 卻通過（0.22／0.205 兩套；
  後者是舊門檻留下的 persisted screening）。
- 新無關 B-roll：558s 柏油路面（4cc5edaf 的 concrete 幣堆動畫）；
  仍在：黑背心女子（14747d8f）、女子臉部特寫（c0c5e20d）。

每一項都測真正的呼叫路徑（resolve_scene_asset／fetch_broll_reel／
fetch_pixabay_broll_reel／fetch_pixabay_image_reel／fetch_pixabay_image），
不只測 helper。舊程式上失敗、新程式上通過（stash 對照，見回報）。

執行：PYTHONPATH=. /home/hatch/.venv-test/bin/pytest tests/test_daily_round5_broll.py -q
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
import media_asset_library  # noqa: E402
from media.broll_policy import fetch_broll_reel  # noqa: E402
from media.broll_query import score_editor_keyword_match, score_metadata_relevance  # noqa: E402
from media.broll_reporting import build_broll_report  # noqa: E402
from media.broll_visual_relevance import normalise_visual_evidence  # noqa: E402
from media.production_core import ProductionCore  # noqa: E402

ACCEPTED_CLIP = {
    "available": True, "accepted": True, "score": 0.28,
    "frame_scores": [0.27, 0.29, 0.28], "reason": "visual_match",
    "model": "test",
}

# run 49093969374＋49108840641 兩輪 manifest 中 visual_relevance
# accepted=false 的已選資產（key、門檻下分數、備註）。
HISTORICAL_REJECTED_KEYS = {
    # 兩輪皆被拒、第二輪原分數重選。
    "14747d8f2a7127d13daaadc22e65cd53": "0.1744 黑背心女子交易桌（F&G 段）",
    "4cc5edaf03a0cddbe1f6fe41a40c1e86": "0.1391 558s 柏油／concrete 幣堆",
    "eb5c20d2b27469e3458731eb9a4fbe12": "0.1728 伺服器線材／網路交換器",
    # 本輪新增。
    "1225e0afb8766c3b3ad5941c2719c280": "0.214 財經通用畫面",
    "0192c9997e1a44488aba9bf10f842e7f": "0.2135 交易員男子",
    "e3b806d237d1b4fc337b619d93a658ae": "0.1933 辦公室／電腦桌",
    "7dd81112c9fa7e05e79811e5ad7e837a": "0.2045 打字／鍵盤",
    # 上輪新增。
    "0d4a74c329669433d8ae35de0ab0dc23": "0.2171 學術／腦力激盪",
    "cb00164e7e50297dad0dd067f4ef556a": "0.1872 satoshi nakamoto",
}

# 舊門檻 0.205 下被接受、統一門檻 0.22 下應被拒、且已上片的資產。
STALE_ACCEPTED_KEYS = {
    "e70c77d03f74cf4956285afe0934985e": "0.2061 辦公室交易桌",
    "47fedb0a06c53d37f41897c4b4338fa1": "0.2085 辦公室交易桌",
    "eea0d3df860c73df4a72a2e39f203b90": "0.21 辦公室交易桌",
    "c0c5e20d255dadeedf2149d1db745cfa": "0.2147 女子臉部大特寫",
}


def _make_test_video(path, duration=8):
    cmd = ["ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c=0x090d16:s=320x180:d={duration}",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(cmd, check=True, capture_output=True, text=True)


def _make_test_image(path):
    cmd = ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=0x2a4a6a:s=320x180:d=1",
           "-frames:v", "1", str(path)]
    subprocess.run(cmd, check=True, capture_output=True, text=True)


def _library_clip(path, *, key, title, tags, query, source_id=""):
    return {
        "asset_key": key,
        "path": str(path),
        "title": title,
        "tags": tags,
        "search_query": query,
        "keywords": query,
        "creator": "test",
        "provider": "Pixabay",
        "source_id": source_id or f"pixabay:{key[:6]}:horizontal",
        "source_url": "https://pixabay.com/videos/id-308077/",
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
        lambda queries, **k: {},
    )
    monkeypatch.setattr(broll_engine.media_asset_library, "pick_assets", lambda *a, **k: [])
    monkeypatch.setattr(
        broll_engine.media_asset_library, "register_asset_file", lambda *a, **k: None
    )
    monkeypatch.setattr(broll_engine.media_asset_library, "mark_asset_used", lambda *a, **k: None)
    monkeypatch.setattr(
        broll_engine.media_asset_library, "set_visual_screening", lambda *a, **k: None
    )
    monkeypatch.setattr(
        broll_engine.media_asset_library, "get_visual_screening", lambda *a, **k: None
    )
    return tmp_path


@pytest.fixture
def network_tripwire(monkeypatch):
    def fake_urlopen(*args, **kwargs):
        raise urllib.error.URLError("test network is disabled")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    return fake_urlopen


# ---------------------------------------------------------------- 黑名單補齊
def test_all_historical_rejected_keys_are_blacklisted(isolated_episode):
    """本輪＋上輪所有被拒資產（含舊門檻下誤放的）都要在 code 種子裡。

    舊程式：14747d8f／4cc5edaf／eb5c20d2 等 3 個前輪被拒資產不在黑名單，
    本輪原分數重選；0.2061 等舊門檻 accepted 也未被擋。
    """
    for key, note in {**HISTORICAL_REJECTED_KEYS, **STALE_ACCEPTED_KEYS}.items():
        assert broll_engine.is_broll_rejected(key), f"{key}（{note}）未進黑名單"
        assert broll_engine.is_broll_rejected(f"library:{key}"), f"library:{key} 未被認出"
    # Pixabay ID 身分也要認（同一支影片的另一種身分）。
    assert broll_engine.is_broll_rejected("2988")
    assert broll_engine.is_broll_rejected("pixabay:2988:horizontal")
    assert broll_engine.is_broll_rejected("349086")
    assert broll_engine.is_broll_rejected("pixabay:349086:horizontal")
    # 舊種子仍在。
    for old in ("db39a36d46e622e0bb54fb35cffe444b", "d9f2b7d46d6ee0cf4233bf98c74df1f9",
                "e81826e87256db2792fe5e0a5f86f89d"):
        assert broll_engine.is_broll_rejected(old), f"舊種子 {old} 遺失"
    # 對照：正常素材不應被誤擋。
    assert not broll_engine.is_broll_rejected("goodkey308077")
    assert not broll_engine.is_broll_rejected("pixabay:308077:horizontal")


def test_blacklist_seeds_live_in_shared_constants():
    """種子只有一份來源（media/broll_constants），broll_engine 只是別名。"""
    from media.broll_constants import BROLL_REJECTED_SEEDS

    assert broll_engine.BROLL_REJECTED_SEEDS is BROLL_REJECTED_SEEDS
    for key in {**HISTORICAL_REJECTED_KEYS, **STALE_ACCEPTED_KEYS}:
        assert key in BROLL_REJECTED_SEEDS


# ---------------------------------------------------------------- 統一門檻
def test_stale_threshold_evidence_is_rejudged_to_single_gate():
    """舊門檻 0.205 留下的 persisted 證據，要以 0.22 重判。

    0.2061 在舊門檻下 accepted=true；統一門檻下必須是 rejected，
    且 threshold／frame_threshold／matching_frames 都要改寫為當下值。
    """
    stale = {
        "available": True, "accepted": True, "score": 0.2061,
        "frame_scores": [0.2129, 0.2082, 0.1972], "matching_frames": 3,
        "threshold": 0.205, "frame_threshold": 0.18,
        "reason": "visual_match", "model": "open_clip:ViT-B-32:laion2b_s34b_b79k",
    }
    checked = normalise_visual_evidence(stale)
    assert checked["accepted"] is False
    assert checked["threshold"] == 0.22
    assert checked["frame_threshold"] == 0.20
    assert checked["matching_frames"] == 2  # 0.1972 在 0.20 門檻下不算
    assert checked["reason"] == "visual_similarity_below_threshold"
    # 0.214 被拒、0.2061 卻通過的矛盾消失：兩者都拒。
    assert normalise_visual_evidence({
        "available": True, "accepted": False, "score": 0.214,
        "frame_scores": [0.21, 0.22, 0.21], "threshold": 0.22,
        "frame_threshold": 0.2, "reason": "visual_similarity_below_threshold",
    })["accepted"] is False
    # 過門檻的仍通過；無證據 fail closed。
    assert normalise_visual_evidence({
        "available": True, "accepted": True, "score": 0.28,
        "frame_scores": [0.27, 0.29, 0.28], "threshold": 0.22,
        "frame_threshold": 0.2, "reason": "visual_match",
    })["accepted"] is True
    assert normalise_visual_evidence(
        {"available": False, "accepted": False, "score": 0.0,
         "reason": "visual_model_dependency_missing"})["accepted"] is False
    assert normalise_visual_evidence(None)["accepted"] is False


def test_editor_decision_rejects_stale_accepted_evidence():
    """_editor_keyword_decision 不再信任舊 accepted 旗標。"""
    fields = {"title": "business, office, contemporary, computer, work, desk",
              "tags": "business, office, contemporary, computer, work, desk",
              "search_query": "trading desk monitors"}
    stale = {"available": True, "accepted": True, "score": 0.2061,
             "frame_scores": [0.2129, 0.2082, 0.1972], "threshold": 0.205,
             "frame_threshold": 0.18, "reason": "visual_match"}
    decision = broll_engine._editor_keyword_decision(
        fields, "trading desk monitors", stale)
    assert decision["accepted"] is False
    assert decision["reason"] == "visual_similarity_below_threshold"


# ---------------------------------------------------------------- gate 拒絕＝排除
def _rejected_clip(tmp_path, key, query, title, tags):
    clip = tmp_path / f"{key[:8]}.mp4"
    _make_test_video(clip, duration=8)
    return _library_clip(clip, key=key, title=title, tags=tags, query=query)


def test_gate_rejected_clip_excluded_from_single_clip_path(isolated_episode, monkeypatch):
    """單支路徑：0.1744（14747d8f 同分）的素材不得入選、不進 manifest。

    舊程式：關鍵字過關＋CLIP 0.1744 只被「否決 0.10」放行，照樣選上。
    """
    record = _rejected_clip(
        isolated_episode, "14747d8f2a7127d13daaadc22e65cd53",
        "market sentiment analytics",
        "ipad, imac, tablet, desktop, iphone, monitor, computer, display",
        "ipad, imac, tablet, desktop, iphone, monitor, computer, display",
    )
    monkeypatch.setattr(
        broll_engine.media_asset_library, "find_assets_many",
        lambda queries, **k: {str(q): [dict(record)] for q in (queries or [])},
    )
    monkeypatch.setattr(broll_engine, "score_video_relevance", lambda *a, **k: {
        "available": True, "accepted": False, "score": 0.1744,
        "frame_scores": [0.17, 0.18, 0.17], "threshold": 0.22,
        "frame_threshold": 0.2, "reason": "visual_similarity_below_threshold",
        "model": "test",
    })
    monkeypatch.setattr(broll_engine, "_api_key", lambda: "")
    result = broll_engine.fetch_pixabay_broll(
        "market sentiment analytics", cache_dir=str(isolated_episode / "cache")
    )
    assert result is None
    assert broll_engine.get_episode_manifest() == []


def test_gate_rejected_clip_excluded_from_reel(isolated_episode, monkeypatch):
    """reel 路徑（Daily 實際走的）：被拒素材不得進串接、不進 manifest。"""
    monkeypatch.setenv("BROLL_LOCAL_ONLY", "1")
    record = _rejected_clip(
        isolated_episode, "4cc5edaf03a0cddbe1f6fe41a40c1e86",
        "decentralized finance liquidity pool",
        "Ethereum, cryptocurrency, digital currency, coin, token, blockchain, "
        "virtual money, finance, investment, decentralized, silver, metallic, "
        "spinning, falling, coin pile, concrete, 3D animation, close-up",
        "Ethereum, cryptocurrency, coin, token, blockchain, concrete",
    )
    monkeypatch.setattr(
        broll_engine.media_asset_library, "find_assets_many",
        lambda queries, **k: {str(q): [dict(record)] for q in (queries or [])},
    )
    monkeypatch.setattr(broll_engine, "score_video_relevance", lambda *a, **k: {
        "available": True, "accepted": False, "score": 0.1391,
        "frame_scores": [0.13, 0.14, 0.15], "threshold": 0.22,
        "frame_threshold": 0.2, "reason": "visual_similarity_below_threshold",
        "model": "test",
    })
    result = broll_engine.fetch_pixabay_broll_reel(
        "decentralized finance liquidity pool", 8.0,
        cache_dir=str(isolated_episode / "cache"),
        clip_seconds=4.0, max_clips=2,
    )
    assert result is None, f"被拒素材仍被串接出片：{result}"
    assert broll_engine.get_episode_manifest() == []


def test_stale_accepted_clip_excluded_from_reel(isolated_episode, monkeypatch):
    """reel 路徑：persisted 的舊門檻 accepted（0.2061）不得再被選上。"""
    monkeypatch.setenv("BROLL_LOCAL_ONLY", "1")
    record = _rejected_clip(
        isolated_episode, "e70c77d03f74cf4956285afe0934985e",
        "trading desk monitors",
        "business, office, contemporary, computer, work, desk, table",
        "business, office, contemporary, computer, work, desk, table",
    )
    monkeypatch.setattr(
        broll_engine.media_asset_library, "find_assets_many",
        lambda queries, **k: {str(q): [dict(record)] for q in (queries or [])},
    )
    stale = {"available": True, "accepted": True, "score": 0.2061,
             "frame_scores": [0.2129, 0.2082, 0.1972], "threshold": 0.205,
             "frame_threshold": 0.18, "reason": "visual_match",
             "model": "open_clip:ViT-B-32:laion2b_s34b_b79k"}
    monkeypatch.setattr(
        broll_engine.media_asset_library, "get_visual_screening",
        lambda *a, **k: dict(stale),
    )
    monkeypatch.setattr(
        broll_engine, "score_video_relevance",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("舊 accepted 不該重算分數")),
    )
    result = broll_engine.fetch_pixabay_broll_reel(
        "trading desk monitors", 8.0,
        cache_dir=str(isolated_episode / "cache"),
        clip_seconds=4.0, max_clips=2,
    )
    assert result is None, f"舊門檻 accepted 素材仍被選上：{result}"
    assert broll_engine.get_episode_manifest() == []


def test_good_clip_still_selected_by_reel(isolated_episode, monkeypatch):
    """對照：0.28 分的正常素材仍能出片（門檻不是一刀切掉所有 B-roll）。"""
    monkeypatch.setenv("BROLL_LOCAL_ONLY", "1")
    clip = isolated_episode / "good.mp4"
    _make_test_video(clip, duration=8)
    record = _library_clip(
        clip, key="goodkey308077",
        title="stock market, finance, trading, investment, laptop, chart",
        tags="stock market, finance, trading, investment, laptop, chart",
        query="financial market chart",
    )
    monkeypatch.setattr(
        broll_engine.media_asset_library, "find_assets_many",
        lambda queries, **k: {str(q): [dict(record)] for q in (queries or [])},
    )
    result = broll_engine.fetch_pixabay_broll_reel(
        "financial market chart", 8.0,
        cache_dir=str(isolated_episode / "cache"),
        clip_seconds=4.0, max_clips=2,
    )
    assert result is not None and os.path.isfile(result)
    assert len(broll_engine.get_episode_manifest()) >= 1


# ---------------------------------------------------------------- 圖片路徑
def test_blacklisted_image_excluded_from_library_image(isolated_episode, monkeypatch, network_tripwire):
    """圖片直接入口（Special Topic／topic-art 路徑）：黑名單照片不得回傳。"""
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
    photo = isolated_episode / "staking.jpg"
    _make_test_image(photo)
    record = {
        "asset_key": "stakingkey",
        "path": str(photo),
        "title": "gardening, garden soil, rope, cord, staking",
        "tags": "gardening, garden soil, rope, cord, staking, job, nature",
        "search_query": "staking",
        "creator": "",
        "provider": "Pixabay",
        "source_id": "pixabay-image:photo:2448146",
        "media_type": "image",
        "orientation": "horizontal",
    }
    monkeypatch.setattr(
        media_asset_library, "pick_assets", lambda *a, **k: [dict(record)]
    )
    calls = {"n": 0}

    def counting_score(*args, **kwargs):
        calls["n"] += 1
        return dict(ACCEPTED_CLIP)

    monkeypatch.setattr(
        "media.broll_visual_relevance.score_image_relevance", counting_score
    )
    assert media_asset_library.fetch_pixabay_image("staking", orientation="horizontal") is None
    assert calls["n"] == 0, "黑名單圖片不該走到 CLIP 驗證"


def test_weak_image_rejected_by_unified_gate(isolated_episode, monkeypatch):
    """圖片路徑：0.15 分圖片過去只被 0.10 否決放行，現在 0.22 門檻要擋。"""
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
    photo = isolated_episode / "weak.jpg"
    _make_test_image(photo)
    record = {
        "asset_key": "weakimgkey",
        "path": str(photo),
        "title": "bitcoin, crypto, virtual, money",
        "tags": "bitcoin, crypto, virtual, money, electronic, currency",
        "search_query": "bitcoin coin",
        "creator": "test",
        "provider": "Pixabay",
        "source_id": "pixabay-image:photo:3024280",
        "media_type": "image",
        "orientation": "horizontal",
    }
    monkeypatch.setattr(
        media_asset_library, "pick_assets", lambda *a, **k: [dict(record)]
    )
    monkeypatch.setattr(
        "media.broll_visual_relevance.score_image_relevance",
        lambda *a, **k: {
            "available": True, "accepted": False, "score": 0.15,
            "threshold": 0.22, "reason": "visual_similarity_below_threshold",
        },
    )
    assert media_asset_library.fetch_pixabay_image("bitcoin coin", orientation="horizontal") is None


# ---------------------------------------------------------------- 解析層／快取重用
def test_resolve_blocks_visual_rejected_row(isolated_episode, monkeypatch, tmp_path):
    """解析層防禦縱深：引擎漏放的視覺未過素材，resolve 再攔一次。"""
    from unittest.mock import Mock

    reel = tmp_path / "reel.mp4"
    _make_test_video(reel, duration=8)
    rejected_row = {
        "asset_id": "library:14747d8f2a7127d13daaadc22e65cd53",
        "asset_key": "14747d8f2a7127d13daaadc22e65cd53",
        "source_url": "",
        "local_file": "14747d8f.mp4",
        "visual_relevance": {
            "available": True, "accepted": False, "score": 0.1744,
            "threshold": 0.22, "frame_threshold": 0.2,
            "reason": "visual_similarity_below_threshold",
        },
    }
    engine = SimpleNamespace(
        get_episode_manifest=Mock(side_effect=[[], [dict(rejected_row)]]),
        is_broll_rejected=broll_engine.is_broll_rejected,
    )
    monkeypatch.setattr(
        "media.production_core.fetch_broll_reel", lambda *a, **k: str(reel)
    )
    core = ProductionCore("daily", broll_engine=engine)
    assert core.resolve_scene_asset("market sentiment analytics", 8.0, "horizontal") is None

    stale_row = {
        "asset_id": "library:e70c77d03f74cf4956285afe0934985e",
        "asset_key": "e70c77d03f74cf4956285afe0934985e",
        "source_url": "",
        "local_file": "e70c77d0.mp4",
        "visual_relevance": {
            "available": True, "accepted": True, "score": 0.2061,
            "threshold": 0.205, "frame_threshold": 0.18, "reason": "visual_match",
        },
    }
    engine_stale = SimpleNamespace(
        get_episode_manifest=Mock(side_effect=[[], [dict(stale_row)]]),
        is_broll_rejected=broll_engine.is_broll_rejected,
    )
    core_stale = ProductionCore("daily", broll_engine=engine_stale)
    assert core_stale.resolve_scene_asset("trading desk monitors", 8.0, "horizontal") is None

    clean_row = {
        "asset_id": "library:goodkey308077",
        "asset_key": "goodkey308077",
        "source_url": "",
        "local_file": "good.mp4",
        "visual_relevance": {
            "available": True, "accepted": True, "score": 0.28,
            "frame_scores": [0.27, 0.29, 0.28], "threshold": 0.22,
            "frame_threshold": 0.2, "reason": "visual_match",
        },
    }
    engine_clean = SimpleNamespace(
        get_episode_manifest=Mock(side_effect=[[], [dict(clean_row)]]),
        is_broll_rejected=broll_engine.is_broll_rejected,
    )
    core_clean = ProductionCore("daily", broll_engine=engine_clean)
    assert core_clean.resolve_scene_asset("financial market chart", 8.0, "horizontal") == str(reel)


def test_cached_broll_record_with_rejected_asset_is_blocked(isolated_episode):
    """快取場景重用守衛：broll_record 含已拒素材時必須放棄快取。"""
    core = ProductionCore("daily", broll_engine=broll_engine)
    blocked, reason = core.broll_record_has_blocked_asset({
        "source_assets": [{
            "asset_id": "library:4cc5edaf03a0cddbe1f6fe41a40c1e86",
            "library_asset_key": "4cc5edaf03a0cddbe1f6fe41a40c1e86",
            "visual_relevance": {"available": True, "accepted": False, "score": 0.1391,
                                 "threshold": 0.22, "frame_threshold": 0.2,
                                 "reason": "visual_similarity_below_threshold"},
        }],
    })
    assert blocked is True
    assert "4cc5edaf" in reason
    # 舊門檻 accepted 的快取列也要擋（0.2061）。
    blocked, _ = core.broll_record_has_blocked_asset({
        "source_assets": [{
            "asset_id": "library:e70c77d03f74cf4956285afe0934985e",
            "library_asset_key": "e70c77d03f74cf4956285afe0934985e",
            "visual_relevance": {"available": True, "accepted": True, "score": 0.2061,
                                 "threshold": 0.205, "frame_threshold": 0.18,
                                 "reason": "visual_match"},
        }],
    })
    assert blocked is True
    # 乾淨紀錄放行；無分數的圖片列（來源處已把關）不在此檢查。
    blocked, _ = core.broll_record_has_blocked_asset({
        "source_assets": [
            {"asset_id": "library:goodkey308077",
             "library_asset_key": "goodkey308077",
             "visual_relevance": {"available": True, "accepted": True, "score": 0.28,
                                  "frame_scores": [0.27, 0.29, 0.28], "threshold": 0.22,
                                  "frame_threshold": 0.2, "reason": "visual_match"}},
            {"asset_id": "pixabay-image:photo:3024280", "asset_type": "image",
             "visual_relevance": {"accepted": True, "method": "OpenCLIP image screening"}},
        ],
    })
    assert blocked is False


# ---------------------------------------------------------------- ETF／Ledger 備料需求
def test_topic_prep_gap_skips_generic_fallbacks(isolated_episode, monkeypatch):
    """ETF 主題不補通用備援查詢（否則又拉回無關 B-roll 充數）。"""
    monkeypatch.setenv("BROLL_LOCAL_ONLY", "1")
    result = broll_engine.fetch_pixabay_broll_reel(
        "bitcoin etf trading", 8.0,
        cache_dir=str(isolated_episode / "cache"),
        clip_seconds=4.0, max_clips=2,
    )
    assert result is None
    audit = broll_engine.get_episode_audit()
    plan = next(item for item in audit if item.get("event") == "search_plan")
    assert "investment portfolio analysis" not in plan["queries"]
    assert "financial advisor portfolio meeting" not in plan["queries"]
    assert any(
        item.get("event") == "topic_prep_gap_no_generic_fallback"
        for item in audit
    ), "備料缺口主題應留下不補通用備援的稽核紀錄"


def test_topic_prep_needs_lists_etf_and_ledger(isolated_episode):
    """備料需求報告：ETF／Ledger 列出；有入選的查詢不列。"""
    audit = [
        {"event": "library_visual_screen", "query": "bitcoin etf trading",
         "visual_relevance": {"available": True, "accepted": False, "score": 0.20,
                              "threshold": 0.22, "frame_threshold": 0.2,
                              "reason": "visual_similarity_below_threshold"}},
        {"event": "library_visual_screen", "query": "cybersecurity breach",
         "visual_relevance": {"available": True, "accepted": False, "score": 0.2077,
                              "threshold": 0.22, "frame_threshold": 0.2,
                              "reason": "visual_similarity_below_threshold"}},
        {"event": "library_visual_screen", "query": "financial market chart",
         "visual_relevance": {"available": True, "accepted": True, "score": 0.28,
                              "threshold": 0.22, "frame_threshold": 0.2,
                              "reason": "visual_match"}},
        {"event": "selected", "query": "financial market chart",
         "visual_relevance": {"available": True, "accepted": True, "score": 0.28}},
    ]
    needs = broll_engine.topic_prep_needs(audit, [])
    topics = {row["topic"] for row in needs}
    assert "ETF 資金流" in topics
    assert "Ledger／硬體錢包資安" in topics
    assert all(row["needs_manual_prep"] for row in needs)
    assert "financial market chart" not in topics
    summary = broll_engine.get_episode_audit_summary(audit=audit, manifest=[])
    assert {row["topic"] for row in summary["topic_prep_needs"]} == topics
    # 報告頂層也寫出備料需求。
    engine = SimpleNamespace(
        broll_local_only_enabled=broll_engine.broll_local_only_enabled,
    )
    report = build_broll_report(
        engine, "daily", source_assets=[], search_audit=audit,
        search_audit_summary={}, stats={},
    )
    assert {
        row["topic"] for row in report["render_search_compliance"]["topic_prep_needs"]
    } == topics


def test_summary_rejudges_stale_passes_as_rejected():
    """摘要計數也要用統一門檻：舊 0.205 accepted 不得算通過。"""
    events = [
        {"event": "library_visual_screen",
         "visual_relevance": {"available": True, "accepted": True, "score": 0.2061,
                              "threshold": 0.205, "frame_threshold": 0.18,
                              "reason": "visual_match"}},
        {"event": "library_visual_screen",
         "visual_relevance": {"available": True, "accepted": True, "score": 0.28,
                              "threshold": 0.22, "frame_threshold": 0.2,
                              "reason": "visual_match"}},
    ]
    with patch.object(broll_engine, "_episode_audit", events):
        summary = broll_engine.get_episode_audit_summary()
    assert summary["visual_accepted"] == 1
    assert summary["visual_rejected"] == 1


# ---------------------------------------------------------------- broll_query 片語匹配
def test_hardware_wallet_query_rejects_computer_hardware_clips():
    """「hardware wallet close up」不得再配 CPU／主機板／鍵盤片段。

    舊程式：editor 關鍵字 "close"+"hardware" 各 +1 湊滿 2 分，
    metadata 又以 "hardware"→mining 概念匹配；三支（32443／1048／47219）
    都被選上，CLIP 其中兩支甚至過了 0.22。
    """
    clips = [
        {"title": "CPU, processor, CPU socket, motherboard, computer hardware, installation, hand, protective glove, close-up, electronics,",
         "tags": "CPU, processor, motherboard, computer hardware, close-up"},
        {"title": "computer keyboard, keyboard, key, keycap, computer, input device, computer hardware, close-up, macro, shallow depth of field",
         "tags": "computer keyboard, keyboard, computer hardware, close-up"},
        {"title": "motherboard, printed-circuit-board, electronics, computer, microchip, processor, semiconductor, capacitor, resistor, computer hardware, close-up",
         "tags": "motherboard, computer hardware, close-up"},
    ]
    for clip in clips:
        keyword = score_editor_keyword_match(clip, ["hardware wallet close up"])
        assert keyword["accepted"] is False, f"誤配：{clip['title'][:40]} 得 {keyword}"
        assert keyword["score"] < 2
        meta = score_metadata_relevance(clip, "hardware wallet close up")
        assert meta["accepted"] is False, f"metadata 誤配：{meta}"
    # 對照：真正的硬體錢包素材仍要過。
    wallet = {"title": "hardware wallet, close up, usb, crypto, ledger device",
              "tags": "hardware wallet, close up, usb, crypto"}
    assert score_editor_keyword_match(wallet, ["hardware wallet close up"])["accepted"] is True
    assert score_metadata_relevance(wallet, "hardware wallet close up")["accepted"] is True
    # 對照：合法的電腦硬體素材，配電腦硬體查詢不受傷。
    for clip in clips:
        assert score_editor_keyword_match(clip, ["computer hardware"])["accepted"] is True
        assert score_metadata_relevance(clip, "computer hardware")["accepted"] is True
    assert score_editor_keyword_match(
        clips[0], ["industrial computer hardware"])["accepted"] is True
