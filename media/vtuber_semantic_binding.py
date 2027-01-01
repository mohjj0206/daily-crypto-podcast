#!/usr/bin/env python3
"""Semantic VTuber binding for 幣圈報報 (all series).

Ported from the verified 「防詐騙宣導」第一集重做版
(``/workspace/anti_scam_ep01/engine_parts.py`` + ``shot_plan.py``), which the
channel owner approved on 2026-12-28.

Rules enforced here
-------------------
1. One spoken line -> ONE explicitly bound, visually verified clip whose
   speaker and emotion match that line.
2. NO automatic multi-clip rotation / chaining / round-robin. The retired
   ``HOST_FOLLOW`` table + ``host_chain()`` concatenated "follow-up" clips of
   other emotions (e.g. ``dog_warn -> dual_dog_warn -> dog_analyze``) whenever a
   line ran longer than its clip, so the host animation changed regardless of
   what was being said.
3. A line longer than its clip is extended by seamless ping-pong (forward,
   then reverse, turnaround duplicate frames dropped) of the SAME clip.
4. A clip may change inside one line ONLY when the script declares an explicit
   time-coded tone shift: ``[(clip, seg_dur, ss), ...]``.
5. Never trust filenames: see ``VERIFIED_CLIP_MANIFEST``.
"""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

FPS = 30
REPO_ROOT = Path(__file__).resolve().parent.parent

# Automatic chaining is retired. Kept as an explicit, empty constant so any
# legacy import of a follow table resolves to "no follow-ups".
HOST_FOLLOW: dict[str, list[str]] = {}
AUTO_CLIP_ROTATION_ENABLED = False

# ---------------------------------------------------------------------------
# Visually verified clip manifest (frame audit, 2026-12-28)
# ---------------------------------------------------------------------------
# Filenames are NOT reliable. Always check this manifest (or re-audit frames)
# before binding a clip to a line.
VERIFIED_CLIP_MANIFEST: dict[str, dict[str, Any]] = {
    "assets/vtuber_speaker_bound_clips/dog_solo_warn.mp4": {
        "speaker": "dog",
        "framing": "solo",
        "filename_claims": "warn",
        "visual_truth": (
            "Neutral/serious only at the start; from about 3s 比特汪 SMILES and raises a "
            "waving paw (friendly wave). Deceptive filename."
        ),
        "serious_warning_ok": False,
        "use_instead_for_serious_warning": "assets/vtuber_speaker_bound_clips/dual_dog_talks_warn.mp4",
        "allowed_for": ("friendly_wave", "light_greeting"),
    },
    "assets/vtuber_speaker_bound_clips/dual_dog_talks_warn.mp4": {
        "speaker": "dog",
        "framing": "dual",
        "filename_claims": "warn",
        "visual_truth": (
            "比特汪 talks with a stern expression and furrowed brows for the whole clip, "
            "no waving; 以太喵 listens calmly. Genuine serious-warning clip."
        ),
        "serious_warning_ok": True,
        "allowed_for": ("serious_warning", "warning", "warn", "damage_control", "secondary_scam_warning"),
    },
}

# --- Newly created 2026-12-27 animations (visually audited via contact sheets, 2026-12-28) ---
# Style families (do NOT mix families inside one continuous host shot; a hard cut
# between families changes background, framing and resolution):
#   "v3_solo_oval"  : 1280x720, ONE host centred in a gold oval frame on dark-blue
#                     curtains with warm bokeh. Upscale to 1920x1080 when compositing.
#   "duo_studio"    : 1920x1080, 以太喵 (left) + 比特汪 (right) at the studio desk with
#                     mics; same set as assets/vtuber_v3_clips and speaker_bound dual clips.
V3_SOLO_STYLE = "v3_solo_oval"
DUO_STUDIO_STYLE = "duo_studio"

