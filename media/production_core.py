"""Shared execution core for all programme-specific video renderers.

Editorial planning, script selection and slide/card templates stay programme-specific.
TTS batching, audio assembly, narration clocks, scene-asset resolution, finalization
and media acceptance share one execution contract across Daily, Mini Story,
Special Topic and Tutorial.
"""
from __future__ import annotations

import json
import os
import subprocess

from media.audio_assembly import assemble_audio_segments as _assemble_audio_segments
from media.broll_policy import fetch_broll_reel, write_broll_report as _write_broll_report
from media.emotional_reactions import build_reaction_intervals, write_reaction_report
from media.ffmpeg_utils import ensure_nonempty_file, verify_media_output
from media.production_telemetry import StageTimer
from media.timeline import NarrationTimeline
from media.tts import synthesize_segments as _synthesize_segments


def _normalise_scene_key(query, duration, orientation, clip_seconds, max_clips, image_types, motion):
    return (
        " ".join(str(query or "").lower().split()),
        str(orientation or ""),
        round(float(duration), 2),
        round(float(clip_seconds), 2),
        int(max_clips),
        tuple(image_types or ()),
        str(motion or "auto"),
    )


class ProductionCore:
    """Shared execution runtime for Daily, Mini Story, Special Topic and Tutorial."""

    def __init__(self, pipeline, *, broll_engine=None):
        self.pipeline = str(pipeline or "unknown")
        self.broll_engine = broll_engine
        self._scene_cache = {}
        self._validated_assets = set()
        self.last_asset_reused = False
        self._output_reports = {}
        self._output_validations = {}

    def assemble_audio_segments(
        self,
        paths,
        manifest_path,
        output_path,
        *,
        absolute_paths=False,
        context=None,
        concat=None,
    ):
        """Assemble narration audio in a shared, ordered, stream-copy boundary."""
        queued = list(paths or [])
        with StageTimer(
            "audio_concat",
            pipeline=self.pipeline,
            context=str(context or self.pipeline),
            segment_count=len(queued),
            output=os.path.basename(os.fspath(output_path)),
        ):
            return _assemble_audio_segments(
                queued,
                manifest_path,
                output_path,
                absolute_paths=bool(absolute_paths),
                concat=concat,
                label=str(context or self.pipeline),
            )

    def render_scene(self, scene_id, render_callback, *, output_path, context=None):
        """Execute one programme-specific scene renderer through a shared acceptance boundary.

        Editorial HTML, browser animation and FFmpeg filters remain owned by each
        programme. This boundary standardizes scene identity, timing telemetry and
        the requirement that a fresh render produces a non-empty media file.
        """
        if not callable(render_callback):
            raise TypeError("ProductionCore.render_scene requires a callable renderer.")
        scene_key = str(scene_id or "").strip()
        if not scene_key:
            raise ValueError("ProductionCore.render_scene requires a stable scene_id.")
        target_path = os.fspath(output_path) if output_path else ""
        if not target_path:
            raise ValueError(f"{self.pipeline} scene {scene_key} has no output path.")
        with StageTimer(
            "scene_render",
            pipeline=self.pipeline,
            scene_id=scene_key,
            context=str(context or self.pipeline),
        ):
            result = render_callback()
            rendered_path = (
                os.fspath(result)
                if isinstance(result, (str, os.PathLike)) and str(result).strip()
                else target_path
            )
            ensure_nonempty_file(
                rendered_path,
                f"{self.pipeline} scene {scene_key}",
                context=str(context or self.pipeline),
            )
        return rendered_path

    def begin_episode(self, plan=None):
        """Start one episode with the canonical B-roll ledger and validation cache."""
        if self.broll_engine is None:
            raise RuntimeError("ProductionCore requires a B-roll engine to start an episode.")
        self.broll_engine.reset_episode_rotation()
        self._scene_cache.clear()
        self._validated_assets.clear()
        self._output_reports.clear()
        self._output_validations.clear()
        self._episode_scope = {
            **self.begin_broll_output(output_name="__episode__"),
            "is_episode_scope": True,
        }
        self._production_plan = None
        if plan is not None:
            validator = getattr(plan, "validate_for", None)
            if not callable(validator):
                raise TypeError("ProductionCore plan must implement validate_for(pipeline).")
            validator(self.pipeline)
            self._production_plan = plan
            summary = plan.summary() if callable(getattr(plan, "summary", None)) else {}
            print(
                f"[{self.pipeline}] 共用 ProductionPlan 已驗證："
                f"scenes={summary.get('scene_count', 0)}｜"
                f"narration={summary.get('narration_segment_count', 0)}｜"
                f"aspect={summary.get('aspect_ratio', 'unknown')}｜"
                f"QA={summary.get('qa_profile', self.pipeline)}"
            )
        return self._episode_scope

    def begin_broll_output(self, output_name=None):
        """Capture a named, isolated B-roll ledger checkpoint for one rendered output."""
        if self.broll_engine is None:
            raise RuntimeError("ProductionCore requires a B-roll engine for B-roll reporting.")
        return {
            "output_name": str(output_name or ("output_" + str(len(self._output_reports) + 1))),
            "manifest_count": len(self.broll_engine.get_episode_manifest()),
            "audit_count": len(self.broll_engine.get_episode_audit()),
            "stats": self.broll_engine.get_episode_stats(),
        }

    def get_broll_manifest(self):
        return self.broll_engine.get_episode_manifest()

    def get_broll_stats(self, scope=None):
        current = self.broll_engine.get_episode_stats()
        if scope is None:
            return current
        baseline = scope.get("stats") or {}
        return {
            orientation: {
                key: max(
                    0,
                    int(value or 0)
                    - int((baseline.get(orientation) or {}).get(key) or 0),
                )
                for key, value in stats.items()
            }
            for orientation, stats in current.items()
        }

    def restore_broll_output_records(self, records):
        """Rehydrate the shared B-roll ledger for a verified cached scene."""
        if self.broll_engine is None:
            raise RuntimeError("ProductionCore requires a B-roll engine to restore cached records.")
        restore = getattr(self.broll_engine, "restore_episode_records", None)
        if not callable(restore):
            raise RuntimeError("B-roll engine does not support restoring cached episode records.")
        return restore(records)

    def get_broll_scope(self, scope):
        """Return manifest, audit, summary and stats added since a checkpoint."""
        if self.broll_engine is None:
            raise RuntimeError("ProductionCore requires a B-roll engine for B-roll reporting.")
        manifest = self.broll_engine.get_episode_manifest()
        audit = self.broll_engine.get_episode_audit()
        manifest = manifest[int((scope or {}).get("manifest_count") or 0):]
        audit = audit[int((scope or {}).get("audit_count") or 0):]
        stats = self.get_broll_stats(scope)
        return {
            "source_assets": manifest,
            "search_audit": audit,
            "search_audit_summary": self.broll_engine.get_episode_audit_summary(
                audit=audit, manifest=manifest
            ),
            "stats": stats,
        }

    def write_broll_output_report(self, path, *, scope, timeline=None, extra=None, report_pipeline=None):
        """Write the same versioned B-roll report for every programme/output."""
        data = self.get_broll_scope(scope)
        report = _write_broll_report(
            path,
            self.broll_engine,
            report_pipeline or self.pipeline,
            source_assets=data["source_assets"],
            search_audit=data["search_audit"],
            search_audit_summary=data["search_audit_summary"],
            stats=data["stats"],
            timeline=timeline,
            extra=extra,
        )
        output_name = str((scope or {}).get("output_name") or "unnamed")
        if not (scope or {}).get("is_episode_scope"):
            self._output_reports[output_name] = {
                "manifest_path": os.path.basename(path),
                "source_assets": data["source_assets"],
                "search_audit": data["search_audit"],
                "search_audit_summary": data["search_audit_summary"],
                "stats": data["stats"],
                "unique_assets": report.get("unique_assets", 0),
                "timeline_summary": report.get("visual_timeline_summary") or {},
                "extra": dict(extra or {}),
            }
        return report

    def write_broll_episode_report(self, path, *, timeline=None, extra=None):
        """Write one canonical episode inventory plus named output summaries."""
        scope = getattr(self, "_episode_scope", None)
        if scope is None:
            raise RuntimeError("ProductionCore.begin_episode() must run before episode reporting.")
        data = self.get_broll_scope(scope)
        report = _write_broll_report(
            path,
            self.broll_engine,
            self.pipeline,
            source_assets=data["source_assets"],
            search_audit=data["search_audit"],
            search_audit_summary=data["search_audit_summary"],
            stats=data["stats"],
            timeline=timeline,
            extra=extra,
        )
        report["outputs"] = {
            name: {
                "manifest_path": item["manifest_path"],
                "source_assets": item["source_assets"],
                "search_audit": item["search_audit"],
                "search_audit_summary": item["search_audit_summary"],
                "stats": item["stats"],
                "unique_assets": item["unique_assets"],
                "timeline_summary": item["timeline_summary"],
            }
            for name, item in sorted(self._output_reports.items())
        }
        report["output_count"] = len(report["outputs"])
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        return report

    @staticmethod
    def write_broll_audit_report(path, episode_report):
        """Write the same audit sidecar schema for every production pipeline."""
        report = episode_report if isinstance(episode_report, dict) else {}
        payload = {
            "schema_version": int(report.get("schema_version") or 1),
            "pipeline": report.get("pipeline") or "unknown",
            "summary": {
                name: item.get("search_audit_summary") or {}
                for name, item in (report.get("outputs") or {}).items()
            },
            "outputs": {
                name: {
                    "search_audit": item.get("search_audit") or [],
                    "source_assets": item.get("source_assets") or [],
                }
                for name, item in (report.get("outputs") or {}).items()
            },
            "stats": {
                name: item.get("stats") or {}
                for name, item in (report.get("outputs") or {}).items()
            },
            "search_audit": report.get("search_audit") or [],
        }
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        return payload

    def has_broll_api_key(self):
        return bool(self.broll_engine and self.broll_engine._api_key())

    def synthesize_segments(self, items, synthesize_one, *, max_workers=5, context=None):
        queued = list(items or [])
        with StageTimer(
            "tts_synthesis",
            pipeline=self.pipeline,
            context=str(context or self.pipeline),
            segment_count=len(queued),
            worker_count=max(1, min(int(max_workers), len(queued))) if queued else 0,
        ):
            return _synthesize_segments(
                queued,
                synthesize_one,
                max_workers=max_workers,
                context=str(context or self.pipeline),
            )

    def synthesize_grouped_segments(self, groups, synthesize_one, *, max_workers=5, context=None):
        """Synthesize every page/scene in one bounded worker pool, then restore groups.

        The callback receives the same (global_index, dialogue) pair as the flat
        shared TTS service. Returned rows retain the standard four-field contract.
        """
        normalized = [list(group or []) for group in (groups or [])]
        flat = []
        global_index = 0
        expected_counts = []
        for group_index, group in enumerate(normalized):
            if not group:
                raise RuntimeError(
                    f"[{context or self.pipeline}] 第 {group_index + 1} 組沒有口播，無法建立共用 TTS 時間軸。"
                )
            expected_counts.append(len(group))
            for local_index, dialogue in enumerate(group):
                flat.append((global_index, (group_index, local_index, dialogue)))
                global_index += 1

        def synthesize_tagged(item):
            index, payload = item
            group_index, local_index, dialogue = payload
            result = synthesize_one((index, dialogue))
            if not isinstance(result, (tuple, list)) or len(result) < 4:
                raise RuntimeError(
                    f"[{context or self.pipeline}] TTS 第 {index + 1} 段回傳格式不完整。"
                )
            return tuple(result[:4]) + (group_index, local_index)

        tagged = self.synthesize_segments(
            flat,
            synthesize_tagged,
            max_workers=max_workers,
            context=context or self.pipeline,
        )
        grouped = [[] for _ in normalized]
        for row in tagged:
            group_index = int(row[4])
            grouped[group_index].append(tuple(row[:4]))
        for index, (rows, expected) in enumerate(zip(grouped, expected_counts), 1):
            if len(rows) != expected:
                raise RuntimeError(
                    f"[{context or self.pipeline}] 第 {index} 組 TTS 數量不符："
                    f"expected={expected}, actual={len(rows)}。"
                )
        return grouped

    @staticmethod
    def append_narration_segment(timeline, role, duration, text, segment_number):
        """Append one real TTS duration and return the canonical QA/timeline record."""
        if not isinstance(timeline, NarrationTimeline):
            raise TypeError("append_narration_segment requires a NarrationTimeline.")
        start, end = timeline.append(role, duration)
        return {
            "segment": int(segment_number),
            "speaker": str(role or ""),
            "start_seconds": round(start, 3),
            "end_seconds": round(end, 3),
            "text": str(text or ""),
        }

    def broll_record_has_blocked_asset(self, records):
        """檢查一份 B-roll manifest／快取紀錄是否含有不得上片的素材。

        records: manifest 列（list）或 {"source_assets": [...]}。
        回傳 (blocked, reason)：任一素材命中黑名單（Pixabay ID／來源
        URL／本地檔名／library key 任一身分），或其視覺證據帶有分數
        卻未過統一 0.22 門檻（persisted 舊門檻 0.205 的 accepted 會先
        以當下門檻重判），即視為 blocked。沒有分數的圖片列（維基實體
        圖、已在來源處過 0.22 門檻的圖片）不在此檢查——它們在選材時
        已把關，這裡無法再驗。
        """
        from media.broll_constants import is_rejected_asset
        from media.broll_visual_relevance import normalise_visual_evidence

        if isinstance(records, dict):
            rows = records.get("source_assets") or []
        else:
            rows = records or []
        checker = getattr(self.broll_engine, "is_broll_rejected", None)
        for row in rows:
            if not isinstance(row, dict):
                continue
            asset_id = str(row.get("asset_id") or "")
            library_key = str(
                row.get("library_asset_key") or row.get("asset_key") or ""
            )
            try:
                if callable(checker):
                    blocked = bool(
                        checker(asset_id, row.get("source_url"), row.get("local_file"))
                        or (
                            library_key
                            and checker(library_key, row.get("source_url"), row.get("local_file"))
                        )
                        or (
                            library_key
                            and checker(f"library:{library_key}", None, None)
                        )
                    )
                else:
                    blocked = bool(
                        is_rejected_asset(asset_id, row.get("source_url"), row.get("local_file"))
                        or (
                            library_key
                            and is_rejected_asset(library_key, None, None)
                        )
                    )
            except Exception:
                blocked = False
            if blocked:
                return True, f"blacklisted:{asset_id or library_key}"
            visual = row.get("visual_relevance") or {}
            if isinstance(visual, dict) and isinstance(visual.get("score"), (int, float)):
                checked = normalise_visual_evidence(visual)
                if not checked.get("accepted"):
                    return (
                        True,
                        f"visual_below_threshold:{asset_id or library_key}:{checked.get('score')}",
                    )
        return False, ""

    def resolve_scene_asset(
        self,
        keywords,
        duration_seconds,
        orientation,
        *,
        clip_seconds=4.0,
        max_clips=6,
        context=None,
        image_types=None,
        motion="slow_zoom_in",
        cache_success=False,
        explicit_scenes=False,
    ):
        """Resolve, optionally reuse, and ffprobe-validate a scene's B-roll reel."""
        self.last_asset_reused = False
        if self.broll_engine is None:
            raise RuntimeError("ProductionCore requires a B-roll engine to resolve scene assets.")
        query = keywords
        cache_key = _normalise_scene_key(
            query, duration_seconds, orientation, clip_seconds, max_clips, image_types, motion
        )
        if cache_success:
            cached = self._scene_cache.get(cache_key)
            if cached and os.path.isfile(cached) and os.path.getsize(cached) > 0:
                if self._validate_video_asset(cached):
                    self.last_asset_reused = True
                    print(f"[{context or self.pipeline}] 重用本集已驗證場景素材：{os.path.basename(cached)}")
                    return cached
                self._scene_cache.pop(cache_key, None)

        manifest_before = 0
        manifest_getter = getattr(self.broll_engine, "get_episode_manifest", None)
        if callable(manifest_getter):
            try:
                manifest_before = len(manifest_getter())
            except Exception:
                manifest_before = 0

        path = fetch_broll_reel(
            self.broll_engine,
            query,
            duration_seconds,
            orientation=orientation,
            clip_seconds=clip_seconds,
            max_clips=max_clips,
            context=context or self.pipeline,
            image_types=image_types,
            motion=motion,
            explicit_scenes=explicit_scenes,
        )
        if not path:
            return None
        # 防禦縱深（2026-12-13，run 49093969374；第五輪擴為雙檢查）：
        # 引擎層的黑名單／類別過濾是第一道防線；共用解析層再核對一次本
        # 次新入帳的素材——黑名單資產或視覺門檻未過的資產即使被引擎漏放，
        # 也不進成片，改用原生動態畫面（run 49108840641：7 支低於 0.22
        # 的素材照樣上片，就是因為解析層只查黑名單、不查視覺分數）。
        # 快取重用路徑不走這裡（舊 reel 入帳時已核對過一次，manifest
        # 無 reel 對應列可再查）；跨集快取場景另由 main_renderer 在重用
        # 前以 broll_record_has_blocked_asset() 把關。
        if callable(manifest_getter):
            try:
                new_rows = list(manifest_getter())[manifest_before:]
            except Exception:
                new_rows = []
            blocked, reason = self.broll_record_has_blocked_asset(new_rows)
            if blocked:
                print(
                    f"[{context or self.pipeline}] 場景素材在解析層被攔下"
                    f"（{reason}），改用原生動態畫面。"
                )
                return None
        if not self._validate_video_asset(path):
            print(
                f"[{context or self.pipeline}] 素材通過下載但未通過 ffprobe 影像串流驗證，"
                f"改用原生動態畫面：{os.path.basename(path)}"
            )
            return None
        if cache_success:
            self._scene_cache[cache_key] = path
        return path

    def _validate_video_asset(self, path):
        if not path or not os.path.isfile(path) or os.path.getsize(path) <= 0:
            return False
        absolute = os.path.abspath(path)
        if absolute in self._validated_assets:
            return True
        try:
            result = subprocess.run(
                [
                    "ffprobe", "-v", "error", "-show_entries", "stream=codec_type",
                    "-of", "json", absolute,
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=20,
            )
            payload = json.loads(result.stdout or "{}")
            valid = any(
                item.get("codec_type") == "video"
                for item in payload.get("streams", [])
                if isinstance(item, dict)
            )
        except (OSError, subprocess.SubprocessError, ValueError, TypeError):
            valid = False
        if valid:
            self._validated_assets.add(absolute)
        return valid

    def schedule_reactions(
        self, subtitle_events, speaker_intervals, report_path, *, report_pipeline=None
    ):
        """Build and persist mascot reactions through the episode's shared policy."""
        reactions = build_reaction_intervals(
            subtitle_events or [],
            speaker_intervals or {"F": [], "M": []},
        )
        write_reaction_report(
            report_path,
            str(report_pipeline or self.pipeline),
            reactions,
        )
        return reactions

    def finalize_narrated_output(
        self,
        *,
        speech_path,
        mixed_audio_path,
        transition_times,
        base_video_path,
        output_video_path,
        subtitle_path,
        speaker_intervals,
        speech_start,
        speech_end,
        expected_duration,
        mix_audio,
        mux_video,
        subtitle_events,
        reaction_report_path,
        output_label,
        integrity_extra=None,
        tolerance=1.25,
        reaction_report_pipeline=None,
        sfx_cues=None,
    ):
        """Shared main-output path: bed mix → host/reaction composite → ffprobe → integrity.

        After the composite, the finished video's audio is mastered to −14 LUFS
        (loudnorm + alimiter) and a mov_text subtitle track is muxed in, BEFORE
        the final verification — so the verified file is the file that ships
        (2026-12-13 修復響度 −20.69／−19.74 LUFS、無內嵌字幕、片尾墊音消失）。
        """
        with StageTimer("audio_mix", pipeline=self.pipeline, output=output_label):
            mix_result = mix_audio(speech_path, mixed_audio_path, list(transition_times or []))
        # 音效時間軸進 integrity 報告：優先用呼叫方傳入的 sfx_cues，其次用
        # 混音回傳的解析結果，最後用 transition_times 現場解析。
        resolved_sfx_cues = sfx_cues
        if resolved_sfx_cues is None and isinstance(mix_result, list):
            resolved_sfx_cues = mix_result
        if resolved_sfx_cues is None:
            try:
                from media.audio import normalize_sfx_cues as _normalize_sfx_cues
                resolved_sfx_cues = _normalize_sfx_cues(transition_times or [])
            except Exception:
                resolved_sfx_cues = []

        reactions = self.schedule_reactions(
            subtitle_events,
            speaker_intervals,
            reaction_report_path,
            report_pipeline=reaction_report_pipeline,
        )

        with StageTimer("host_composite", pipeline=self.pipeline, output=output_label):
            mux_video(
                base_video_path=base_video_path,
                audio_path=mixed_audio_path,
                output_path=output_video_path,
                speaker_intervals=speaker_intervals,
                speech_start=float(speech_start),
                speech_end=float(speech_end),
                subtitle_path=subtitle_path,
                reaction_intervals=reactions,
            )

        # 成片母帶＋內嵌字幕（在驗收之前完成，驗收量的是最終成品）。
        # 母帶失敗是硬性失敗：必須讓 run 失敗，不能再把壞掉的響度／缺字幕
        # 成片當成成功繼續跑（2026-12-13 重測：NameError 被吞掉，pipeline
        # 卻自評 passed）。錯誤原因要帶訊息與行號，否則 job log 查不到根因。
        final_audio_report = None
        with StageTimer("final_audio_master", pipeline=self.pipeline, output=output_label):
            try:
                from media.audio import master_final_video_audio as _master_final_video_audio
                # 字幕事件不要再加片頭偏移：四個管線（Daily／Mini Story／
                # Special Topic／Tutorial）的 subtitle_events 都是成片時間軸
                # （NarrationTimeline 從 intro 起算，第一個事件就在
                # speech_start）。run 49093969374 在此又加一次 speech_start，
                # 字幕軌整體偏移 +19.56s（首條 39.12s 才開始）。
                # subtitle_time_offset 只留給口播相對時間軸的事件，現為 0。
                final_audio_report = _master_final_video_audio(
                    output_video_path,
                    subtitle_events=subtitle_events,
                    subtitle_time_offset=0.0,
                )
            except Exception as error:
                import traceback
                last_frame = traceback.extract_tb(error.__traceback__)[-1] if error.__traceback__ else None
                location = (
                    f"{last_frame.filename}:{last_frame.lineno}"
                    if last_frame is not None else "unknown"
                )
                final_audio_report = {
                    "status": "failed",
                    "reason": (
                        f"final_audio_master_error:{type(error).__name__}:"
                        f"{error} ({location})"
                    ),
                    "subtitle_track": False,
                    "outro_bed_tail_dbfs": None,
                }
                print(f"[{self.pipeline}] 成片母帶／字幕處理失敗：{final_audio_report['reason']}")
                raise RuntimeError(
                    "成片母帶處理失敗，停止渲染："
                    + str(final_audio_report["reason"])
                ) from error
            if not isinstance(final_audio_report, dict) or final_audio_report.get("status") != "ok":
                reason = str((final_audio_report or {}).get("reason") or "unknown")
                print(f"[{self.pipeline}] 成片母帶／字幕處理失敗：{reason}")
                raise RuntimeError("成片母帶處理失敗，停止渲染：" + reason)

        with StageTimer("final_output_validation", pipeline=self.pipeline, output=output_label):
            verified_duration = verify_media_output(
                output_video_path,
                expected_duration=float(expected_duration),
                tolerance=float(tolerance),
                require_audio=True,
            )

        self._record_output_validation(
            output_video_path, output_label, verified_duration, expected_duration, tolerance
        )
        from scripts.content_integrity import update_integrity_report
        integrity = {
            "tts_duration_seconds": round(float(speech_end) - float(speech_start), 3),
            "expected_video_duration_seconds": round(float(expected_duration), 3),
            "final_video_duration_seconds": round(float(verified_duration), 3),
            "video_duration_delta_seconds": round(
                float(verified_duration) - float(expected_duration), 3
            ),
            "tts_timeline_verified": True,
            "final_video_verified": True,
            "final_audio_mastering": final_audio_report,
            "sfx_cues": [
                {"kind": str(cue.get("kind") or ""), "time_seconds": float(cue.get("time")),
                 "gain": float(cue.get("gain"))}
                for cue in (resolved_sfx_cues or [])
                if isinstance(cue, dict) and cue.get("time") is not None
            ],
        }
        integrity.update(dict(integrity_extra or {}))
        update_integrity_report(integrity, {"render_output": output_video_path})
        print(
            f"[{self.pipeline}] 共用製片核心完成 {output_label}："
            f"{verified_duration:.2f}s（時間軸 {float(expected_duration):.2f}s）"
        )
        return {
            "output_path": output_video_path,
            "verified_duration": float(verified_duration),
            "expected_duration": float(expected_duration),
            "reaction_intervals": reactions,
            "final_audio_mastering": final_audio_report,
        }

    def _record_output_validation(
        self, path, label, duration, expected_duration, tolerance,
        expected_dimensions=None,
    ):
        absolute = os.path.abspath(path)
        stat = os.stat(absolute)
        self._output_validations[absolute] = {
            "path": absolute,
            "label": str(label or ""),
            "duration_seconds": float(duration),
            "expected_duration_seconds": (
                float(expected_duration) if expected_duration is not None else None
            ),
            "tolerance_seconds": float(tolerance),
            "expected_dimensions": (
                [int(expected_dimensions[0]), int(expected_dimensions[1])]
                if expected_dimensions is not None else None
            ),
            "size_bytes": int(stat.st_size),
            "mtime_ns": int(stat.st_mtime_ns),
        }

    def get_output_validation(self, path):
        """Return the authoritative render-time acceptance only if the file is unchanged."""
        absolute = os.path.abspath(path)
        record = self._output_validations.get(absolute)
        if record is None:
            raise RuntimeError(
                f"Output has no ProductionCore acceptance record: {os.path.basename(path)}"
            )
        try:
            stat = os.stat(absolute)
        except OSError as error:
            raise RuntimeError(
                f"Validated output is no longer available: {os.path.basename(path)}"
            ) from error
        if int(stat.st_size) != record["size_bytes"] or int(stat.st_mtime_ns) != record["mtime_ns"]:
            raise RuntimeError(
                f"Validated output changed after acceptance; revalidation required: "
                f"{os.path.basename(path)}"
            )
        return dict(record)

    def audit_outputs(self, report_path, outputs, *, default_tolerance=1.25,
                      shorts_status=None):
        """Run the shared post-render visual/editorial audit and register accepted files.

        The audit report remains owned by the established B-roll/QA service. ProductionCore
        owns the programme-facing lifecycle and mirrors its authoritative ffprobe results
        into the same output registry used by render-time acceptance.
        shorts_status is forwarded to the manifest so the QA gate can fail the
        run when Shorts produced nothing (run 49108840641: no Shorts file,
        yet the run reported success).
        """
        from media.broll_policy import attach_output_validation

        # shorts_status 只在真的有 Shorts 狀態要傳時才帶上：不帶時呼叫簽名
        # 與舊版完全相同（既有 mock 測試比對完整呼叫參數）。
        extra = {}
        if shorts_status is not None:
            extra["shorts_status"] = shorts_status
        report = attach_output_validation(
            report_path, outputs, default_tolerance=default_tolerance, **extra
        )
        validated = report.get("output_validation") or {}
        for label, specification in (outputs or {}).items():
            config = (
                {"path": specification}
                if isinstance(specification, (str, os.PathLike))
                else dict(specification or {})
            )
            path = config.get("path")
            entry = validated.get(str(label)) or {}
            if not path or not entry.get("duration_seconds"):
                continue
            previous = self._output_validations.get(os.path.abspath(os.fspath(path))) or {}
            self._record_output_validation(
                path,
                str(label),
                float(entry["duration_seconds"]),
                config.get("expected_duration"),
                config.get("tolerance", default_tolerance),
                expected_dimensions=(
                    previous.get("expected_dimensions")
                    or config.get("expected_dimensions")
                ),
            )
        return report

    def validate_output(
        self, path, label, *, expected_duration=None, tolerance=1.25,
        expected_dimensions=None,
    ):
        """Run the authoritative shared ffprobe check and record its result."""
        with StageTimer(
            "output_file_validation",
            pipeline=self.pipeline,
            label=str(label),
            expected_duration=expected_duration,
        ):
            validation_options = {}
            if expected_dimensions is not None:
                validation_options["expected_dimensions"] = expected_dimensions
            duration = verify_media_output(
                path,
                expected_duration=expected_duration,
                tolerance=tolerance,
                require_audio=True,
                **validation_options,
            )
        self._record_output_validation(
            path, label, duration, expected_duration, tolerance,
            expected_dimensions=expected_dimensions,
        )
        print(f"[{self.pipeline} Render QA] {label} 通過：{duration:.2f}s，影音串流完整。")
        return duration

    @staticmethod
    def _cleanup_optional_artifacts(output_path, cleanup_paths=None):
        paths = list(cleanup_paths or [])
        if output_path:
            paths.append(output_path)
        for path in dict.fromkeys(os.fspath(item) for item in paths if item):
            try:
                if os.path.isfile(path):
                    os.remove(path)
            except OSError as error:
                print(
                    f"::warning::無法清除可選短片暫存檔 {path}："
                    f"{type(error).__name__}: {error}"
                )

    @staticmethod
    def render_optional_output(
        render, output_path, label, *, validate=None, cleanup_paths=None, on_status=None
    ):
        """Run optional render and QA as one isolated stage; expose an auditable result."""
        def report(payload):
            if callable(on_status):
                try:
                    on_status(dict(payload))
                except Exception as callback_error:
                    print(
                        f"::warning::{label} 狀態紀錄回呼失敗："
                        f"{type(callback_error).__name__}: {callback_error}"
                    )
        try:
            result = render()
            if result is None:
                ProductionCore._cleanup_optional_artifacts(output_path, cleanup_paths)
                report({
                    "label": str(label), "status": "no_output",
                    "output_path": None, "reason": "renderer_returned_none",
                })
                return None
            if validate is not None:
                validate(result)
            reported_path = (
                os.fspath(result) if isinstance(result, (str, os.PathLike))
                else os.fspath(output_path) if isinstance(output_path, (str, os.PathLike))
                else None
            )
            report({
                "label": str(label), "status": "passed",
                "output_path": reported_path, "reason": None,
            })
            return result
        except Exception as error:
            ProductionCore._cleanup_optional_artifacts(output_path, cleanup_paths)
            report({
                "label": str(label), "status": "failed",
                "output_path": None,
                "error_type": type(error).__name__,
                "reason": str(error),
            })
            print(
                f"::error::{label} 製作或驗收失敗，已標記為錯誤；主片流程繼續，"
                f"但本次執行不可視為完整成功："
                f"{type(error).__name__}: {error}"
            )
            return None
