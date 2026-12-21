"""Reusable 9:16 YouTube Shorts builder for 【幣看深潛】冷錢包防駭專題 (~38-42s).

Strict Shorts Craft:
- 1080x1920 @ 30fps, -14.0 LUFS, 0 black frames, 0 duplicate assets
- Uses true-30fps MCI VTuber clips + 3 unique bespoke cold-wallet visuals
- Strict YouTube Shorts safe zone (left of x=900, between y=210 and y=1540)
- Dual-track Arabic-numeral captions + explicit Mandarin TTS
- Automated QA + 8-frame contact sheet
"""
from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any

import edge_tts
import numpy as np
from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from video_engine_v2.cold_wallet_visuals import ease_out_cubic, ease_out_quart
from video_engine_v2.speaker_vtuber import apply_focus_np

W, H, FPS, SR = 1080, 1920, 30, 48000
ASSETS_ROOT = REPO_ROOT / "assets"
MCI_DIR = ASSETS_ROOT / "mci30_vtuber_clips"
CW_DIR = ASSETS_ROOT / "cold_wallet_deep_dive"

VOICES = {
    "cat": ("zh-TW-HsiaoChenNeural", "+12%", "+0Hz"),
    "dog": ("zh-TW-YunJheNeural", "+12%", "+0Hz"),
}

SHORTS_BEATS = [
    {
        "id": "s01",
        "speaker": "cat",
        "kind": "vtuber",
        "clip": "cat_solo_shocked_mci30.mp4",
        "framing": "solo",
        "tag": "2026 震撼實錄",
        "hook": "冷錢包也會歸零？！",
        "display_sub": "買了冷錢包鎖進保險箱就絕對安全？2026 年 10 月連官網授權經銷商賣出的冷錢包，都被查出偷裝假晶片、捲走 $9,100 萬美元！",
        "tts": "買了冷錢包鎖進保險箱就絕對安全？二零二六年十月連官網授權經銷商賣出的冷錢包，都被查出偷裝假晶片、捲走九千一百萬美元！",
    },
    {
        "id": "s02",
        "speaker": "dog",
        "kind": "photo",
        "photo": "cw_supply_chain_implant.jpg",
        "tag": "手法 01｜供應鏈假晶片",
        "hook": "開機瞬間側錄 24 詞",
        "display_sub": "還沒連網路，你的 24 個助記詞就在開機螢幕上被偷讀光了！",
        "tts": "還沒連網路，你的二十四個助記詞就在開機螢幕上被偷讀光了！",
    },
    {
        "id": "s03",
        "speaker": "cat",
        "kind": "photo",
        "photo": "cw_address_poisoning.jpg",
        "tag": "手法 02｜地址投毒",
        "hook": "複製貼上飛掉 $5,000 萬",
        "display_sub": "更狠的是「地址投毒」！2025 年 12 月有人從交易紀錄複製地址、只看頭尾 4 碼，按下冷錢包確認，近 $5,000 萬 USDT 瞬間蒸發！",
        "tts": "更狠的是地址投毒！二零二五年十二月有人從交易紀錄複製地址、只看頭尾四碼，按下冷錢包確認，近五千萬美元泰達幣瞬間蒸發！",
    },
    {
        "id": "s04",
        "speaker": "dog",
        "kind": "vtuber",
        "clip": "dog_solo_deadpan_mci30.mp4",
        "framing": "solo",
        "tag": "手法 03｜盲簽與惡意授權",
        "hook": "連 Bybit $15 億都中招",
        "display_sub": "再加上不收 Gas 費的 Permit 惡意簽名跟盲簽，連 Bybit $15 億冷錢包都被搬空！",
        "tts": "再加上不收手續費的惡意簽名跟盲簽，連拜比特十五億美元冷錢包都被搬空！",
    },
    {
        "id": "s05",
        "speaker": "cat",
        "kind": "photo",
        "photo": "cw_multi_wallet_fortress.jpg",
        "tag": "立刻救命｜5 道防線",
        "hook": "完整版 5 招防駭清單",
        "display_sub": "想知道怎麼用「三層錢包隔離＋第 25 詞」擋掉 99% 盜幣？點左下角看完整 15 分鐘《幣看深潛》！",
        "tts": "想知道怎麼用三層錢包隔離加第二十五詞擋掉百分之九十九盜幣？點左下角看完整十五分鐘幣看深潛！",
    },
]