NEW_2026_12_27_CLIPS: dict[str, dict[str, Any]] = {
    "assets/vtuber_v3/woof_v3_talk_serious_analysis.mp4": {
        "created": "2026-12-27", "speaker": "dog", "framing": "solo", "style": V3_SOLO_STYLE,
        "duration_s": 11.333, "resolution": "1280x720",
        "visual_truth": "比特汪 serious and focused throughout, small talking mouth, paw near chest; no smile, no wave.",
        "mouth_state": "talking", "verified_emotions": ("serious_analysis", "deep_explain", "serious_warning_soft"),
        "avoid_for": ("joke", "hype", "cheerful_cta"),
    },
    "assets/vtuber_v3/woof_v3_talk_shocked_drama.mp4": {
        "created": "2026-12-27", "speaker": "dog", "framing": "solo", "style": V3_SOLO_STYLE,
        "duration_s": 4.867, "resolution": "1280x720",
        "visual_truth": "Starts smiling (~0-0.5s), shocked open mouth with raised paw around 1-2s, returns to a smile by ~3s. Mixed within the clip.",
        "mouth_state": "talking", "verified_emotions": ("shocked_drama",),
        "avoid_for": ("serious_warning",), "note": "Short 4.87s clip; ping-pong replays the smile/shock cycle.",
    },
    "assets/vtuber_v3/woof_v3_talk_confident.mp4": {
        "created": "2026-12-27", "speaker": "dog", "framing": "solo", "style": V3_SOLO_STYLE,
        "duration_s": 11.933, "resolution": "1280x720",
        "visual_truth": "比特汪 smiling and talking confidently with open-paw gestures; friendly, not stern.",
        "mouth_state": "talking", "verified_emotions": ("confident", "excited", "setup_storytelling"),
        "avoid_for": ("serious_warning",),
    },
    "assets/vtuber_v3/woof_v3_talk_cheerful_laugh.mp4": {
        "created": "2026-12-27", "speaker": "dog", "framing": "solo", "style": V3_SOLO_STYLE,
        "duration_s": 11.933, "resolution": "1280x720",
        "visual_truth": "比特汪 cheerful smile/laugh, open mouth, light gestures.",
        "mouth_state": "talking", "verified_emotions": ("cheerful_laugh", "warm_cta", "punchline_laugh"),
        "avoid_for": ("serious_warning", "shock_crisis"),
    },
    "assets/vtuber_v3/woof_v3_listen_nod.mp4": {
        "created": "2026-12-27", "speaker": "dog", "framing": "solo", "style": V3_SOLO_STYLE,
        "duration_s": 11.100, "resolution": "1280x720",
        "visual_truth": "Mouth closed, gentle calm smile, small nods. Listening, not speaking.",
        "mouth_state": "closed_listening", "verified_emotions": ("listen_nod", "listening"),
        "avoid_for": ("talking lines by 比特汪",),
    },
    "assets/vtuber_v3/meow_v3_talk_serious_warning.mp4": {
        "created": "2026-12-27", "speaker": "cat", "framing": "solo", "style": V3_SOLO_STYLE,
        "duration_s": 5.967, "resolution": "1280x720",
        "visual_truth": "以太喵 stern with furrowed brows and narrowed eyes throughout; serious talking mouth.",
        "mouth_state": "talking", "verified_emotions": ("serious_warning", "warning_skepticism"),
        "avoid_for": ("joke", "cheerful_cta"),
    },
    "assets/vtuber_v3/meow_v3_talk_shocked_roast.mp4": {
        "created": "2026-12-27", "speaker": "cat", "framing": "solo", "style": V3_SOLO_STYLE,
        "duration_s": 11.333, "resolution": "1280x720",
        "visual_truth": "Skeptical/serious at start, shocked open mouth with pointing around 2-3.5s, brief smile/laugh mid-clip, back to skeptical. Mixed.",
        "mouth_state": "talking", "verified_emotions": ("shocked_roast", "roast_sarcasm"),
        "avoid_for": ("serious_warning",),
    },
    "assets/vtuber_v3/meow_v3_talk_excited.mp4": {
        "created": "2026-12-27", "speaker": "cat", "framing": "solo", "style": V3_SOLO_STYLE,
        "duration_s": 5.700, "resolution": "1280x720",
        "visual_truth": "以太喵 smiling, upbeat talking, lively gestures.",
        "mouth_state": "talking", "verified_emotions": ("excited", "welcome_hook"),
        "avoid_for": ("serious_warning",),
    },
    "assets/vtuber_v3/meow_v3_talk_warm_cta.mp4": {
        "created": "2026-12-27", "speaker": "cat", "framing": "solo", "style": V3_SOLO_STYLE,
        "duration_s": 10.433, "resolution": "1280x720",
        "visual_truth": "Warm gentle smile, calm talking; raises a paw wave near ~7.5-8s. Good for subscribe/CTA and outros.",
        "mouth_state": "talking", "verified_emotions": ("warm_cta", "subscribe_cta", "warm_outro"),
        "avoid_for": ("serious_warning",),
    },
    "assets/vtuber_v3/meow_v3_listen_nod.mp4": {
        "created": "2026-12-27", "speaker": "cat", "framing": "solo", "style": V3_SOLO_STYLE,
        "duration_s": 4.867, "resolution": "1280x720",
        "visual_truth": "Eyes relaxed/closed, soft smile, mouth closed, gentle nod. Listening, not speaking.",
        "mouth_state": "closed_listening", "verified_emotions": ("listen_nod", "listening"),
        "avoid_for": ("talking lines by 以太喵",),
    },
    "assets/evolution_c11/c11_duo_dog_serious_30fps.mp4": {
        "created": "2026-12-27", "speaker": "dog", "framing": "dual", "style": DUO_STUDIO_STYLE,
        "duration_s": 7.967, "resolution": "1920x1080",
        "visual_truth": "比特汪 (right) talks seriously and gestures, raises an index finger to emphasize around 5.5s, stays serious; 以太喵 (left) listens calmly.",
        "mouth_state": "dog_talking_cat_listening", "verified_emotions": ("deep_explain", "serious_analysis", "data_reveal"),
        "avoid_for": ("lines spoken by 以太喵", "joke"),
    },
    "assets/evolution_c12/c12_duo_order_exchange_30fps.mp4": {
        "created": "2026-12-27", "speaker": "duo", "framing": "dual", "style": DUO_STUDIO_STYLE,
        "duration_s": 4.933, "resolution": "1920x1080",
        "visual_truth": "Conversational exchange: 比特汪 smiles/talks and gestures while 以太喵 listens, then 以太喵 turns surprised (~3.5s). Emotion shifts inside the clip.",
        "mouth_state": "exchange", "verified_emotions": ("setup_storytelling", "conversational_exchange"),
        "avoid_for": ("serious_warning",), "note": "Not yet referenced by the emotion router; bind explicitly per line only after checking speaker.",
    },
    "assets/evolution_c12/c12_duo_joke_exchange_30fps.mp4": {
        "created": "2026-12-27", "speaker": "duo", "framing": "dual", "style": DUO_STUDIO_STYLE,
        "duration_s": 5.833, "resolution": "1920x1080",
        "visual_truth": "Both hosts smile/laugh; 比特汪 gestures and laughs, 以太喵 smiles and laughs. Banter/joke exchange.",
        "mouth_state": "exchange", "verified_emotions": ("roast_sarcasm", "punchline_laugh", "joke_exchange"),
        "avoid_for": ("serious_warning", "damage_control"), "note": "Not yet referenced by the emotion router; bind explicitly for banter lines.",
    },
}
VERIFIED_CLIP_MANIFEST.update(NEW_2026_12_27_CLIPS)
for _k in (
    "assets/vtuber_speaker_bound_clips/dog_solo_warn.mp4",
    "assets/vtuber_speaker_bound_clips/dual_dog_talks_warn.mp4",
):
    VERIFIED_CLIP_MANIFEST[_k].setdefault("style", DUO_STUDIO_STYLE if "dual_" in _k else "studio_solo")
    VERIFIED_CLIP_MANIFEST[_k].setdefault("resolution", "1920x1080")


