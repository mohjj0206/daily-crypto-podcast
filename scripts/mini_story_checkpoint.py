"""Durable, content-addressed Mini Story scene and TTS checkpoints."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
from pathlib import Path

CHECKPOINT_VERSION = 1
RENDERER_VERSION = "mini-story-scene-v4-qa-gated-cache"
DEFAULT_ROOT = ".mini-story-checkpoint"


def _canonical_hash(value):
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_missing_release_error(result):
    """Return True only when GitHub confirms the topic checkpoint release is absent."""
    message = "\n".join((
        str(getattr(result, "stdout", "") or ""),
        str(getattr(result, "stderr", "") or ""),
    )).strip().lower()
    return any(token in message for token in (
        "release not found",
        "no release found",
        "could not find release",
        "http 404: not found",
    ))


def _is_transient_github_error(result):
    """Recognize temporary transport/service failures without masking real 404/403 errors."""
    message = "\n".join((
        str(getattr(result, "stdout", "") or ""),
        str(getattr(result, "stderr", "") or ""),
    )).strip().lower()
    return any(token in message for token in (
        "connection reset", "connection refused", "connection aborted",
        "temporary failure", "timed out", "timeout", "unexpected eof",
        "remote end closed", "tls handshake", "http 500", "http 502",
        "http 503", "http 504", "bad gateway", "service unavailable",
        "gateway timeout",
    ))


def _renderer_fingerprint(pipeline="mini_story"):
    root = Path(__file__).resolve().parents[1]
    if str(pipeline) == "daily":
        paths = (
            root / "media" / "main_renderer.py",
            root / "media" / "slide_capture.py",
            root / "media" / "slide_motion.py",
            root / "media" / "visual_composition.py",
            root / "media" / "broll_policy.py",
            root / "media" / "broll_query.py",
            root / "broll_engine.py",
            root / "presentation.py",
            root / "media_engine.py",
        )
    else:
        paths = (
            root / "build_minimal_story.py",
            root / "media" / "story_capture.py",
            root / "media" / "story_slides.py",
            root / "media" / "slide_motion.py",
            root / "media" / "visual_composition.py",
            root / "media" / "crypto_visuals.py",
            root / "media" / "slide_capture.py",
            root / "media" / "story_visual_query.py",
            root / "scripts" / "story_pages.py",
            root / "broll_engine.py",
            root / "media_engine.py",
        )
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.name.encode("utf-8"))
        if path.is_file():
            digest.update(path.read_bytes())
    return digest.hexdigest()


def _restore_checkpoint_archive(archive_path, destination_root, story_id):
    """Validate a complete checkpoint batch before atomically applying its files."""
    root = Path(destination_root)
    root.mkdir(parents=True, exist_ok=True)
    for directory in (root / "scenes", root / "tts"):
        if directory.is_symlink():
            raise RuntimeError("Checkpoint destination directory must not be a symlink.")
        directory.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="mini-story-validated-batch-") as staging:
        stage = Path(staging)
        seen = set()
        staged_files = {}
        with tarfile.open(archive_path, "r:gz") as bundle:
            for member in bundle.getmembers():
                name = member.name
                if (
                    not name or name.startswith("/") or "\\" in name
                    or any(part in ("", ".", "..") for part in name.split("/"))
                    or name in seen
                ):
                    raise RuntimeError("Checkpoint archive contains an unsafe or duplicate path.")
                seen.add(name)
                if not member.isfile():
                    raise RuntimeError("Checkpoint archive may contain regular files only.")
                if name == "manifest.json":
                    relative = Path("manifest.json")
                elif re.fullmatch(r"scenes/scene_\d{4}\.mp4", name):
                    relative = Path(name)
                elif re.fullmatch(r"tts/[0-9a-f]{64}\.mp3", name):
                    relative = Path(name)
                else:
                    raise RuntimeError(f"Checkpoint archive contains an unexpected file: {name}")
                source = bundle.extractfile(member)
                if source is None:
                    raise RuntimeError(f"Checkpoint archive member cannot be read: {name}")
                target = stage / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                with source, open(target, "wb") as output:
                    shutil.copyfileobj(source, output)
                if target.stat().st_size != member.size:
                    raise RuntimeError(f"Checkpoint archive member size mismatch: {name}")
                staged_files[name] = target

        manifest_path = staged_files.get("manifest.json")
        if manifest_path is None or manifest_path.stat().st_size <= 0:
            raise RuntimeError("Checkpoint batch does not contain a manifest.")
        with open(manifest_path, "r", encoding="utf-8") as handle:
            manifest = json.load(handle)
        if (
            not isinstance(manifest, dict)
            or manifest.get("story_id") != story_id
            or manifest.get("schema_version") != CHECKPOINT_VERSION
            or not isinstance(manifest.get("scenes"), dict)
        ):
            raise RuntimeError("Checkpoint batch manifest identity or structure is invalid.")

        scenes = manifest["scenes"]
        for scene_number, entry in scenes.items():
            if (
                not isinstance(scene_number, str)
                or not scene_number.isdigit()
                or not isinstance(entry, dict)
            ):
                raise RuntimeError("Checkpoint manifest contains an invalid scene entry.")
            filename = str(entry.get("filename") or "")
            if (
                not re.fullmatch(r"scene_\d{4}\.mp4", filename)
                or filename != f"scene_{int(scene_number):04d}.mp4"
                or not re.fullmatch(r"[0-9a-f]{64}", str(entry.get("scene_key") or ""))
                or not re.fullmatch(r"[0-9a-f]{64}", str(entry.get("sha256") or ""))
                or int(entry.get("size_bytes") or 0) <= 0
            ):
                raise RuntimeError("Checkpoint manifest contains invalid scene metadata.")
            if not isinstance(entry.get("scene_record") or {}, dict) or not isinstance(entry.get("broll_record") or {}, dict):
                raise RuntimeError("Checkpoint manifest contains invalid scene audit metadata.")

        for name, staged_path in staged_files.items():
            if not name.startswith("scenes/"):
                continue
            filename = Path(name).name
            scene_number = str(int(filename[6:10]))
            entry = scenes.get(scene_number)
            if (
                not isinstance(entry, dict)
                or entry.get("filename") != filename
                or entry.get("sha256") != _sha256_file(staged_path)
                or int(entry.get("size_bytes") or 0) != staged_path.stat().st_size
            ):
                raise RuntimeError(f"Checkpoint scene does not match its manifest: {filename}")

        # Apply only after every archive member and manifest reference passed.
        # The manifest is replaced last, so readers never see it pointing at files
        # that this batch has not yet installed.
        for name, staged_path in staged_files.items():
            if name == "manifest.json":
                continue
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(target.name + ".restore.tmp")
            shutil.copy2(staged_path, temporary)
            os.replace(temporary, target)
        manifest_temporary = root / "manifest.json.restore.tmp"
        shutil.copy2(manifest_path, manifest_temporary)
        os.replace(manifest_temporary, root / "manifest.json")
        return manifest


class StoryCheckpoint:
    """Restore/save validated scene MP4s and per-utterance TTS cache across runs."""

    def __init__(self, story, *, enabled=True, root=None, batch_size=3, pipeline="mini_story", identity=None):
        self.pipeline = str(pipeline or "mini_story").strip().lower().replace("-", "_")
        identity = identity if isinstance(identity, dict) else {
            "topic_title": str((story or {}).get("topic_title") or ""),
            "yt_title": str((story or {}).get("yt_title") or ""),
        }
        default_root = DEFAULT_ROOT if self.pipeline == "mini_story" else f".{self.pipeline.replace('_', '-')}-checkpoint"
        root_env = "MINI_STORY_CHECKPOINT_DIR" if self.pipeline == "mini_story" else f"{self.pipeline.upper()}_CHECKPOINT_DIR"
        self.root = Path(root or os.environ.get(root_env, default_root))
        self.scenes_dir = self.root / "scenes"
        self.tts_cache_dir = str(self.root / "tts")
        self.manifest_path = self.root / "manifest.json"
        self.story_id = _canonical_hash(identity)[:20]
        release_prefix = "mini-story-checkpoint" if self.pipeline == "mini_story" else f"{self.pipeline.replace('_', '-')}-checkpoint"
        self.release_tag = release_prefix + "-" + self.story_id
        self.enabled = bool(enabled and os.environ.get("GH_TOKEN") and os.environ.get("GITHUB_REPOSITORY"))
        self.batch_size = max(1, int(batch_size))
        self.pending_scenes = []
        self.restored_scene_count = 0
        self._next_batch = 1
        self._uploaded_tts = {}
        self.manifest = {
            "schema_version": CHECKPOINT_VERSION,
            "story_id": self.story_id,
            "scenes": {},
        }
        self.scenes_dir.mkdir(parents=True, exist_ok=True)
        Path(self.tts_cache_dir).mkdir(parents=True, exist_ok=True)

    def _run_gh(self, args, *, check=True):
        env = dict(os.environ)
        env["GH_TOKEN"] = env.get("GH_TOKEN") or env.get("GITHUB_TOKEN", "")
        return subprocess.run(
            ["gh"] + list(args), check=check, capture_output=True, text=True, env=env
        )

    def _run_gh_with_retry(self, args, *, check=True, attempts=4, base_delay=2.0):
        """Retry transient GitHub transport failures with bounded exponential backoff."""
        result = None
        for attempt in range(1, max(1, int(attempts)) + 1):
            result = self._run_gh(args, check=False)
            if result.returncode == 0:
                return result
            if not _is_transient_github_error(result) or attempt >= attempts:
                break
            delay = float(base_delay) * (2 ** (attempt - 1))
            detail = (result.stderr or result.stdout or "temporary GitHub error").strip()[:240]
            print(
                f"::warning::[Mini Story Checkpoint] GitHub 暫時性錯誤，"
                f"{delay:.0f}s 後重試（{attempt}/{attempts}）：{detail}"
            )
            time.sleep(delay)
        if check:
            raise subprocess.CalledProcessError(
                result.returncode, ["gh"] + list(args),
                output=result.stdout, stderr=result.stderr,
            )
        return result

    def restore(self):
        """Download all checkpoint batches for this story and verify each scene hash."""
        if not self.enabled:
            print("[Mini Story Checkpoint] 未啟用跨次 Release 保存（測試模式或缺少 GH_TOKEN）。")
            return 0
        with tempfile.TemporaryDirectory(prefix="mini-story-restore-") as download_dir:
            result = self._run_gh_with_retry(
                ["release", "download", self.release_tag, "--dir", download_dir],
                check=False,
            )
            if result.returncode:
                if _is_missing_release_error(result):
                    detail = (result.stderr or result.stdout or "").strip()[:300]
                    print(f"[Mini Story Checkpoint] 尚無此主題的檢查點，從頭建立：{detail}")
                    return 0
                detail = (result.stderr or result.stdout or "unknown GitHub CLI error").strip()[:500]
                raise RuntimeError(
                    "Mini Story 無法讀取既有檢查點 Release；為避免誤判成全新製片而重做已完成場景，"
                    f"本次停止續跑。GitHub CLI：{detail}"
                )
            archives = sorted(
                Path(download_dir).glob("checkpoint-batch-*.tar.gz"),
                key=lambda item: item.name,
            )
            for archive in archives:
                match = re.search(r"checkpoint-batch-(\d+)", archive.name)
                if match:
                    self._next_batch = max(self._next_batch, int(match.group(1)) + 1)
                try:
                    _restore_checkpoint_archive(archive, self.root, self.story_id)
                except Exception as error:
                    print(f"::warning::[Mini Story Checkpoint] 忽略未通過完整驗證的批次 {archive.name}：{type(error).__name__}: {error}")
                    continue
            if self.manifest_path.is_file():
                try:
                    with open(self.manifest_path, "r", encoding="utf-8") as handle:
                        restored = json.load(handle)
                    if restored.get("story_id") == self.story_id and restored.get("schema_version") == CHECKPOINT_VERSION:
                        scenes = restored.get("scenes")
                        if not isinstance(scenes, dict):
                            print("::warning::[Mini Story Checkpoint] manifest 的 scenes 結構無效，將重新製作場景。")
                            restored["scenes"] = {}
                        self.manifest = restored
                except Exception as error:
                    print(f"::warning::[Mini Story Checkpoint] manifest 無法讀取，將重新驗收並補製：{type(error).__name__}: {error}")
            scenes = self.manifest.get("scenes")
            if not isinstance(scenes, dict):
                scenes = {}
                self.manifest["scenes"] = scenes
            for scene in scenes.values():
                if not isinstance(scene, dict):
                    continue
                filename = str(scene.get("filename") or "")
                if not filename or Path(filename).name != filename:
                    continue
                path = self.scenes_dir / filename
                if path.is_file() and _sha256_file(path) == scene.get("sha256"):
                    self.restored_scene_count += 1
            self._uploaded_tts = {
                item.name: _sha256_file(item)
                for item in Path(self.tts_cache_dir).glob("*.mp3")
            }
        print(
            f"[Mini Story Checkpoint] 已還原 {self.restored_scene_count} 幕、"
            f"{len(self._uploaded_tts)} 段 TTS 快取；批次將從 {self._next_batch:04d} 接續。"
        )
        return self.restored_scene_count

    def scene_key(self, page, duration, reveal, frame_count, broll_path=None):
        return _canonical_hash({
            "renderer": RENDERER_VERSION if self.pipeline == "mini_story" else f"{self.pipeline}-scene-v1",
            "renderer_fingerprint": _renderer_fingerprint(self.pipeline),
            "page": page,
            "duration": round(float(duration), 4),
            "reveal": [round(float(value), 4) for value in (reveal or [])],
            "frame_count": int(frame_count),
            # The MP4 already embeds the selected visual asset. Do not require a
            # fresh external B-roll lookup to reuse an unchanged rendered scene.
        })

    def load_scene_entry(self, scene_number, scene_key):
        """Return a verified scene path and its saved QA/B-roll metadata."""
        scenes = self.manifest.get("scenes")
        if not isinstance(scenes, dict):
            return None
        entry = scenes.get(str(int(scene_number))) or {}
        if not isinstance(entry, dict) or entry.get("scene_key") != scene_key:
            return None
        filename = str(entry.get("filename") or "")
        if not filename or Path(filename).name != filename:
            print(f"[Mini Story Checkpoint] 第 {scene_number} 幕快取檔名不安全，重新製作。")
            return None
        path = self.scenes_dir / filename
        if not path.is_file() or path.stat().st_size <= 0:
            return None
        if _sha256_file(path) != entry.get("sha256"):
            print(f"[Mini Story Checkpoint] 第 {scene_number} 幕快取雜湊不符，重新製作。")
            return None
        scene_record = entry.get("scene_record")
        broll_record = entry.get("broll_record")
        if not isinstance(scene_record, dict):
            print(f"[Mini Story Checkpoint] 第 {scene_number} 幕缺少場景 QA 紀錄，拒絕重用舊快取。")
            return None
        # Only cleanly passed scenes may be reused. Warning scenes must render again.
        if str(scene_record.get("status") or "").strip().lower() != "passed":
            print("[Mini Story Checkpoint] 第 {} 幕上次驗收狀態不是 passed，拒絕重用並重新製作。".format(scene_number))
            return None
        final_check = scene_record.get("final_check") or {}
        warning_codes = set(scene_record.get("warning_codes") or [])
        warning_codes.update(scene_record.get("frame_warning_codes") or [])
        warning_codes.update(final_check.get("frame_warning_codes") or [])
        warning_codes.update(
            str(item.get("code") or "")
            for item in (final_check.get("frame_qa") or {}).get("warnings") or []
            if isinstance(item, dict)
        )
        if warning_codes:
            print("[Mini Story Checkpoint] 第 {} 幕含視覺警告 {}，拒絕重用並重新製作。".format(scene_number, ", ".join(sorted(warning_codes))))
            return None
        return {
            "path": str(path),
            "scene_record": dict(scene_record),
            "broll_record": dict(broll_record) if isinstance(broll_record, dict) else {},
        }

    def load_scene(self, scene_number, scene_key):
        """Backward-compatible path-only cache lookup."""
        entry = self.load_scene_entry(scene_number, scene_key)
        return entry.get("path") if entry else None

    def save_scene(self, scene_number, scene_key, video_path, *, scene_record, broll_record):
        source = Path(video_path)
        if not source.is_file() or source.stat().st_size <= 0:
            raise RuntimeError(f"Mini Story 第 {scene_number} 幕沒有可保存的影片檔。")
        filename = f"scene_{int(scene_number):04d}.mp4"
        destination = self.scenes_dir / filename
        temporary = destination.with_suffix(".mp4.tmp")
        shutil.copy2(source, temporary)
        os.replace(temporary, destination)
        self.manifest.setdefault("scenes", {})[str(int(scene_number))] = {
            "scene": int(scene_number),
            "filename": filename,
            "scene_key": scene_key,
            "sha256": _sha256_file(destination),
            "size_bytes": destination.stat().st_size,
            "scene_record": scene_record,
            "broll_record": broll_record,
        }
        if filename not in self.pending_scenes:
            self.pending_scenes.append(filename)

    def flush_if_due(self):
        if len(self.pending_scenes) >= self.batch_size:
            return self.flush()
        return False

    def flush(self, *, force=False):
        """Upload only new scenes and newly-created TTS cache entries."""
        if not self.enabled:
            return False
        new_tts = [
            item for item in Path(self.tts_cache_dir).glob("*.mp3")
            if self._uploaded_tts.get(item.name) != _sha256_file(item)
        ]
        if not self.pending_scenes and not new_tts:
            return False
        if not force and len(self.pending_scenes) < self.batch_size:
            return False
        self.root.mkdir(parents=True, exist_ok=True)
        with open(self.manifest_path, "w", encoding="utf-8") as handle:
            json.dump(self.manifest, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        with tempfile.TemporaryDirectory(prefix="mini-story-batch-") as staging:
            stage = Path(staging)
            (stage / "scenes").mkdir()
            for filename in self.pending_scenes:
                shutil.copy2(self.scenes_dir / filename, stage / "scenes" / filename)
            if new_tts:
                (stage / "tts").mkdir()
                for item in new_tts:
                    shutil.copy2(item, stage / "tts" / item.name)
            shutil.copy2(self.manifest_path, stage / "manifest.json")
            archive = Path(staging) / f"checkpoint-batch-{self._next_batch:04d}.tar.gz"
            with tarfile.open(archive, "w:gz") as bundle:
                for item in stage.rglob("*"):
                    if item.is_file():
                        bundle.add(item, arcname=str(item.relative_to(stage)))
            try:
                view = self._run_gh_with_retry(["release", "view", self.release_tag], check=False)
                if view.returncode:
                    if not _is_missing_release_error(view):
                        detail = (view.stderr or view.stdout or "unknown GitHub CLI error").strip()[:500]
                        raise RuntimeError(f"無法確認 Mini Story checkpoint Release 狀態：{detail}")
                    self._run_gh_with_retry([
                        "release", "create", self.release_tag,
                        "--title", f"Mini Story Checkpoint {self.story_id}",
                        "--notes", (
                            "自動化 Mini Story 分幕接力檢查點。\n"
                            f"Story fingerprint: {self.story_id}\n"
                            "此 Release 僅供同一主題的中斷續製與素材重用。"
                        ),
                    ])
                self._run_gh_with_retry([
                    "release", "upload", self.release_tag, str(archive), "--clobber"
                ])
            except Exception as error:
                print(
                    f"::warning::[Mini Story Checkpoint] 第 {self._next_batch:04d} 批上傳失敗；"
                    f"本次工作目錄仍保留檢查點：{type(error).__name__}: {error}"
                )
                return False
            saved_count = len(self.pending_scenes)
            self.pending_scenes.clear()
            self._uploaded_tts.update({item.name: _sha256_file(item) for item in new_tts})
            print(
                f"[Mini Story Checkpoint] 已保存第 {self._next_batch:04d} 批："
                f"{saved_count} 幕、{len(new_tts)} 段新 TTS；"
                f"累計 {len(self.manifest.get('scenes') or {})} 幕。"
            )
            self._next_batch += 1
            return True
