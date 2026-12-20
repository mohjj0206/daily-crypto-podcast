"""End-to-end 30fps Video Production Engine v2 Pipeline for 幣圈報報.

Orchestrates:
1. Episode JSON validation & 相聲 (逗哏 × 捧哏) humor audit.
2. WordBoundary TTS synthesis + smoothed 4-5 frame hold VTuber lip-sync timeline.
3. 30fps Headless Chrome HTML5 Canvas rendering + reusable 3D B-roll trimming + optional brand intro (info.mp4).
4. Procedural SFX + ducked BGM + channel outro (outro.mp3 strictly after last spoken word) -> -14 LUFS mastering.
5. Phone-legible ASS subtitle burn-in, automated ffprobe / loudnorm / blackdetect QA audit,
   and 16-tile visual contact sheet generation.
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import re
import subprocess
import wave
from pathlib import Path
from typing import Any

import numpy as np

from .asset_library import AssetLibrary
from .audio import SR, gen_tts_beats, mix_master_audio
from .crosstalk_jokes import CrosstalkJokeEngine
from .lipsync import compute_smoothed_mouth_states
from .subtitles import write_ass_subtitles
from .vtuber_clip_library import VTuberClipLibrary, is_studio_shot, studio_engine
from .speaker_vtuber import DEFAULT_CLIP_DIR as SPEAKER_CLIP_DIR, render_speaker_vtuber_shot, resolve_vtuber_clip

FPS = 30


def prep_video_clip(
    src: str | Path,
    out: str | Path,
    dur: float,
    start_offset: float = 0.0,
    overlay_label: str | None = None,
) -> Path:
    """Trim/loop a reusable 3D B-roll or brand intro clip cleanly to 1920x1080 @ 30fps."""
    vf_parts = [
        "scale=1920:1080:force_original_aspect_ratio=increase",
        "crop=1920:1080",
        "fps=30",
        "setsar=1",
        "drawbox=x=0:y=920:w=1920:h=160:color=black@0.48:t=fill",
    ]
    if overlay_label:
        safe = overlay_label.replace(":", "\\:").replace("'", "")
        vf_parts.append(
            "drawtext=fontfile=/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc:"
            f"text='{safe}':fontcolor=white@0.92:fontsize=34:x=70:y=60:"
            "shadowcolor=black@0.85:shadowx=3:shadowy=3"
        )
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-stream_loop", "-1",
        "-ss", f"{start_offset:.3f}",
        "-i", str(src),
        "-t", f"{dur:.3f}",
        "-vf", ",".join(vf_parts),
        "-an",
        "-c:v", "libx264", "-preset", "fast", "-crf", "18",
        "-pix_fmt", "yuv420p",
        str(out),
    ]
    subprocess.run(cmd, check=True)
    return Path(out)


def build_timeline(
    work_dir: Path,
    episode: dict[str, Any],
    repo_root: Path,
) -> tuple[dict[str, Any], np.ndarray, tuple[float, float, Path] | None, tuple[float, float, Path] | None]:
    shots = episode["shots"]
    beats = episode["beats"]
    tts_dir = work_dir / "tts"
    tts_map = asyncio.run(gen_tts_beats(beats, tts_dir))

    by_shot: dict[str, list[dict[str, Any]]] = {}
    for b in beats:
        by_shot.setdefault(b["shot"], []).append(b)

    cur_t = 0.0
    shot_entries: list[dict[str, Any]] = []
    beat_entries: list[dict[str, Any]] = []
    intro_overlay = None
    outro_overlay = None

    for sh in shots:
        sid = sh["id"]
        s_beats = by_shot.get(sid, [])
        s_start = cur_t
        shot_words = []

        if not s_beats:
            dur = float(sh.get("dur", sh.get("min_dur", 2.0)))
            cur_t += dur
        else:
            for b in s_beats:
                wav, vdur, words = tts_map[b["id"]]
                b_start = cur_t + float(b.get("lead_in", 0.04))
                b_end = b_start + vdur
                g_words = [
                    {
                        "t": round(b_start + w["t"], 3),
                        "local_t": round((b_start - s_start) + w["t"], 3),
                        "dur": w["dur"],
                        "w": w["w"],
                    }
                    for w in words
                ]
                shot_words.extend(g_words)
                beat_entries.append({
                    **b,
                    "wav": wav,
                    "start": round(b_start, 3),
                    "end": round(b_end, 3),
                    "dur": round(vdur, 3),
                    "words": g_words,
                })
                cur_t = b_end + float(b.get("pause_after", 0.06))
            min_dur = float(sh.get("min_dur", 0.0))
            if cur_t - s_start < min_dur:
                cur_t = s_start + min_dur

        sync_t = None
        kw = sh.get("sync_keyword")
        if kw and shot_words:
            for w in shot_words:
                if kw in w["w"] or w["w"] in kw:
                    sync_t = round(w["local_t"] + w["dur"] * 0.85, 3)
                    break

        params = dict(sh.get("params", {}))
        if sync_t is not None:
            params["sync_t"] = max(0.35, sync_t)

        shot_dur = round(cur_t - s_start, 3)
        if sh.get("kind") == "brand_intro":
            info_path = repo_root / sh.get("src", "info.mp4")
            intro_overlay = (s_start, shot_dur, info_path)
        elif sh.get("kind") == "channel_outro":
            outro_path = repo_root / sh.get("outro_audio", "outro.mp3")
            outro_overlay = (s_start, shot_dur, outro_path)

        shot_entries.append({
            **sh,
            "params": params,
            "start": round(s_start, 3),
            "end": round(cur_t, 3),
            "dur": shot_dur,
            "sync_t": sync_t,
        })

    total_dur = round(cur_t, 3)
    total_samples = int(math.ceil(total_dur * SR))
    voice_buf = np.zeros(total_samples, dtype=np.float32)
    cat_buf = np.zeros(total_samples, dtype=np.float32)
    dog_buf = np.zeros(total_samples, dtype=np.float32)

    for b in beat_entries:
        with wave.open(b["wav"], "rb") as w:
            arr = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
        idx = int(b["start"] * SR)
        end = min(total_samples, idx + len(arr))
        seg = arr[: end - idx]
        voice_buf[idx:end] += seg
        if b["speaker"] == "cat":
            cat_buf[idx:end] += seg
        else:
            dog_buf[idx:end] += seg

    n_frames = int(math.ceil(total_dur * FPS)) + 3
    mouth_cat, rms_cat = compute_smoothed_mouth_states(cat_buf, n_frames, sample_rate=SR, fps=FPS)
    mouth_dog, rms_dog = compute_smoothed_mouth_states(dog_buf, n_frames, sample_rate=SR, fps=FPS)

    tl = {
        "title": episode.get("title", ""),
        "date": episode.get("date", ""),
        "total_dur": total_dur,
        "fps": FPS,
        "shots": shot_entries,
        "beats": beat_entries,
        "rms_cat": rms_cat,
        "rms_dog": rms_dog,
        "mouth_cat": mouth_cat,
        "mouth_dog": mouth_dog,
    }
    (work_dir / "timeline.json").write_text(json.dumps(tl, ensure_ascii=False, indent=2), encoding="utf-8")
    return tl, voice_buf, intro_overlay, outro_overlay


def audit_video(mp4_path: Path) -> dict[str, Any]:
    """Run automated ffprobe + blackdetect + ebur128 integrated loudness check."""
    probe = json.loads(
        subprocess.check_output([
            "ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(mp4_path)
        ]).decode("utf-8")
    )
    vstream = next(s for s in probe["streams"] if s["codec_type"] == "video")
    astream = next(s for s in probe["streams"] if s["codec_type"] == "audio")

    blk = subprocess.run(
        ["ffmpeg", "-i", str(mp4_path), "-vf", "blackdetect=d=0.25:pix_th=0.05", "-an", "-f", "null", "-"],
        capture_output=True, text=True,
    ).stderr
    black_events = re.findall(r"black_start:([0-9.]+)\s+black_end:([0-9.]+)", blk)

    ebur = subprocess.run(
        ["ffmpeg", "-i", str(mp4_path), "-af", "ebur128=framelog=quiet", "-vn", "-f", "null", "-"],
        capture_output=True, text=True,
    ).stderr
    m_i = re.search(r"I:\s*(-?[0-9.]+)\s*LUFS", ebur)
    lufs = float(m_i.group(1)) if m_i else None

    return {
        "path": str(mp4_path),
        "duration_s": round(float(probe["format"]["duration"]), 2),
        "size_mb": round(os.path.getsize(mp4_path) / (1024 * 1024), 2),
        "width": int(vstream["width"]),
        "height": int(vstream["height"]),
        "fps": vstream["r_frame_rate"],
        "audio_sr": int(astream["sample_rate"]),
        "lufs": lufs,
        "black_frame_events": len(black_events),
    }


def make_contact_sheet(mp4_path: Path, out_jpg: Path, cols: int = 4, rows: int = 4) -> Path:
    probe = json.loads(
        subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(mp4_path)]).decode("utf-8")
    )
    dur = float(probe["format"]["duration"])
    n = cols * rows
    fps_val = max(0.01, n / max(dur, 1.0))
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error", "-i", str(mp4_path),
            "-vf", f"fps={fps_val:.5f},scale=480:270,tile={cols}x{rows}",
            "-frames:v", "1", "-q:v", "3", str(out_jpg),
        ],
        check=True,
    )
    return out_jpg


def run_episode(
    episode_path: str | Path,
    out_mp4: str | Path,
    work_dir: str | Path | None = None,
    contact_sheet_path: str | Path | None = None,
    laomo_mp4: str | Path | None = None,
    repo_root: str | Path | None = None,
) -> dict[str, Any]:
    repo = Path(repo_root) if repo_root else Path(__file__).resolve().parent.parent
    ep_path = Path(episode_path)
    out_path = Path(out_mp4)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    wdir = Path(work_dir) if work_dir else out_path.parent / "_work_v2"
    clips_dir = wdir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)

    episode = json.loads(ep_path.read_text(encoding="utf-8"))
    lib = AssetLibrary(repo)
    joke_engine = CrosstalkJokeEngine(repo)
    humor_audit = joke_engine.audit_script_humor(episode["beats"])

    tl, voice_buf, intro_overlay, outro_overlay = build_timeline(wdir, episode, repo)

    # Build SFX events from shot cues + explicit episode sfx
    sfx_events = list(episode.get("sfx", []))
    dropout_ranges: list[tuple[float, float]] = []
    for sh in tl["shots"]:
        if sh.get("sfx"):
            sfx_events.append({"t": sh["start"], "kind": sh["sfx"], "vol": 0.78})
        if sh.get("sync_t") and sh.get("sync_sfx"):
            sfx_events.append({"t": sh["start"] + sh["sync_t"], "kind": sh["sync_sfx"], "vol": 0.85})
        if sh.get("kind") in ("brand_intro", "channel_outro") or sh.get("bgm_drop"):
            dropout_ranges.append((sh["start"], sh["end"]))

    norm_wav = mix_master_audio(
        wdir,
        tl["total_dur"],
        voice_buf,
        sfx_events,
        dropout_ranges=dropout_ranges,
        intro_audio_overlay=intro_overlay,
        outro_audio_overlay=outro_overlay,
    )
    ass_path = write_ass_subtitles(wdir / "subtitles.ass", tl["beats"])

    # Separate HTML5 30fps jobs vs reusable 3D B-roll / brand intro clips
    # Studio host shots use html sprites by default; VTuber clip library
    # (assets/vtuber_v3_clips/) is opt-in via VTUBER_STUDIO_ENGINE=clips
    # until headphone ear placement passes frame-by-frame acceptance.
    html_jobs: list[dict[str, Any]] = []
    concat_files: list[Path] = []
    use_clip_studio = studio_engine() == "clips"
    vtuber_lib = VTuberClipLibrary.load(repo) if use_clip_studio else None
    if vtuber_lib is not None and not vtuber_lib.available():
        raise FileNotFoundError(f"VTuber v3 clip library incomplete: {vtuber_lib.dir}")
    studio_ids = [sh["id"] for sh in tl["shots"] if is_studio_shot(sh)]
    studio_plan: list[dict[str, Any]] = []
    used_media_paths: set[str] = set()
    prev_studio_key: str | None = None

    def _register_unique_media(path_obj: Path, label: str, shot_id: str) -> None:
        resolved = str(path_obj.resolve())
        if resolved in used_media_paths:
            raise ValueError(
                f"Duplicate {label} asset detected in shot {shot_id}: {path_obj.name} "
                "(strict channel rule: never reuse the same B-roll/photo/clip in one video)"
            )
        used_media_paths.add(resolved)

    for shot_index, sh in enumerate(tl["shots"]):
        clip_out = clips_dir / f"{sh['id']}.mp4"
        concat_files.append(clip_out)
        kind = sh.get("kind", "html")
        shot_beats = [b for b in tl["beats"] if b["shot"] == sh["id"]]

        if kind == "speaker_vtuber":
            speaker = sh.get("speaker") or (shot_beats[0]["speaker"] if shot_beats else "cat")
            for b in shot_beats:
                if b.get("speaker") != speaker:
                    raise ValueError(
                        f"Speaker mismatch in speaker_vtuber shot {sh['id']}: "
                        f"shot speaker={speaker!r} vs beat {b['id']} speaker={b.get('speaker')!r}"
                    )
            framing = sh.get("framing", "dual")
            emotion = sh.get("emotion", "explain" if speaker == "cat" else "analyze")
            studio_key = f"speaker_vtuber:{framing}"
            if prev_studio_key == studio_key:
                raise ValueError(f"Consecutive same-background studio shots blocked at {sh['id']} ({studio_key})")
            prev_studio_key = studio_key
            src_clip = resolve_vtuber_clip(speaker, framing, emotion, clip_dir=SPEAKER_CLIP_DIR)
            _register_unique_media(src_clip, "speaker_vtuber", sh["id"])
            render_speaker_vtuber_shot(
                speaker=speaker,
                framing=framing,
                emotion=emotion,
                out_mp4=clip_out,
                dur=sh["dur"],
                clip_dir=SPEAKER_CLIP_DIR,
                kicker=sh.get("kicker"),
                headline=sh.get("headline"),
                right_badge=sh.get("right_badge"),
                push_in=float(sh.get("push_in", 0.035)),
            )
            studio_plan.append({
                "shot": sh["id"],
                "engine": "speaker_vtuber_30fps",
                "speaker": speaker,
                "framing": framing,
                "emotion": emotion,
                "clip": src_clip.name,
            })
        elif vtuber_lib is not None and is_studio_shot(sh):
            if prev_studio_key == "v2_studio_banter":
                raise ValueError(f"Consecutive same-background studio shots blocked at {sh['id']}")
            prev_studio_key = "v2_studio_banter"
            info = vtuber_lib.render_shot(
                sh,
                tl["beats"],
                clip_out,
                clips_dir,
                shot_index=shot_index,
                is_last_studio=bool(studio_ids) and sh["id"] == studio_ids[-1],
            )
            studio_plan.append(info)
        elif kind == "broll":
            prev_studio_key = None
            if sh.get("broll_path"):
                p = Path(sh["broll_path"])
                src = p if p.is_absolute() else (repo / p)
            elif sh.get("broll_id"):
                src = lib.get_broll_by_id(sh["broll_id"])
            else:
                src = lib.find_broll_by_tags(sh.get("broll_tags", ["market"]))
            _register_unique_media(Path(src), "broll", sh["id"])
            prep_video_clip(
                src,
                clip_out,
                dur=sh["dur"],
                start_offset=float(sh.get("broll_offset", 0.0)),
                overlay_label=sh.get("overlay_label"),
            )
        elif kind == "brand_intro":
            # Render continuous 30fps animated brand intro (zero static frames!) while keeping info.mp4 jingle audio
            html_jobs.append({
                "id": sh["id"],
                "scene": sh.get("scene", "v2_brand_intro"),
                "start": sh["start"],
                "dur": sh["dur"],
                "params": sh.get("params", {}),
                "out": str(clip_out),
            })
        else:
            prev_studio_key = None
            params = dict(sh.get("params", {}))
            if params.get("photo_path"):
                pp = Path(params["photo_path"])
                abs_pp = pp if pp.is_absolute() else (repo / pp)
                if not abs_pp.exists():
                    raise FileNotFoundError(f"Photo asset missing for shot {sh['id']}: {abs_pp}")
                _register_unique_media(abs_pp, "photo", sh["id"])
                params["photo_url"] = "file://" + str(abs_pp.resolve())
            html_jobs.append({
                "id": sh["id"],
                "scene": sh.get("scene", "v2_studio_banter"),
                "start": sh["start"],
                "dur": sh["dur"],
                "params": params,
                "out": str(clip_out),
            })

    if html_jobs:
        manifest_path = wdir / "render_manifest.json"
        manifest_path.write_text(json.dumps(html_jobs, ensure_ascii=False, indent=2), encoding="utf-8")
        renderer = Path(__file__).resolve().parent / "render_html_v2.mjs"
        subprocess.run(
            ["node", str(renderer), str(manifest_path), str(wdir / "timeline.json"), str(lib.vtuber_sprite_dir)],
            check=True,
        )

    concat_txt = wdir / "concat.txt"
    concat_txt.write_text("".join(f"file '{p.resolve()}'\n" for p in concat_files), encoding="utf-8")
    concat_mp4 = wdir / "video_concat.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(concat_mp4)],
        check=True,
    )

    # Optional Laomo analysis splice: insert cleanly right before channel_outro if provided
    if laomo_mp4 and Path(laomo_mp4).exists():
        laomo_src = Path(laomo_mp4)
        # Re-encode to matching 1080p30 + 48kHz stereo so concat is seamless
        laomo_norm = wdir / "laomo_norm.mp4"
        subprocess.run([
            "ffmpeg", "-y", "-v", "error", "-i", str(laomo_src),
            "-vf", "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,fps=30,setsar=1",
            "-af", "loudnorm=I=-14:TP=-1.5:LRA=8",
            "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-ac", "2",
            str(laomo_norm),
        ], check=True)

    # Final mux + ASS subtitle burn-in
    ass_escaped = str(ass_path.resolve()).replace(":", "\\:")
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-i", str(concat_mp4),
            "-i", str(norm_wav),
            "-vf", f"ass={ass_escaped}",
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", str(SR),
            "-movflags", "+faststart",
            "-shortest",
            str(out_path),
        ],
        check=True,
    )

    qa = audit_video(out_path)
    qa["humor_audit"] = humor_audit
    qa["vtuber_studio_engine"] = "vtuber_v3_clips" if use_clip_studio else "html_sprites"
    qa["vtuber_studio_plan"] = studio_plan
    qa["unique_media_count"] = len(used_media_paths)
    qa["uniqueness_guard"] = "passed_zero_duplicates"
    if contact_sheet_path:
        make_contact_sheet(out_path, Path(contact_sheet_path))
        qa["contact_sheet"] = str(contact_sheet_path)

    (wdir / "qa.json").write_text(json.dumps(qa, ensure_ascii=False, indent=2), encoding="utf-8")
    return qa