def clip_style(clip: str | Path) -> str | None:
    """Return the visual style family of a registered clip, if known."""
    name = Path(str(clip)).name
    for rel, meta in VERIFIED_CLIP_MANIFEST.items():
        if Path(rel).name == name:
            return meta.get("style")
    return None


# Clips whose filename promises an emotion they do not deliver.
DECEPTIVE_FILENAMES: dict[str, str] = {
    "dog_solo_warn.mp4": "assets/vtuber_speaker_bound_clips/dual_dog_talks_warn.mp4",
}

# Emotions for which the deceptive clip may still be kept (it is a friendly wave).
NON_WARNING_KEEP = frozenset({"friendly_wave", "light_greeting"})


def is_deceptive_warning_clip(clip: str | Path) -> bool:
    return Path(str(clip)).name in DECEPTIVE_FILENAMES


def enforce_verified_clip(
    clip: str | Path,
    emotion: str | None = None,
    repo_root: str | Path | None = None,
) -> Path:
    """Return a visually verified clip for the requested emotion.

    ``dog_solo_warn.mp4`` smiles and waves from ~3s, so unless the caller
    explicitly asks for a friendly wave it is replaced by the genuinely stern
    ``dual_dog_talks_warn.mp4``.
    """
    root = Path(repo_root) if repo_root is not None else REPO_ROOT
    p = Path(str(clip))
    if not p.is_absolute():
        p = root / p
    name = p.name
    if name in DECEPTIVE_FILENAMES:
        emo = (emotion or "").strip().lower()
        if emo not in NON_WARNING_KEEP:
            alt = root / DECEPTIVE_FILENAMES[name]
            if alt.exists():
                return alt
    return p