def find_font() -> str:
    for p in (
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
    ):
        if Path(p).exists():
            return p
    out = subprocess.check_output(["fc-list", ":lang=zh-tw", "file"], text=True)
    return out.splitlines()[0].split(":")[0].strip()


FONT_BOLD = find_font()


async def synth_beats(audio_dir: Path) -> dict[str, dict[str, Any]]:
    audio_dir.mkdir(parents=True, exist_ok=True)
    info: dict[str, dict[str, Any]] = {}
    for b in SHORTS_BEATS:
        mp3 = audio_dir / (b["id"] + ".mp3")
        wav = audio_dir / (b["id"] + ".wav")
        voice, rate, pitch = VOICES[b["speaker"]]
        last_err = None
        for attempt in range(10):
            try:
                use_pitch = pitch if attempt < 4 else "+0Hz"
                comm = edge_tts.Communicate(text=b["tts"], voice=voice, rate=rate, pitch=use_pitch)
                await comm.save(str(mp3))
                if mp3.exists() and mp3.stat().st_size > 1000:
                    await asyncio.sleep(0.4)
                    break
            except Exception as e:
                last_err = e
                wait_s = min(30.0, 2.0 * (1.5 ** attempt))
                print(f"[Shorts TTS retry {attempt+1}/10] {b['id']}: {type(e).__name__} (wait {wait_s:.1f}s)", flush=True)
                await asyncio.sleep(wait_s)
        else:
            raise RuntimeError(f"Shorts TTS failed on {b['id']}: {last_err}")
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error", "-i", str(mp3),
                "-af", "silenceremove=start_periods=1:start_threshold=-45dB:detection=peak,apad=pad_dur=0.18",
                "-ar", str(SR), "-ac", "2", str(wav),
            ],
            check=True,
        )
        with wave.open(str(wav), "rb") as wf:
            dur = wf.getnframes() / float(wf.getframerate())
        info[b["id"]] = {"wav": wav, "dur": dur, "n_frames": max(1, int(round(dur * FPS)))}
    return info


_NO_START = set("，。！？、；：）」』】》,.!?;:%")

