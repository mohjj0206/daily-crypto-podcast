#!/usr/bin/env python3
"""日報 + 老莫段組裝器（程式化、可重現，GitHub Actions 執行）。

輸入：日報成片 mp4（正片 + 固定片尾）+ 老莫段 mp4
輸出：正片（切掉最後 outro_duration）-> 老莫段 -> 原片尾

規則（Mo 2026-12-16 定版）：
- 老莫非常駐，只在劇烈震盪/爭議分歧點出場，位置在正片結束後、
  固定片尾前，「下次見」後直接接片尾；段間交叉淡入淡出平滑銜接，
  無靜態品牌卡、無硬切、無重疊時間軸。
- 音訊雙聲道置中、響度約 -14 LUFS（loudnorm 兩段式量測後套用）。
- 字幕單層：只保留燒錄字幕，內嵌字幕軌一律不映射進輸出
  （日報內嵌軌若需保留，須另行處理且不得設為預設軌）。
- 全部正規化 1920x1080 / 30fps / yuv420p 後再 xfade，避免格式不一致。

用法：
  python3 scripts/assemble_daily_laomo.py \
      --daily daily.mp4 --laomo laomo_segment.mp4 --out final.mp4 \
      [--outro-duration 12] [--crossfade 0.6]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

W, H, FPS = 1920, 1080, 30
TARGET_LUFS = -14.0


def probe(path: Path) -> dict:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_type,codec_name,width,height,"
         "r_frame_rate,channels,sample_rate",
         "-of", "json", str(path)],
        capture_output=True, text=True, check=True)
    data = json.loads(r.stdout)
    streams = data.get("streams", [])
    return {
        "duration": float(data["format"]["duration"]),
        "video": next((s for s in streams if s["codec_type"] == "video"), None),
        "audio": next((s for s in streams if s["codec_type"] == "audio"), None),
        "subtitles": [s for s in streams if s["codec_type"] == "subtitle"],
    }


def split_points(daily_duration: float, outro_duration: float) -> tuple[float, float]:
    """回傳 (正片長度, 片尾起點)。參數不合理直接 raise，不靜默修正。"""
    if outro_duration <= 0:
        raise ValueError("outro_duration 必須 > 0")
    if daily_duration <= outro_duration + 5:
        raise ValueError(
            f"日報時長 {daily_duration:.1f}s 太短，切不出 {outro_duration:.1f}s 片尾")
    main = daily_duration - outro_duration
    return main, main


def xfade_offsets(main_dur: float, laomo_dur: float,
                  crossfade: float) -> tuple[float, float, float]:
    """回傳 (第一次 xfade offset, 第二次 offset, 總時長)。"""
    if crossfade <= 0 or crossfade >= min(main_dur, laomo_dur):
        raise ValueError(f"crossfade={crossfade} 不合理")
    off1 = main_dur - crossfade
    off2 = off1 + laomo_dur - crossfade
    return off1, off2, off2 + crossfade  # 總長另加片尾由呼叫端計算


def _norm_video(label_in: str, label_out: str, trim: str = "") -> str:
    return (f"{label_in}{trim}scale={W}:{H}:force_original_aspect_ratio=decrease,"
            f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,fps={FPS},format=yuv420p,"
            f"setsar=1,setpts=PTS-STARTPTS{label_out}")


def _norm_audio(label_in: str, label_out: str, trim: str = "") -> str:
    # 雙聲道置中：mono 素材複製到左右，stereo 原樣；統一 48kHz
    return (f"{label_in}{trim}aresample=48000,"
            "aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"asetpts=PTS-STARTPTS{label_out}")


def assemble(daily: Path, laomo: Path, out: Path,
             outro_duration: float, crossfade: float) -> dict:
    d_info, l_info = probe(daily), probe(laomo)
    for name, info in (("daily", d_info), ("laomo", l_info)):
        if not info["video"] or not info["audio"]:
            raise ValueError(f"{name} 缺 video 或 audio 軌：{info}")
    if d_info["subtitles"] or l_info["subtitles"]:
        print("[assemble] 內嵌字幕軌不映射進輸出（單層燒錄字幕）",
              file=sys.stderr)
    main_dur, outro_start = split_points(d_info["duration"], outro_duration)
    laomo_dur = l_info["duration"]
    off1, off2, _ = xfade_offsets(main_dur, laomo_dur, crossfade)
    total = main_dur + laomo_dur + outro_duration - 2 * crossfade
    print(f"[assemble] daily={d_info['duration']:.2f}s main={main_dur:.2f}s "
          f"laomo={laomo_dur:.2f}s outro={outro_duration:.2f}s "
          f"crossfade={crossfade:.2f}s total~{total:.2f}s")

    filt = ";".join([
        _norm_video("[0:v]", "[vmain]", f"trim=0:{main_dur:.3f},"),
        _norm_video("[1:v]", "[vlaomo]"),
        _norm_video("[0:v]", "[voutro]",
                    f"trim={outro_start:.3f}:{d_info['duration']:.3f},"),
        f"[vmain][vlaomo]xfade=transition=fade:duration={crossfade:.3f}"
        f":offset={off1:.3f}[vx1]",
        f"[vx1][voutro]xfade=transition=fade:duration={crossfade:.3f}"
        f":offset={off2:.3f}[vout]",
        _norm_audio("[0:a]", "[amain]", f"atrim=0:{main_dur:.3f},"),
        _norm_audio("[1:a]", "[alaomo]"),
        _norm_audio("[0:a]", "[aoutro]",
                    f"atrim={outro_start:.3f}:{d_info['duration']:.3f},"),
        f"[amain][alaomo]acrossfade=d={crossfade:.3f}:c1=tri:c2=tri[ax1]",
        f"[ax1][aoutro]acrossfade=d={crossfade:.3f}:c1=tri:c2=tri[aout]",
    ])
    tmp = out.with_suffix(".assembled.tmp.mp4")
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(daily), "-i", str(laomo),
         "-filter_complex", filt, "-map", "[vout]", "-map", "[aout]",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
         "-pix_fmt", "yuv420p", "-r", str(FPS),
         "-c:a", "aac", "-b:a", "192k", "-ac", "2", "-ar", "48000",
         "-movflags", "+faststart", str(tmp)],
        check=True, capture_output=True, text=True)

    # 響度正規化：先 loudnorm 量測，再以線性增益補到 -14 LUFS
    # （不壓動態；增益受 true peak -1.5 dBTP 上限保護）。
    # 實測 loudnorm 兩段式套用會再掉約 2 LU，故不用 measured 模式。
    measured = measure_loudnorm(tmp)
    gain = TARGET_LUFS - float(measured["input_i"])
    gain = min(gain, -1.5 - float(measured["input_tp"]))
    print(f"[assemble] loudnorm 量測 input_i={measured['input_i']} LUFS "
          f"input_tp={measured['input_tp']} dBTP，增益 {gain:+.2f} dB")
    loud = (f"volume={gain:.2f}dB,"
            "aresample=48000,aformat=channel_layouts=stereo")
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(tmp),
         "-map", "0:v", "-map", "0:a", "-c:v", "copy",
         "-af", loud, "-c:a", "aac", "-b:a", "192k", "-ac", "2",
         "-ar", "48000", "-movflags", "+faststart", str(out)],
        check=True, capture_output=True, text=True)
    tmp.unlink(missing_ok=True)

    final = probe(out)
    final_loud = measure_loudnorm(out)
    report = {
        "out": str(out),
        "daily_duration_s": round(d_info["duration"], 2),
        "main_duration_s": round(main_dur, 2),
        "laomo_duration_s": round(laomo_dur, 2),
        "outro_duration_s": outro_duration,
        "crossfade_s": crossfade,
        "final_duration_s": round(final["duration"], 2),
        "width": final["video"]["width"], "height": final["video"]["height"],
        "audio_channels": final["audio"]["channels"],
        "audio_sample_rate": int(final["audio"]["sample_rate"]),
        "subtitle_streams": len(final["subtitles"]),
        "loudness_lufs": float(final_loud["input_i"]),
        "true_peak_dbtp": float(final_loud["input_tp"]),
    }
    Path(str(out) + ".report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print("[assemble] done " + json.dumps(report, ensure_ascii=False))
    return report


def measure_loudnorm(path: Path) -> dict:
    r = subprocess.run(
        ["ffmpeg", "-i", str(path), "-vn",
         "-af", f"loudnorm=I={TARGET_LUFS}:TP=-1.5:LRA=11:print_format=json",
         "-f", "null", "-"],
        capture_output=True, text=True)
    text = r.stderr
    start = text.rfind("{")
    if start < 0:
        raise RuntimeError(f"loudnorm 量測失敗：{text[-500:]}")
    return json.loads(text[start:text.rfind("}") + 1])


def main() -> int:
    ap = argparse.ArgumentParser(description="日報 + 老莫段組裝")
    ap.add_argument("--daily", required=True, help="日報成片（正片+片尾）mp4")
    ap.add_argument("--laomo", required=True, help="老莫段 mp4")
    ap.add_argument("--out", default="daily_with_laomo.mp4")
    ap.add_argument("--outro-duration", type=float, default=12.0,
                    help="日報尾端固定片尾秒數（預設 12）")
    ap.add_argument("--crossfade", type=float, default=0.6,
                    help="段間交叉淡入淡出秒數（預設 0.6，無靜態卡）")
    args = ap.parse_args()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    assemble(Path(args.daily), Path(args.laomo), out,
             args.outro_duration, args.crossfade)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