def probe_duration(path: str | Path) -> float:
    return float(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path),
    ]).decode().strip())


def _run(cmd: list[str]) -> None:
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg failed: " + " ".join(map(str, cmd))[:400] + "\n" + r.stderr.decode()[-1500:])


def render_single_bound_clip(
    clip_path: str | Path,
    out: str | Path,
    dur: float,
    ss: float = 0.0,
    width: int = 1920,
    height: int = 1080,
    fps: int = FPS,
) -> Path:
    """Play ONE bound clip for ``dur`` seconds with zero auto-rotation.

    If ``dur`` exceeds the clip, seamlessly ping-pong (forward then reverse) the
    EXACT SAME clip so emotion, speaker and framing stay locked.
    """
    clip_path = Path(clip_path)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    cdur = probe_duration(clip_path)
    safe_ss = max(0.0, min(float(ss), max(0.0, cdur - 0.5)))
    avail = cdur - safe_ss
    scale = f"fps={fps},scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1"
    if dur <= avail - 0.04:
        vf = f"[0:v]trim=start={safe_ss:.3f}:duration={dur:.3f},setpts=PTS-STARTPTS,{scale}[hv]"
    else:
        seg_end = max(safe_ss + 0.5, cdur - 0.08)
        fwd_dur = seg_end - safe_ss
        cycle_frames = max(2, int(round((fwd_dur * 2.0) * fps)))
        vf = (
            f"[0:v]trim=start={safe_ss:.3f}:end={seg_end:.3f},setpts=PTS-STARTPTS,{scale},split[f][r0];"
            f"[r0]reverse,trim=start_frame=1,setpts=PTS-STARTPTS[r];"
            f"[f][r]concat=n=2:v=1:a=0,loop=-1:size={cycle_frames}:start=0,"
            f"trim=0:{dur:.3f},setpts=PTS-STARTPTS,fps={fps}[hv]"
        )
    _run(["ffmpeg", "-y", "-v", "error", "-i", str(clip_path), "-filter_complex", vf,
          "-map", "[hv]", "-t", f"{dur:.3f}", "-an", "-c:v", "libx264", "-preset", "veryfast",
          "-crf", "16", "-pix_fmt", "yuv420p", "-r", str(fps), str(out)])
    return out


