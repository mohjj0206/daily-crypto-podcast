"""Channel fixed intro / outro branding for Grok Bot long-form builders.

Owner rule (2026-12-22): every NEW long-form 幣圈報報 video keeps the channel's
fixed brand intro (info.mp4 animation + info.mp3 signature theme) and the fixed
outro music (outro.mp3), so viewers link the melody to the channel. Already
published videos are never touched.

Opening order (owner left placement to us, retention first):
    cold-open hook (first complete beats, ~5-12 s)  ->  brand intro (10 s)
    ->  body continues  ->  fixed outro.mp3 at the end (handled by builders).

Usage inside a long-form builder, right after the beat segments are rendered:

    from video_engine_v2.channel_branding import apply_brand_intro
    seg_paths, beat_frames, chapters = apply_brand_intro(
        seg_paths, beats, audio_info, work_dir, chapters=chapters)

`beat_frames[i]` is the frame count of beats[i] INCLUDING the inserted brand
intro frames on the beat that follows the hook, so the caller can rebuild the
master audio with the same per-beat lengths and stay in A/V sync. Builders
that assemble audio from per-beat frame counts just need to pad that one beat
with silence of the brand-intro length and mix the brand audio over it; the
helper `brand_audio_pcm` returns that audio.

Shorts are excluded: they keep the immediate 0-3 s hook.
"""
from __future__ import annotations

import json
import subprocess
import wave
from pathlib import Path
from typing import Any, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
INFO_MP4 = REPO_ROOT / "info.mp4"
INFO_MP3 = REPO_ROOT / "info.mp3"
OUTRO_MP3 = REPO_ROOT / "outro.mp3"

FPS = 30
SR = 48000
BRAND_INTRO_SECONDS = 10.0
HOOK_MIN_SECONDS = 5.0
HOOK_MAX_SECONDS = 12.0


def _run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True)


def probe_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
        check=True, capture_output=True, text=True,
    ).stdout
    return float(json.loads(out)["format"]["duration"])


def choose_hook_beats(beat_seconds: Sequence[float]) -> int:
    """Number of leading beats that form the cold-open hook.

    Accumulates whole beats until the total reaches HOOK_MIN_SECONDS, never
    cutting a spoken line. If the first beat alone already exceeds
    HOOK_MAX_SECONDS it is still used whole (a line is never split).
    """
    total = 0.0
    for i, sec in enumerate(beat_seconds, 1):
        total += float(sec)
        if total >= HOOK_MIN_SECONDS:
            return i
    return max(1, len(beat_seconds))


def _leading_silence_seconds(path: Path, max_trim: float = 1.5) -> float:
    """Leading silence of the signature theme (info.mp3 starts with ~0.59 s of
    silence), trimmed so the melody hits right as the brand animation appears."""
    res = subprocess.run(
        ["ffmpeg", "-v", "info", "-i", str(path), "-t", "3", "-af",
         "silencedetect=noise=-45dB:d=0.1", "-f", "null", "-"],
        capture_output=True, text=True,
    ).stderr
    if "silence_start: 0" not in res:
        return 0.0
    for line in res.splitlines():
        if "silence_end:" in line:
            try:
                val = float(line.split("silence_end:")[1].split("|")[0].strip())
            except ValueError:
                return 0.0
            return min(max(val - 0.03, 0.0), max_trim)
    return 0.0


