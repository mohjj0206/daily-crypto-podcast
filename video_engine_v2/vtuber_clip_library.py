"""Approved 30fps AI-animated VTuber clip library stitcher for 幣圈報報.

Uses the channel-owner-approved 「以太喵（左）× 比特汪（右）」 30fps cartoon-fluid duo clips in
``assets/vtuber_v3_clips/`` (generated from the locked-camera anchor plate
``anchor_duo_studio.png``). Studio shots are rendered by stitching these real animated clips
instead of pasting 2D mouth/pose sprites, so GitHub Actions needs no Grok Bot runtime compute.

Duration matching: a segment shorter than its clip is trimmed; a longer segment is extended
with a forward/reverse *boomerang* (turnaround duplicate frames dropped) so every join is
frame-continuous. All clips start on the same anchor plate, so switching clips between beats
is visually seamless. Output frame count is exactly ``round(duration * 30)``.
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

FPS = 30
WIDTH = 1920
HEIGHT = 1080
FONT_BOLD = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"

DEFAULT_LIBRARY_REL = Path("assets") / "vtuber_v3_clips"

# Shot scenes that are "studio" host shots rendered with the clip library by default.
STUDIO_SCENES = {"v2_studio_banter", "v2_studio", "studio", "vtuber_studio"}
# Retired TV no-signal / SMPTE colour-bar gag scenes: always replaced by a studio clip shot.
RETIRED_GAG_SCENES = {"v2_color_bars", "color_bars", "smpte_bars", "no_signal", "tv_static"}
STUDIO_KINDS = {"studio", "vtuber_clip", "vtuber_studio"}

# Cue keyword -> clip id (English + Traditional Chinese narration cues), checked in order.
CUE_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("outro_wave", ("outro", "goodbye", "bye", "farewell", "subscribe", "wave", "明天見", "掰掰", "再見", "訂閱", "小鈴鐺", "下次見")),
    ("intro_welcome", ("intro", "welcome", "greeting", "opening", "hello", "歡迎", "哈囉", "大家好", "開場")),
    ("roast_laugh", ("roast", "laugh", "joke", "cold_joke", "crosstalk", "smirk", "tease", "punchline",
                     "吐槽", "冷笑話", "相聲", "笑", "他喵的")),
    ("shocked_react", ("shock", "surprise", "surprised", "disbelief", "alert", "skeptic", "驚", "傻眼", "居然", "竟然", "嚇")),
    ("celebrate_cheer", ("celebrate", "cheer", "hype", "bullish", "pump", "excited", "暴漲", "大漲", "衝破", "新高", "歡呼", "噴出")),
    ("explain_think", ("explain", "analysis", "data", "point", "think", "thinking", "focus", "deep_dive", "解說", "分析", "指標", "數據", "重點")),
]

POSE_TO_CLIP = {
    "smirk_roast": "roast_laugh",
    "shrug_roast": "roast_laugh",
    "shocked_lean": "shocked_react",
    "react_surprise": "shocked_react",
    "point_explain": "explain_think",
    "point_emphasis": "explain_think",
    "thinking_chin": "explain_think",
    "excited_pump": "celebrate_cheer",
}


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def studio_engine() -> str:
    """Return studio renderer: ``html`` default; ``clips`` opt-in (VTUBER_STUDIO_ENGINE=clips)
    until clip headphone ear placement passes frame-by-frame acceptance."""
    val = (os.environ.get("VTUBER_STUDIO_ENGINE") or "html").strip().lower()
    return "clips" if val in {"clips", "clip", "v3"} else "html"


def is_studio_shot(shot: dict[str, Any]) -> bool:
    kind = str(shot.get("kind", "html"))
    scene = str(shot.get("scene") or "")
    if scene in RETIRED_GAG_SCENES:
        return True
    if kind in STUDIO_KINDS:
        return True
    if kind in ("broll", "brand_intro", "channel_outro"):
        return False
    return scene in STUDIO_SCENES


@dataclass
class Clip:
    id: str
    path: Path
    frames: int
    duration: float
    beat_tags: list[str] = field(default_factory=list)
    speaker_emphasis: str = "duo"
    speakers: list[str] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class Segment:
    clip_id: str
    frames: int
    beat_id: str | None = None
    speaker: str | None = None
    reason: str = ""


class VTuberClipLibrary:
    def __init__(self, library_dir: str | Path | None = None, repo_root: str | Path | None = None) -> None:
        root = Path(repo_root) if repo_root else _repo_root()
        self.dir = Path(library_dir) if library_dir else root / DEFAULT_LIBRARY_REL
        self.manifest_path = self.dir / "manifest.json"
        self.manifest: dict[str, Any] = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        self.clips: dict[str, Clip] = {}
        for c in self.manifest.get("clips", []):
            self.clips[c["id"]] = Clip(
                id=c["id"],
                path=self.dir / c["file"],
                frames=int(c.get("frames") or round(float(c["duration"]) * FPS)),
                duration=float(c["duration"]),
                beat_tags=[str(t).lower() for t in c.get("beat_tags", [])],
                speaker_emphasis=str(c.get("speaker_emphasis", "duo")),
                speakers=list(c.get("speakers", [])),
                meta=c,
            )

    @classmethod
    def load(cls, repo_root: str | Path | None = None) -> "VTuberClipLibrary":
        return cls(repo_root=repo_root)

    @property
    def anchor_image(self) -> Path:
        return self.dir / self.manifest.get("anchor_image", "anchor_duo_studio.png")

    def available(self) -> bool:
        return self.anchor_image.is_file() and bool(self.clips) and all(c.path.is_file() for c in self.clips.values())

    # ------------------------------------------------------------------ selection
    def _cue_from_text(self, text: str | None) -> str | None:
        if not text:
            return None
        t = str(text).lower()
        for clip_id, kws in CUE_KEYWORDS:
            if any(k in t for k in kws):
                return clip_id
        return None

    def select_clip(
        self,
        cue: str | None = None,
        speaker: str | None = None,
        text: str | None = None,
        poses: Iterable[str] | None = None,
        shot_index: int | None = None,
        is_last_studio: bool = False,
    ) -> tuple[str, str]:
        """Pick the clip id for a narration beat. Returns (clip_id, reason)."""
        if cue:
            c = str(cue).lower().strip()
            if c in self.clips:
                return c, f"explicit:{c}"
            for cid, clip in self.clips.items():
                if c in clip.beat_tags:
                    return cid, f"tag:{c}"
            hit = self._cue_from_text(c)
            if hit:
                return hit, f"cue:{c}"
        hit = self._cue_from_text(text)
        if hit:
            return hit, "text"
        for p in poses or []:
            if p in POSE_TO_CLIP:
                return POSE_TO_CLIP[p], f"pose:{p}"
        if is_last_studio:
            return "outro_wave", "last_studio_shot"
        if shot_index is not None and shot_index <= 1:
            return "intro_welcome", "early_shot"
        spk = (speaker or "").lower()
        if spk == "dog":
            return "roast_laugh", "speaker:dog"
        return "explain_think", f"speaker:{spk or 'duo'}"

    # ------------------------------------------------------------------ planning
    def plan_segments(
        self,
        shot: dict[str, Any],
        beats: list[dict[str, Any]] | None = None,
        shot_index: int | None = None,
        is_last_studio: bool = False,
    ) -> list[Segment]:
        """Split a studio shot into per-beat segments whose frames sum to round(shot.dur*30)."""
        total = max(1, int(round(float(shot["dur"]) * FPS)))
        params = shot.get("params") or {}
        explicit = shot.get("vtuber_clip") or params.get("vtuber_clip")
        poses = [p for p in (params.get("cat_pose"), params.get("dog_pose"), params.get("pose")) if p]
        beats = [b for b in (beats or []) if b.get("shot", shot.get("id")) == shot.get("id")]

        if explicit or not beats:
            speakers = {b.get("speaker") for b in beats}
            spk = "duo" if len(speakers) > 1 else (next(iter(speakers)) if speakers else None)
            cue = explicit or shot.get("emotion") or params.get("emotion") or params.get("mood_cue")
            text = " ".join(
                [str(params.get("kicker", "")), str(params.get("headline", ""))]
                + [str(b.get("text", "")) for b in beats]
            )
            cid, why = self.select_clip(cue, spk, text, poses, shot_index, is_last_studio)
            return [Segment(cid, total, None, spk, why)]

        s_start = float(shot.get("start", 0.0))
        segs: list[Segment] = []
        prev_end = 0
        for i, b in enumerate(beats):
            last = i == len(beats) - 1
            if last:
                end_f = total
            else:
                nxt = beats[i + 1]
                end_f = int(round((float(nxt["start"]) - s_start) * FPS))
            end_f = max(prev_end, min(total, end_f))
            cue = b.get("vtuber_clip") or b.get("emotion") or b.get("mood")
            text = " ".join(str(b.get(k, "")) for k in ("text", "sub", "tts"))
            if i == 0:
                text = " ".join([str(params.get("kicker", "")), str(params.get("headline", "")), text])
            cid, why = self.select_clip(
                cue, b.get("speaker"), text, poses if i == 0 else None,
                shot_index if i == 0 else None, is_last_studio and last,
            )
            segs.append(Segment(cid, end_f - prev_end, b.get("id"), b.get("speaker"), why))
            prev_end = end_f

        merged: list[Segment] = []
        for s in segs:
            if s.frames <= 0:
                continue
            if merged and merged[-1].clip_id == s.clip_id:
                merged[-1].frames += s.frames
                continue
            merged.append(s)
        if not merged:
            merged = [Segment("explain_think", total, None, None, "fallback")]
        return merged

    # ------------------------------------------------------------------ stitching
    @staticmethod
    def boomerang_indices(n: int, target: int) -> list[int]:
        """Frame indices for trimming / boomerang extension of an n-frame clip to target frames."""
        if n <= 0:
            raise ValueError("clip has no frames")
        if target <= n:
            return list(range(max(0, target)))
        if n == 1:
            return [0] * target
        cycle = list(range(n)) + list(range(n - 2, 0, -1))  # forward + reverse, no duplicate turns
        out: list[int] = []
        while len(out) < target:
            out.extend(cycle)
        return out[:target]

    def _ensure_boomerang(self, clip: Clip, work_dir: Path) -> Path:
        out = work_dir / f"_boomerang_{clip.id}.mp4"
        if out.is_file():
            return out
        n = clip.frames
        # forward [0..n-1] + reversed interior [n-2..1] => cycle of 2n-2 frames, continuous joins
        fc = (
            f"[0:v]fps={FPS},setpts=PTS-STARTPTS,split[f][r];"
            f"[r]reverse,trim=start_frame=1:end_frame={n - 1},setpts=PTS-STARTPTS[rv];"
            f"[f][rv]concat=n=2:v=1,format=yuv420p[v]"
        )
        subprocess.run([
            "ffmpeg", "-y", "-v", "error", "-i", str(clip.path),
            "-filter_complex", fc, "-map", "[v]", "-an",
            "-c:v", "libx264", "-preset", "fast", "-crf", "14", "-pix_fmt", "yuv420p",
            "-r", str(FPS), str(out),
        ], check=True)
        return out

    def _render_segment(self, seg: Segment, out: Path, work_dir: Path) -> Path:
        clip = self.clips[seg.clip_id]
        base = "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,setsar=1,fps=30"
        if seg.frames <= clip.frames:
            src, loop = clip.path, False
        else:
            src, loop = self._ensure_boomerang(clip, work_dir), True
        cmd = ["ffmpeg", "-y", "-v", "error"]
        if loop:
            cmd += ["-stream_loop", "-1"]
        cmd += [
            "-i", str(src), "-map", "0:v:0", "-vf", base,
            "-frames:v", str(seg.frames), "-an",
            "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p",
            "-r", str(FPS), "-video_track_timescale", "15360", str(out),
        ]
        subprocess.run(cmd, check=True)
        return out

    @staticmethod
    def _drawtext(text: str, work_dir: Path, name: str, size: int, color: str, y: int, border: int) -> str | None:
        text = (text or "").strip()
        if not text or not Path(FONT_BOLD).exists():
            return None
        tf = work_dir / f"{name}.txt"
        tf.write_text(text, encoding="utf-8")
        safe = str(tf.resolve()).replace("\\", "/").replace(":", "\\:").replace("'", "")
        return (
            f"drawtext=fontfile={FONT_BOLD}:textfile='{safe}':expansion=none:fontsize={size}:"
            f"fontcolor={color}:borderw={border}:bordercolor=black@0.9:x=(w-text_w)/2:y={y}:"
            "shadowcolor=black@0.6:shadowx=3:shadowy=3"
        )

    def render_shot(
        self,
        shot: dict[str, Any],
        beats: list[dict[str, Any]] | None,
        out: str | Path,
        work_dir: str | Path,
        shot_index: int | None = None,
        is_last_studio: bool = False,
        overlays: bool = True,
    ) -> dict[str, Any]:
        """Render one studio shot to ``out`` with exactly round(dur*30) frames."""
        out = Path(out)
        wdir = Path(work_dir) / f"vtuber_{shot.get('id', 'shot')}"
        wdir.mkdir(parents=True, exist_ok=True)
        plan = self.plan_segments(shot, beats, shot_index, is_last_studio)
        parts: list[Path] = []
        for i, seg in enumerate(plan):
            parts.append(self._render_segment(seg, wdir / f"seg{i:02d}_{seg.clip_id}.mp4", wdir))

        if len(parts) == 1:
            joined = parts[0]
        else:
            lst = wdir / "segs.txt"
            lst.write_text("".join(f"file '{p.resolve()}'\n" for p in parts), encoding="utf-8")
            joined = wdir / "joined.mp4"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                            "-c", "copy", str(joined)], check=True)

        total = sum(s.frames for s in plan)
        params = shot.get("params") or {}
        vf: list[str] = []
        if overlays:
            retired = str(shot.get("scene")) in RETIRED_GAG_SCENES
            kicker = params.get("kicker") or (params.get("stamp") if retired else None)
            headline = params.get("headline")
            d1 = self._drawtext(str(kicker or ""), wdir, "kicker", 34, params.get("kicker_color") or "#38bdf8", 40, 3)
            d2 = self._drawtext(str(headline or ""), wdir, "headline", 70, "white", 84, 8)
            vf += [d for d in (d1, d2) if d]
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(joined), "-map", "0:v:0"]
        if vf:
            cmd += ["-vf", ",".join(vf)]
        cmd += ["-c:v", "libx264", "-preset", "fast", "-crf", "17",
                "-frames:v", str(total), "-an", "-pix_fmt", "yuv420p", "-r", str(FPS),
                "-video_track_timescale", "15360", str(out)]
        subprocess.run(cmd, check=True)
        return {
            "shot": shot.get("id"),
            "engine": "vtuber_v3_clips",
            "frames": total,
            "segments": [dict(seg.__dict__) for seg in plan],
        }


def probe_frames(path: str | Path) -> int:
    raw = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames",
        "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", str(path),
    ]).decode().strip()
    return int(raw.split(",")[0])