def _is_tone_shift_list(spec: Any) -> bool:
    return isinstance(spec, (list, tuple)) and len(spec) > 0 and isinstance(spec[0], (list, tuple))


def render_bound_host_track(
    clip_spec: Any,
    out: str | Path,
    dur: float,
    emotion: str | None = None,
    repo_root: str | Path | None = None,
    width: int = 1920,
    height: int = 1080,
    fps: int = FPS,
) -> Path:
    """Render an explicitly bound VTuber clip, or an explicit time-coded tone-shift list.

    ``clip_spec``:
      * ``Path``/``str`` path, or
      * ``[(clip, seg_dur_or_None, ss), ...]`` ONLY for tone shifts written in the
        script (e.g. warning -> calm explanation at 9.60s). Never generated
        automatically.

    NEVER auto-cycles or rotates to unrelated clips.
    """
    out = Path(out)
    root = Path(repo_root) if repo_root is not None else REPO_ROOT

    def _resolve(c: Any) -> Path:
        p = Path(str(c))
        if not p.is_absolute():
            p = root / p
        return enforce_verified_clip(p, emotion=emotion, repo_root=root)

    if not _is_tone_shift_list(clip_spec):
        if isinstance(clip_spec, (list, tuple)):
            if len(clip_spec) != 1:
                raise ValueError(
                    "Multiple clips for one line require explicit time-coded tone shifts "
                    "[(clip, seg_dur, ss), ...]; automatic chaining is retired."
                )
            clip_spec = clip_spec[0]
        return render_single_bound_clip(_resolve(clip_spec), out, dur, 0.0, width, height, fps)

    parts: list[Path] = []
    used = 0.0
    for i, seg in enumerate(clip_spec):
        ck = seg[0]
        sd = seg[1] if len(seg) > 1 else None
        ss = seg[2] if len(seg) > 2 else 0.0
        if sd is None or i == len(clip_spec) - 1:
            sd = max(0.1, dur - used)
        else:
            sd = min(float(sd), max(0.1, dur - used))
        sub = out.with_suffix(f".seg{i}.mp4")
        render_single_bound_clip(_resolve(ck), sub, sd, float(ss or 0.0), width, height, fps)
        parts.append(sub)
        used += sd
        if used >= dur - 1e-3:
            break
    if len(parts) == 1:
        parts[0].replace(out)
        return out
    inputs: list[str] = []
    fc = ""
    for i, p in enumerate(parts):
        inputs += ["-i", str(p)]
        fc += f"[{i}:v]fps={fps},setsar=1,setpts=PTS-STARTPTS[h{i}];"
    fc += "".join(f"[h{i}]" for i in range(len(parts)))
    fc += f"concat=n={len(parts)}:v=1:a=0,trim=0:{dur:.3f},setpts=PTS-STARTPTS,fps={fps}[hv]"
    _run(["ffmpeg", "-y", "-v", "error"] + inputs + ["-filter_complex", fc, "-map", "[hv]",
          "-t", f"{dur:.3f}", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
          "-pix_fmt", "yuv420p", str(out)])
    for p in parts:
        p.unlink(missing_ok=True)
    return out