def render_brand_intro(out_path: Path, seconds: float = BRAND_INTRO_SECONDS,
                       width: int = 1920, height: int = 1080) -> Path:
    """Render the 10 s brand sting: info.mp4 animation (motion-interpolated to
    30 fps, ping-pong extended so there is no hard loop jump) with the info.mp3
    signature theme, short audio fades, exact frame count."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    frames = int(round(seconds * FPS))
    fade_out_start = max(0.0, seconds - 1.0)
    vf = (
        "minterpolate=fps=30:mi_mode=mci:mc_mode=aobmc:me_mode=bidir,"
        f"scale={width}:{height}:flags=lanczos,setsar=1,"
        "split[f][r];[r]reverse[rv];[f][rv]concat=n=2:v=1:a=0,"
        f"fps={FPS},tpad=stop_mode=clone:stop_duration=2,trim=end_frame={frames},"
        "setpts=PTS-STARTPTS,format=yuv420p"
    )
    lead = _leading_silence_seconds(INFO_MP3)
    af = (
        f"atrim={lead:.3f}:{lead + seconds:.3f},asetpts=PTS-STARTPTS,"
        f"afade=t=in:st=0:d=0.15,afade=t=out:st={fade_out_start:.3f}:d=1.0,"
        f"apad=whole_dur={seconds:.3f},atrim=0:{seconds:.3f}"
    )
    _run([
        "ffmpeg", "-y", "-v", "error",
        "-i", str(INFO_MP4), "-i", str(INFO_MP3),
        "-filter_complex", f"[0:v]{vf}[v];[1:a]{af}[a]",
        "-map", "[v]", "-map", "[a]",
        "-frames:v", str(frames),
        "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-r", str(FPS),
        "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-ac", "2",
        "-video_track_timescale", "15360",
        str(out_path),
    ])
    return out_path


def brand_audio_pcm(brand_mp4: Path):
    """Return the brand intro audio as float32 stereo PCM at SR."""
    import numpy as np
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(brand_mp4), "-vn", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"],
        check=True, capture_output=True,
    ).stdout
    return np.frombuffer(raw, dtype=np.float32).reshape(-1, 2).copy()


def apply_brand_intro(
    seg_paths: list[str],
    beats: list[dict[str, Any]],
    beat_frames: list[int],
    work_dir: Path,
    chapters: list[tuple[float, str]] | None = None,
) -> tuple[list[str], list[int], list[tuple[float, str]], dict[str, Any]]:
    """Insert the brand intro right after the cold-open hook beats.

    seg_paths: rendered beat segments in beat order (outro segment, if any,
    must be appended by the caller AFTER this call).
    beat_frames: frame count of each beat segment.
    Returns (new_seg_paths, adjusted_beat_frames, shifted_chapters, audit).
    adjusted_beat_frames has the brand frames added to the first body beat, so
    audio built per beat stays aligned when that beat is prefixed by silence
    plus brand audio of the same length.
    """
    if len(seg_paths) != len(beats) or len(beat_frames) != len(beats):
        raise ValueError("seg_paths, beats and beat_frames must align 1:1")
    beat_seconds = [f / float(FPS) for f in beat_frames]
    hook_n = choose_hook_beats(beat_seconds)
    if hook_n >= len(beats):
        hook_n = max(1, len(beats) - 1)
    brand_path = render_brand_intro(Path(work_dir) / "channel_brand_intro.mp4")
    brand_frames = int(round(BRAND_INTRO_SECONDS * FPS))

    new_paths = list(seg_paths[:hook_n]) + [str(brand_path)] + list(seg_paths[hook_n:])
    adj_frames = list(beat_frames)
    adj_frames[hook_n] += brand_frames
    hook_seconds = sum(beat_frames[:hook_n]) / float(FPS)
    brand_seconds = brand_frames / float(FPS)

    shifted: list[tuple[float, str]] = []
    for t, title in (chapters or []):
        shifted.append((t + brand_seconds if t >= hook_seconds - 1e-6 and t > 0 else t, title))

    audit = {
        "hook_beats": hook_n,
        "hook_seconds": round(hook_seconds, 3),
        "brand_intro_start": round(hook_seconds, 3),
        "brand_intro_seconds": round(brand_seconds, 3),
        "brand_intro_file": str(brand_path),
        "sources": {"video": str(INFO_MP4), "music": str(INFO_MP3)},
    }
    return new_paths, adj_frames, shifted, audit


def _read_wav_stereo(path: Path):
    import numpy as np
    with wave.open(str(path), "rb") as wf:
        if wf.getframerate() != SR or wf.getnchannels() != 2 or wf.getsampwidth() != 2:
            raise ValueError("master wav must be 48 kHz, stereo, 16-bit")
        raw = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    return raw.reshape(-1, 2)


def _write_wav_stereo(path: Path, pcm) -> None:
    import numpy as np
    pcm16 = np.clip(pcm * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm16.tobytes())


def apply_brand_intro_to_master(
    seg_paths: list[str],
    beats: list[dict[str, Any]],
    beat_frames: list[int],
    master_wav: Path,
    work_dir: Path,
    chapters: list[tuple[float, str]] | None = None,
    outro_frames: int = 0,
) -> tuple[list[str], Path, list[tuple[float, str]], dict[str, Any]]:
    """One-call integration for long-form builders.

    Call AFTER the master audio wav is built and the beat segments are
    rendered, BEFORE concatenation. `seg_paths` may end with the rendered
    outro segment; pass its frame count as `outro_frames` so it is kept last.

    Returns (seg_paths_with_brand, master_wav_with_brand, shifted_chapters, audit).
    Then concat seg_paths_with_brand and mux master_wav_with_brand as usual.
    """
    import numpy as np
    work_dir = Path(work_dir)
    n = len(beats)
    beat_segs = list(seg_paths[:n])
    tail_segs = list(seg_paths[n:])
    new_paths, _adj, shifted, audit = apply_brand_intro(
        beat_segs, beats, beat_frames, work_dir, chapters=chapters)
    new_paths += tail_segs

    master = _read_wav_stereo(Path(master_wav))
    brand_frames = int(round(BRAND_INTRO_SECONDS * FPS))
    brand_samples = int(round(brand_frames * SR / FPS))
    brand = brand_audio_pcm(Path(audit["brand_intro_file"]))
    if len(brand) < brand_samples:
        brand = np.vstack([brand, np.zeros((brand_samples - len(brand), 2), dtype=np.float32)])
    brand = brand[:brand_samples]
    # Level the signature theme near the programme loudness before final mastering.
    rms = float(np.sqrt(np.mean(brand ** 2))) or 1e-6
    target_rms = 10 ** (-17.0 / 20.0)
    brand = brand * min(4.0, target_rms / rms)

    hook_frames = sum(beat_frames[: audit["hook_beats"]])
    cut = int(round(hook_frames * SR / FPS))
    out = np.vstack([master[:cut], brand, master[cut:]])
    out_wav = work_dir / "master_with_brand_intro.wav"
    _write_wav_stereo(out_wav, out)
    audit["outro_frames_kept_at_end"] = int(outro_frames)
    audit["master_wav"] = str(out_wav)
    return new_paths, out_wav, shifted, audit


def verify_brand_presence(final_mp4: Path, brand_start: float,
                          brand_seconds: float = BRAND_INTRO_SECONDS) -> dict[str, Any]:
    """QA helper: confirm the signature theme is audible in the brand window by
    comparing its loudness envelope correlation against info.mp3."""
    import numpy as np

    def pcm(path: Path, start: float | None, dur: float):
        cmd = ["ffmpeg", "-v", "error"]
        if start is not None:
            cmd += ["-ss", f"{start:.3f}"]
        cmd += ["-i", str(path), "-t", f"{dur:.3f}", "-ac", "1", "-ar", "8000", "-f", "f32le", "-"]
        return np.frombuffer(subprocess.run(cmd, check=True, capture_output=True).stdout, dtype=np.float32)

    def env(x, hop=400):
        n = len(x) // hop
        return np.array([np.sqrt(np.mean(x[i * hop:(i + 1) * hop] ** 2)) for i in range(n)])

    got = env(pcm(final_mp4, brand_start, brand_seconds - 1.0))
    ref = env(pcm(INFO_MP3, _leading_silence_seconds(INFO_MP3), brand_seconds - 1.0))
    n = min(len(got), len(ref))
    corr = float(np.corrcoef(got[:n], ref[:n])[0, 1]) if n > 3 else 0.0
    return {"brand_window_start": round(brand_start, 3), "envelope_corr_vs_info_mp3": round(corr, 3),
            "brand_intro_present": corr > 0.6}