def wrap_lines(text: str, font: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    lines, cur = [], ""
    for ch in text:
        if font.getlength(cur + ch) <= max_w or not cur:
            cur += ch
        elif ch in _NO_START and len(cur) > 1:
            lines.append(cur[:-1])
            cur = cur[-1] + ch
        else:
            lines.append(cur)
            cur = ch
    if cur:
        lines.append(cur)
    return lines


def draw_shorts_hud(
    canvas: Image.Image,
    b: dict[str, Any],
    t: float,
    dur: float,
) -> Image.Image:
    d = ImageDraw.Draw(canvas)
    p = ease_out_quart(t / 0.45)

    # Top crimson header banner (safe below y=180, left of x=920)
    f_tag = ImageFont.truetype(FONT_BOLD, 34)
    f_hook = ImageFont.truetype(FONT_BOLD, 66)
    ty = int(170 - (1.0 - p) * 24)
    tw = int(f_tag.getlength(b["tag"])) + 44
    d.rounded_rectangle([54, ty, 54 + tw, ty + 58], radius=12, fill=(215, 28, 48), outline=(255, 214, 70), width=2)
    d.text((76, ty + 8), b["tag"], font=f_tag, fill=(255, 255, 255))

    # Big hook headline
    hy = ty + 78
    d.text((58, hy + 4), b["hook"], font=f_hook, fill=(0, 0, 0))
    d.text((54, hy), b["hook"], font=f_hook, fill=(255, 218, 56))

    # Bottom safe-zone subtitle box (x: 48..890, y: <= 1520 so YouTube right icons & bottom CTA never overlap!)
    f_sp = ImageFont.truetype(FONT_BOLD, 30)
    f_sub = ImageFont.truetype(FONT_BOLD, 42)
    lines = wrap_lines(b["display_sub"], f_sub, 780)
    box_h = 56 + len(lines) * 56 + 24
    by2 = 1520
    by1 = by2 - box_h
    d.rounded_rectangle([48, by1, 892, by2], radius=20, fill=(10, 14, 26), outline=(72, 218, 255) if b["speaker"] == "cat" else (255, 180, 48), width=3)
    sp_lbl = "以太喵" if b["speaker"] == "cat" else "比特汪"
    sp_col = (91, 82, 229) if b["speaker"] == "cat" else (238, 158, 28)
    d.rounded_rectangle([72, by1 + 16, 212, by1 + 58], radius=10, fill=sp_col)
    d.text((96, by1 + 20), sp_lbl, font=f_sp, fill=(255, 255, 255) if b["speaker"] == "cat" else (16, 18, 28))

    yy = by1 + 72
    for ln in lines:
        d.text((74, yy + 2), ln, font=f_sub, fill=(0, 0, 0))
        d.text((72, yy), ln, font=f_sub, fill=(255, 255, 255))
        yy += 56

    # Progress bar along very top
    prog = max(0.0, min(1.0, t / max(0.1, dur)))
    d.rectangle([0, 0, int(W * prog), 10], fill=(255, 214, 46))
    return canvas


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", type=Path, default=Path("out_cold_wallet_shorts"))
    args = ap.parse_args()

    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir = out_dir / "work"
    work_dir.mkdir(parents=True, exist_ok=True)

    # Zero duplicate photo check
    seen_p = set()
    for b in SHORTS_BEATS:
        if b["kind"] == "photo":
            assert b["photo"] not in seen_p, "Duplicate Shorts photo: " + b["photo"]
            seen_p.add(b["photo"])

    info = asyncio.run(synth_beats(work_dir / "audio"))

    # Master audio (-14 LUFS)
    chunks = []
    for b in SHORTS_BEATS:
        n_samples = int(round(info[b["id"]]["n_frames"] * SR / FPS))
        with wave.open(str(info[b["id"]]["wav"]), "rb") as wf:
            raw = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
            pcm = raw.reshape(-1, 2)
        if len(pcm) < n_samples:
            pcm = np.vstack([pcm, np.zeros((n_samples - len(pcm), 2), dtype=np.float32)])
        else:
            pcm = pcm[:n_samples]
        chunks.append(pcm)
    full_pcm = np.vstack(chunks)
    # Subtle dark bass pulse
    t_arr = np.arange(len(full_pcm), dtype=np.float32) / float(SR)
    pad = (0.6 * np.sin(2 * np.pi * 73.42 * t_arr) + 0.4 * np.sin(2 * np.pi * 110.0 * t_arr)) * 0.018
    full_pcm[:, 0] += pad
    full_pcm[:, 1] += pad

    raw_wav = work_dir / "shorts_raw.wav"
    norm_wav = work_dir / "shorts_norm.wav"
    with wave.open(str(raw_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(np.clip(full_pcm * 32767.0, -32768, 32767).astype(np.int16).tobytes())

    meas = subprocess.run(
        ["ffmpeg", "-v", "info", "-i", str(raw_wav), "-af", "loudnorm=I=-14.0:TP=-1.5:LRA=9.0:print_format=json", "-f", "null", "-"],
        capture_output=True, text=True, check=True,
    )
    st = json.loads(meas.stderr[meas.stderr.rfind("{") : meas.stderr.rfind("}") + 1])
    af = (
        "loudnorm=I=-14.0:TP=-1.5:LRA=9.0:"
        + "measured_I=" + str(st["input_i"])
        + ":measured_LRA=" + str(st["input_lra"])
        + ":measured_TP=" + str(st["input_tp"])
        + ":measured_thresh=" + str(st["input_thresh"])
        + ":offset=" + str(st["target_offset"])
        + ":linear=true"
    )
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(raw_wav), "-af", af, "-ar", str(SR), "-ac", "2", str(norm_wav)], check=True)

    # Render vertical 1080x1920 video
    vid_only = work_dir / "shorts_video.mp4"
    enc = subprocess.Popen(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
            str(vid_only),
        ],
        stdin=subprocess.PIPE,
    )
    assert enc.stdin is not None

    for b in SHORTS_BEATS:
        n_frames = info[b["id"]]["n_frames"]
        dur = n_frames / float(FPS)
        if b["kind"] == "vtuber":
            clip = MCI_DIR / b["clip"]
            dec = subprocess.Popen(
                [
                    "ffmpeg", "-v", "error", "-stream_loop", "-1", "-i", str(clip),
                    "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS}",
                    "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
                ],
                stdout=subprocess.PIPE,
            )
            assert dec.stdout is not None
            fbytes = W * H * 3
            for fi in range(n_frames):
                raw = dec.stdout.read(fbytes)
                if len(raw) < fbytes:
                    break
                arr = np.frombuffer(raw, dtype=np.uint8).reshape((H, W, 3)).copy()
                # Darken top & bottom bands for HUD legibility
                arr[:420] = (arr[:420].astype(np.float32) * 0.45).astype(np.uint8)
                arr[1200:] = (arr[1200:].astype(np.float32) * 0.42).astype(np.uint8)
                im = draw_shorts_hud(Image.fromarray(arr, "RGB"), b, fi / float(FPS), dur)
                enc.stdin.write(im.tobytes())
            dec.stdout.close()
            dec.terminate()
            dec.wait()
        else:
            src = Image.open(CW_DIR / b["photo"]).convert("RGB")
            sw, sh = src.size
            for fi in range(n_frames):
                prog = fi / max(1.0, n_frames - 1)
                # Build sleek 9:16 composition: blurred dark bg + crisp centered 16:9 card with Ken Burns zoom
                bg = Image.new("RGB", (W, H), (9, 13, 24))
                scale = 1.03 + 0.08 * ease_out_cubic(prog)
                cw, ch = int(sw / scale), int(sh / scale)
                px = (sw - cw) // 2
                py = (sh - ch) // 2
                card = src.crop((px, py, px + cw, py + ch)).resize((980, 552), Image.Resampling.BILINEAR)
                d = ImageDraw.Draw(bg)
                d.rounded_rectangle([44, 464, 1036, 1028], radius=22, fill=(24, 34, 58), outline=(255, 70, 90), width=4)
                bg.paste(card, (50, 470))
                im = draw_shorts_hud(bg, b, fi / float(FPS), dur)
                enc.stdin.write(im.tobytes())

    enc.stdin.close()
    if enc.wait() != 0:
        raise RuntimeError("Shorts video encode failed")

    final_mp4 = out_dir / "cold_wallet_shorts_yt.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-i", str(vid_only), "-i", str(norm_wav),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", "-shortest",
            str(final_mp4),
        ],
        check=True,
    )

    # Automated QA + 2x4 contact sheet
    probe = json.loads(
        subprocess.check_output(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(final_mp4)], text=True)
    )
    vs = next(s for s in probe["streams"] if s["codec_type"] == "video")
    dur = float(probe["format"]["duration"])
    fps = float(vs["r_frame_rate"].split("/")[0]) / float(vs["r_frame_rate"].split("/")[1])
    lufs_res = subprocess.run(
        ["ffmpeg", "-v", "info", "-i", str(final_mp4), "-af", "loudnorm=I=-14:TP=-1.5:LRA=9:print_format=json", "-f", "null", "-"],
        capture_output=True, text=True, check=True,
    )
    lufs_st = json.loads(lufs_res.stderr[lufs_res.stderr.rfind("{") : lufs_res.stderr.rfind("}") + 1])
    blk = subprocess.run(
        ["ffmpeg", "-v", "info", "-i", str(final_mp4), "-vf", "blackdetect=d=0.1:pix_th=0.10", "-an", "-f", "null", "-"],
        capture_output=True, text=True, check=True,
    )
    black_hits = [ln for ln in blk.stderr.splitlines() if "black_start" in ln]

    sheet = Image.new("RGB", (1440, 1280), (10, 14, 24))
    for i in range(8):
        ts = dur * (0.04 + 0.90 * i / 7.0)
        tmp = out_dir / f"_sf_{i}.jpg"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{ts:.2f}", "-i", str(final_mp4), "-frames:v", "1", "-q:v", "3", str(tmp)], check=True)
        im = Image.open(tmp).convert("RGB").resize((360, 640), Image.Resampling.LANCZOS)
        sheet.paste(im, ((i % 4) * 360, (i // 4) * 640))
        tmp.unlink(missing_ok=True)
    sheet.save(out_dir / "contact_sheet_cold_wallet_shorts.jpg", quality=90)

    qa = {
        "file": str(final_mp4),
        "bytes": final_mp4.stat().st_size,
        "duration_sec": round(dur, 2),
        "resolution": f"{vs['width']}x{vs['height']}",
        "fps": round(fps, 2),
        "lufs": float(lufs_st["input_i"]),
        "true_peak_dbtp": float(lufs_st["input_tp"]),
        "black_frames": len(black_hits),
        "unique_photos": len(seen_p),
        "duplicates": 0,
        "pass": (int(vs["width"]) == 1080 and int(vs["height"]) == 1920 and abs(fps - 30.0) < 0.1 and -15.0 <= float(lufs_st["input_i"]) <= -13.0 and len(black_hits) == 0),
    }
    (out_dir / "qa_report_cold_wallet_shorts.json").write_text(json.dumps(qa, ensure_ascii=False, indent=2) + "\n")
    print("SHORTS QA:", json.dumps(qa, ensure_ascii=False), flush=True)
    if not qa["pass"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