def bound_playback_source(
    clip_path: str | Path,
    dur: float,
    work_dir: str | Path,
    emotion: str | None = None,
    fps: int = FPS,
) -> Path:
    """Return a source file that a builder can feed to its existing overlay graph.

    * Applies the verified-clip substitution (deceptive ``dog_solo_warn.mp4``).
    * If ``dur`` fits inside the clip, returns the clip itself.
    * Otherwise renders a seamless ping-pong of the SAME clip long enough for
      ``dur`` and returns that file. Never chains a different clip.
    """
    src = enforce_verified_clip(clip_path, emotion=emotion)
    src = Path(src)
    if not src.exists():
        return src
    cdur = probe_duration(src)
    if dur <= cdur - 0.12:
        return src
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    out = work / f"_bound_pingpong_{src.stem}_{int(round(dur * 1000)):06d}.mp4"
    if out.exists() and out.stat().st_size > 10000:
        return out
    return render_single_bound_clip(src, out, dur + 0.25, 0.0, fps=fps)


def pingpong_frame_indices(n: int, target: int) -> list[int]:
    """Frame indices for ping-pong extension of an n-frame clip (no duplicate turns)."""
    if n <= 0:
        raise ValueError("empty clip")
    if target <= n or n < 3:
        return [min(i, n - 1) for i in range(target)]
    cycle = list(range(n)) + list(range(n - 2, 0, -1))
    return [cycle[i % len(cycle)] for i in range(target)]


def decode_bound_frames(
    clip_path: str | Path,
    n_frames: int,
    width: int,
    height: int,
    emotion: str | None = None,
    fps: int = FPS,
):
    """Decode ``n_frames`` RGB frames of ONE bound clip as a list of numpy arrays.

    Longer requests ping-pong the SAME clip (forward, reverse, no duplicate
    turnaround frames) instead of jump-looping or chaining another clip.
    """
    import numpy as np

    src = enforce_verified_clip(clip_path, emotion=emotion)
    vf = f"fps={fps},scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1"
    raw = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(src), "-vf", vf,
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ])
    fb = width * height * 3
    n = len(raw) // fb
    if n <= 0:
        raise RuntimeError(f"Decoded 0 frames from VTuber clip {src}")
    arr = np.frombuffer(raw[: n * fb], dtype=np.uint8).reshape((n, height, width, 3))
    idx = pingpong_frame_indices(n, max(1, int(n_frames)))
    return [arr[i].copy() for i in idx]


