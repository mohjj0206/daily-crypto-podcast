"""雙字幕回歸測試（Mo 2026-12-15）。

成片畫面已有燒錄字幕，內嵌 mov_text 軌若預設顯示，播放器會疊出
第二層一模一樣字幕。mux／章節 remux 後字幕軌必須非預設，且軌
本身保留、抽得出來。
"""

import os
import shutil
import subprocess

import pytest

from media.audio import (
    disable_embedded_subtitle_default,
    embed_chapters_into_mp4,
    embedded_subtitle_is_default,
    extract_embedded_subtitle_events,
    has_embedded_subtitle_track,
    mux_subtitle_track,
)

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="需要 ffmpeg/ffprobe",
)


def _make_video(path):
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=black:s=320x180:d=3:r=30",
            "-f", "lavfi", "-i", "sine=frequency=440:d=3",
            "-c:v", "libx264", "-c:a", "aac", "-shortest", str(path),
        ],
        check=True, capture_output=True, text=True, timeout=120,
    )


def _make_srt(path):
    path.write_text(
        "1\n00:00:00,500 --> 00:00:02,500\n測試字幕\n", encoding="utf-8"
    )


def test_muxed_subtitle_track_is_not_default(tmp_path):
    video = tmp_path / "in.mp4"
    srt = tmp_path / "subs.srt"
    out = tmp_path / "out.mp4"
    _make_video(video)
    _make_srt(srt)
    result = mux_subtitle_track(str(video), str(srt), str(out))
    assert result["status"] == "ok"
    assert has_embedded_subtitle_track(str(out))
    assert not embedded_subtitle_is_default(str(out))
    events = extract_embedded_subtitle_events(str(out))
    assert events and abs(events[0]["start_seconds"] - 0.5) < 0.1


def test_chapter_remux_keeps_subtitle_not_default(tmp_path):
    video = tmp_path / "in.mp4"
    srt = tmp_path / "subs.srt"
    out = tmp_path / "out.mp4"
    _make_video(video)
    _make_srt(srt)
    assert mux_subtitle_track(str(video), str(srt), str(out))["status"] == "ok"
    # 章節 remux（-map 0 -c copy）原本會把字幕軌 enabled 旗標重新打開。
    result = embed_chapters_into_mp4(str(out), [(0.0, "開場"), (1.5, "重點")])
    assert result["status"] == "ok"
    assert has_embedded_subtitle_track(str(out))
    assert not embedded_subtitle_is_default(str(out))


def test_disable_is_idempotent_and_safe_on_missing(tmp_path):
    assert disable_embedded_subtitle_default(str(tmp_path / "nope.mp4")) == 0
    video = tmp_path / "plain.mp4"
    _make_video(video)
    assert disable_embedded_subtitle_default(str(video)) == 0
    assert not embedded_subtitle_is_default(str(video))
    assert os.path.isfile(video)
