import os
import time

import pytest

from scripts.stale_artifact_gate import (
    StaleArtifactError,
    assert_existing_video_public_fresh,
    assert_public_fresh,
    stamp_fields,
)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for key in ("ARTIFACT_PRODUCED_AT", "MO_APPROVED_STALE_PUBLISH",
                "GITHUB_ACTIONS", "FRESH_RENDER_IN_THIS_RUN"):
        monkeypatch.delenv(key, raising=False)


def test_old_local_file_public_blocked(tmp_path):
    f = tmp_path / "old.mp4"; f.write_bytes(b"x")
    old = time.mktime((2026, 12, 16, 12, 0, 0, 0, 0, -1))
    os.utime(f, (old, old))
    with pytest.raises(StaleArtifactError):
        assert_public_fresh(str(f), "public")


def test_old_file_unlisted_allowed(tmp_path):
    f = tmp_path / "old.mp4"; f.write_bytes(b"x")
    old = time.mktime((2026, 12, 16, 12, 0, 0, 0, 0, -1))
    os.utime(f, (old, old))
    assert_public_fresh(str(f), "unlisted")


def test_fresh_stamp_passes(tmp_path):
    f = tmp_path / "new.mp4"; f.write_bytes(b"x")
    assert_public_fresh(str(f), "public", produced_at="2026-12-17T10:00:00+08:00")


def test_old_stamp_blocked_even_if_mtime_fresh(tmp_path):
    f = tmp_path / "dl.mp4"; f.write_bytes(b"x")  # 下載刷新 mtime
    with pytest.raises(StaleArtifactError):
        assert_public_fresh(str(f), "public", produced_at="2026-12-16T20:00:00+08:00")


def test_github_no_stamp_blocked(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    f = tmp_path / "dl.mp4"; f.write_bytes(b"x")
    with pytest.raises(StaleArtifactError):
        assert_public_fresh(str(f), "public")


def test_github_same_run_render_passes(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("FRESH_RENDER_IN_THIS_RUN", "1")
    f = tmp_path / "new.mp4"; f.write_bytes(b"x")
    assert_public_fresh(str(f), "public")


def test_mo_override(tmp_path, monkeypatch):
    monkeypatch.setenv("MO_APPROVED_STALE_PUBLISH", "1")
    f = tmp_path / "old.mp4"; f.write_bytes(b"x")
    assert_public_fresh(str(f), "public", produced_at="2026-12-01T00:00:00+08:00")


def test_existing_old_video_public_blocked():
    with pytest.raises(StaleArtifactError):
        assert_existing_video_public_fresh("2026-12-16T06:37:00Z", "public", "GnXFTNeWbKg")
    assert_existing_video_public_fresh("2026-12-16T06:37:00Z", "unlisted", "GnXFTNeWbKg")
    assert_existing_video_public_fresh("2026-12-18T00:00:00Z", "public", "newid")


def test_stamp_fields():
    fields = stamp_fields()
    assert fields["produced_at"] and fields["pipeline_epoch"].startswith("2026-12-17")