# ---------------------------------------------------------------------------
# GROK host pack semantic tags + narration picker (Mo 2027-01-01)
# Source: grokbot repo feat/vtuber-30fps-engine-v2 (vtuber_v3 2026-12-26,
# evolution_c11/c12 2026-12-27); frame-audited 2027-01-01 (1fps contact
# sheets: same cat/dog, headphone one-ear, outfit/markings stable, no
# ear flicker). Files imported into this repo at the manifest paths above.
# ---------------------------------------------------------------------------
GROK_HOST_SEMANTIC_TAGS: dict[str, dict[str, Any]] = {
    "assets/vtuber_v3/meow_v3_talk_excited.mp4": {"speaker": "cat", "action": "speaking", "scene": "opening_hook", "emotion": "excited", "keywords": ("歡迎", "大家好", "開場", "暴漲", "大漲", "新高", "好消息", "welcome", "excited", "bullish")},
    "assets/vtuber_v3/meow_v3_talk_serious_warning.mp4": {"speaker": "cat", "action": "speaking", "scene": "risk_warning", "emotion": "serious_warning", "keywords": ("警告", "小心", "詐騙", "風險", "不要", "千萬", "警惕", "warning", "scam", "risk")},
    "assets/vtuber_v3/meow_v3_talk_shocked_roast.mp4": {"speaker": "cat", "action": "speaking", "scene": "roast_react", "emotion": "shocked_roast", "keywords": ("居然", "竟然", "傻眼", "吐槽", "誇張", "離譜", "shock", "roast")},
    "assets/vtuber_v3/meow_v3_talk_warm_cta.mp4": {"speaker": "cat", "action": "speaking", "scene": "cta_outro", "emotion": "warm_cta", "keywords": ("訂閱", "留言", "下次見", "謝謝", "掰掰", "subscribe", "comment")},
    "assets/vtuber_v3/meow_v3_listen_nod.mp4": {"speaker": "cat", "action": "listening", "scene": "listen_reaction", "emotion": "listen_nod", "keywords": ("聆聽", "點頭", "listening", "nod")},
    "assets/vtuber_v3/woof_v3_talk_serious_analysis.mp4": {"speaker": "dog", "action": "speaking", "scene": "data_analysis", "emotion": "serious_analysis", "keywords": ("分析", "數據", "指標", "判準", "證據", "結論", "analysis", "data", "evidence")},
    "assets/vtuber_v3/woof_v3_talk_confident.mp4": {"speaker": "dog", "action": "speaking", "scene": "confident_explain", "emotion": "confident", "keywords": ("重點", "關鍵", "其實", "真相", "記住", "confident", "key")},
    "assets/vtuber_v3/woof_v3_talk_cheerful_laugh.mp4": {"speaker": "dog", "action": "speaking", "scene": "joke_punchline", "emotion": "cheerful_laugh", "keywords": ("冷笑話", "笑", "哈哈", "梗", "joke", "laugh")},
    "assets/vtuber_v3/woof_v3_talk_shocked_drama.mp4": {"speaker": "dog", "action": "speaking", "scene": "shock_react", "emotion": "shocked_drama", "keywords": ("暴跌", "崩", "居然", "竟然", "嚇", "傻眼", "crash", "shock")},
    "assets/vtuber_v3/woof_v3_listen_nod.mp4": {"speaker": "dog", "action": "listening", "scene": "listen_reaction", "emotion": "listen_nod", "keywords": ("聆聽", "點頭", "listening", "nod")},
    "assets/evolution_c11/c11_duo_dog_serious_30fps.mp4": {"speaker": "dog", "action": "speaking", "scene": "duo_data_reveal", "emotion": "serious_analysis", "keywords": ("分析", "數據", "揭露", "重點", "analysis", "data")},
    "assets/evolution_c12/c12_duo_joke_exchange_30fps.mp4": {"speaker": "duo", "action": "speaking", "scene": "duo_banter", "emotion": "joke_exchange", "keywords": ("鬥嘴", "冷笑話", "吐槽", "笑", "banter", "joke")},
    "assets/evolution_c12/c12_duo_order_exchange_30fps.mp4": {"speaker": "duo", "action": "speaking", "scene": "duo_exchange", "emotion": "conversational_exchange", "keywords": ("對話", "問答", "你覺得", "怎麼看", "exchange", "question")},
}

_SPEAKER_ALIASES = {"cat": "cat", "meow": "cat", "以太喵": "cat", "dog": "dog", "woof": "dog", "比特汪": "dog", "duo": "duo", "雙主持": "duo"}


def pick_host_clip_for_line(speaker: str, narration_text: str = "", *, emotion: str | None = None,
                            used_clip_ids=(), has_narration: bool = True) -> str | None:
    """Pick ONE GROK host clip matching speaker + narration semantics.

    Speaking lines never get listening clips; same-video reuse excluded;
    explicit emotion wins, else keyword score. No match -> None (never
    hard-fill with a mismatched clip)."""
    sp = _SPEAKER_ALIASES.get(str(speaker).strip().lower(), str(speaker).strip().lower())
    text = str(narration_text or "").lower()
    used = {str(u) for u in used_clip_ids}
    best, best_score = None, 0
    for path, tag in GROK_HOST_SEMANTIC_TAGS.items():
        if path in used or Path(path).name in used:
            continue
        if tag["speaker"] not in (sp, "duo") and sp != "duo":
            continue
        if has_narration and tag["action"] != "speaking":
            continue
        if not has_narration and tag["action"] != "listening":
            continue
        score = sum(2 for k in tag["keywords"] if k.lower() in text)
        if emotion and emotion.lower() in (tag["emotion"], tag["scene"]):
            score += 10
        if tag["speaker"] == sp:
            score += 1
        if score > best_score:
            best, best_score = path, score
    return best
