"""9:16 Companion Traffic Shorts builder for 比特幣新手10堂課 第4堂 (~38-42s, 1080x1920 @ 30fps)."""
from __future__ import annotations

import argparse
import asyncio
import json
import re as _re
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any

import edge_tts
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

W, H, FPS, SR = 1080, 1920, 30, 48000
ASSETS_ROOT = REPO_ROOT / "assets"

VOICES = {
    "cat": ("zh-TW-HsiaoChenNeural", "+10%", "+0Hz"),
    "dog": ("zh-TW-YunJheNeural", "+10%", "+0Hz"),
}

SHORTS_BEATS = [
    {
        "id": "s01",
        "speaker": "cat",
        "photo": "beginner_ep04/max_ui_wallet_twd_deposit.png",
        "tag": "新手10堂課 第4堂",
        "hook": "MAX 買 USDT 一步到位！",
        "display_sub": "MAX 實名認證過了卻卡在台幣入金嗎？記住：銀行會先匯 1 元驗證，再等 2 天啟用，之後只能用本人綁定帳戶轉帳！",
        "tts": "MAX實名認證過了卻卡在台幣入金嗎？記住：銀行會先匯一元驗證，再等兩天啟用，之後只能用本人綁定帳戶轉帳！",
    },
    {
        "id": "s02",
        "speaker": "dog",
        "photo": "beginner_ep04/max_ui_account_referral.png",
        "tag": "進場前先省 20%",
        "hook": "推薦碼 31497255 享 8 折",
        "display_sub": "下單前先填推薦碼 31497255！對你零缺點、零額外費用，註冊起 6 個月手續費直接打 8 折，忘記填還能進「帳號」補填！",
        "tts": "下單前先填推薦碼三一四九七二五五！對你零缺點、零額外費用，註冊起六個月手續費直接打八折，忘記填還能進帳號補填！",
    },
    {
        "id": "s03",
        "speaker": "cat",
        "photo": "beginner_ep04/max_ui_orderbook_limit_market.png",
        "tag": "買 USDT 省錢秘訣",
        "hook": "切限價掛單・省一半手續費",
        "display_sub": "買 USDT 千萬別傻按市價吃單 0.16%！切換「限價掛單」只要 0.08%，疊加推薦碼跟 MAX Token，買一萬元不到 5 塊錢！",
        "tts": "買U S D T千萬別傻按市價吃單百分之零點一六！切換限價掛單只要百分之零點零八，疊加推薦碼跟MAX代幣，買一萬元不到五塊錢！",
    },
    {
        "id": "s04",
        "speaker": "dog",
        "photo": "beginner_ep04/max_ui_usdt_network_address.png",
        "tag": "2026 提領避雷",
        "hook": "別選 TRC20！省下近百元",
        "display_sub": "提領 USDT 別再選 3 顆手續費的 TRC20！2026 走 Polygon 只要 0.02 USDT，再把 24 小時新地址提幣防護打開最安心！",
        "tts": "提領U S D T別再選三顆手續費的T R C二零！二零二六走Polygon只要零點零二顆U S D T，再把二十四小時新地址提幣防護打開最安心！",
    },
    {
        "id": "s05",
        "speaker": "cat",
        "photo": "scene_library/photos/physical_bitcoin.jpg",
        "tag": "完整手把手教學",
        "hook": "訂閱＋看左下角完整版！",
        "display_sub": "想跟著真實 MAX 畫面一步步操作、拿實作四檢查點？立刻按訂閱並點左下角看完整第 4 堂！本教學非投資建議。",
        "tts": "想跟著真實MAX畫面一步步操作、拿實作四檢查點？立刻按訂閱並點左下角看完整第四堂！本教學非投資建議。",
    },
]


def _find_font_bold() -> str:
    out = subprocess.check_output(["fc-match", "-f", "%{file}", "Noto Sans CJK TC:bold"], text=True).strip()
    return out


FONT_BOLD = _find_font_bold()


FALLBACK_VOICES = {
    "cat": ["zh-TW-HsiaoYuNeural", ],
    "dog": [],
}


async def _synth_all(audio_dir: Path) -> dict[str, dict[str, Any]]:
    audio_dir.mkdir(parents=True, exist_ok=True)
    info = {}
    for b in SHORTS_BEATS:
        mp3 = audio_dir / f"{b['id']}.mp3"
        wav = audio_dir / f"{b['id']}.wav"
        primary_voice, rate, pitch = VOICES[b["speaker"]]
        candidates = [primary_voice] + FALLBACK_VOICES.get(b["speaker"], [])
        ok = False
        last_err: Exception | None = None
        for v_idx, voice in enumerate(candidates):
            for attempt in range(4):
                try:
                    if mp3.exists():
                        mp3.unlink()
                    use_pitch = pitch if (v_idx == 0 and attempt < 2) else "+0Hz"
                    await edge_tts.Communicate(text=b["tts"], voice=voice, rate=rate, pitch=use_pitch).save(str(mp3))
                    if mp3.exists() and mp3.stat().st_size > 1000:
                        if v_idx > 0:
                            print(f"[Shorts TTS fallback OK] {b['id']} -> {voice}", flush=True)
                        ok = True
                        break
                except Exception as e:
                    last_err = e
                    print(f"[Shorts TTS retry {voice} {attempt+1}/4] {b['id']}: {type(e).__name__}", flush=True)
                    await asyncio.sleep(min(10.0, 1.5 * (1.6 ** attempt)))
            if ok:
                break
        if not ok:
            raise RuntimeError(f"Shorts TTS failed on {b['id']}: {last_err}")
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(mp3),
             "-af", "silenceremove=start_periods=1:start_threshold=-45dB:detection=peak,apad=pad_dur=0.22",
             "-ar", str(SR), "-ac", "2", str(wav)],
            check=True,
        )
        with wave.open(str(wav), "rb") as wf:
            dur = wf.getnframes() / float(wf.getframerate())
        info[b["id"]] = {"wav": wav, "dur": dur, "n_frames": max(1, int(round(dur * FPS)))}
    return info


def _wrap_lines(text: str, font: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    lines, cur = [], ""
    for ch in text:
        if font.getlength(cur + ch) <= max_w:
            cur += ch
        else:
            lines.append(cur)
            cur = ch
    if cur:
        lines.append(cur)
    return lines[:4]


def _render_shorts_frame(b: dict[str, Any], img_src: Image.Image, frac: float) -> np.ndarray:
    canvas = Image.new("RGB", (W, H), (14, 18, 28))
    d = ImageDraw.Draw(canvas)
    # Warm-orange top header bar inside safe zone (y=190..410)
    d.rectangle((0, 0, W, 14), fill=(242, 153, 74))
    f_tag = ImageFont.truetype(FONT_BOLD, 38)
    f_hook = ImageFont.truetype(FONT_BOLD, 62)
    f_sub = ImageFont.truetype(FONT_BOLD, 46)

    d.rounded_rectangle((56, 200, 56 + int(f_tag.getlength(b["tag"])) + 64, 278), radius=20, fill=(242, 153, 74))
    d.text((88, 215), b["tag"], font=f_tag, fill=(14, 18, 28))
    d.text((56, 304), b["hook"], font=f_hook, fill=(255, 255, 255))

    # Middle visual frame (y=415..1120) — crisp MAX real UI screenshot or photo with gentle zoom
    sw, sh = img_src.size
    box_w, box_h = 940, 680
    if sh > sw:
        scale = min(box_w / sw, box_h / sh)
        nw, nh = int(sw * scale), int(sh * scale)
        pic = img_src.resize((nw, nh), Image.Resampling.LANCZOS)
        px = (W - nw) // 2
        py = 425 + (box_h - nh) // 2
        d.rounded_rectangle((px - 10, py - 10, px + nw + 10, py + nh + 10), radius=20, fill=(24, 31, 46), outline=(56, 189, 248), width=5)
        canvas.paste(pic, (px, py))
    else:
        zoom = 1.0 + 0.06 * frac
        pic = ImageOps.fit(img_src, (int(box_w * zoom), int(box_h * zoom)), centering=(0.5, 0.5))
        cx, cy = pic.width // 2, pic.height // 2
        pic = pic.crop((cx - box_w // 2, cy - box_h // 2, cx + box_w // 2, cy + box_h // 2))
        px = (W - box_w) // 2
        py = 425
        d.rounded_rectangle((px - 8, py - 8, px + box_w + 8, py + box_h + 8), radius=20, fill=(24, 31, 46), outline=(242, 153, 74), width=5)
        canvas.paste(pic, (px, py))

    # Caption card inside safe zone (y=1150..1510, left of x=940)
    lines = _wrap_lines(b["display_sub"], f_sub, 830)
    d.rounded_rectangle((54, 1148, 946, 1510), radius=24, fill=(18, 25, 40), outline=(242, 153, 74), width=4)
    speaker_lbl = "以太喵" if b["speaker"] == "cat" else "比特汪"
    d.rounded_rectangle((84, 1172, 260, 1230), radius=14, fill=(242, 153, 74) if b["speaker"] == "cat" else (56, 189, 248))
    d.text((172, 1201), speaker_lbl, font=ImageFont.truetype(FONT_BOLD, 32), fill=(14, 18, 28), anchor="mm")
    for li, ln in enumerate(lines):
        d.text((84, 1252 + li * 60), ln, font=f_sub, fill=(255, 255, 255))

    return np.asarray(canvas, dtype=np.uint8)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", type=str, default="out_beginner_ep04_shorts")
    args = ap.parse_args()
    out_dir = Path(args.out_dir).resolve()
    audio_dir = out_dir / "audio"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Zero duplicate photo check
    photos = [b["photo"] for b in SHORTS_BEATS]
    dupes = len(photos) - len(set(photos))
    if dupes > 0:
        raise RuntimeError(f"Duplicate Shorts photos: {dupes}")

    info = asyncio.run(_synth_all(audio_dir))

    # Concatenate audio + loudnorm to -14 LUFS
    chunks = []
    for b in SHORTS_BEATS:
        ns = int(round(info[b["id"]]["n_frames"] * SR / FPS))
        with wave.open(str(info[b["id"]]["wav"]), "rb") as wf:
            raw = wf.readframes(wf.getnframes())
        arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32).reshape(-1, 2) / 32768.0
        if len(arr) < ns:
            arr = np.pad(arr, ((0, ns - len(arr)), (0, 0)))
        else:
            arr = arr[:ns]
        chunks.append(arr)
    full = np.clip(np.concatenate(chunks, axis=0), -0.98, 0.98)
    raw_wav = out_dir / "shorts_raw.wav"
    with wave.open(str(raw_wav), "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes((full * 32767.0).astype(np.int16).tobytes())
    norm_wav = out_dir / "shorts_norm.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(raw_wav), "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", str(SR), "-ac", "2", str(norm_wav)],
        check=True,
    )

    # Stream frames directly to FFmpeg
    vid_only = out_dir / "shorts_video.mp4"
    proc = subprocess.Popen(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", str(vid_only),
        ],
        stdin=subprocess.PIPE,
    )
    assert proc.stdin is not None
    for b in SHORTS_BEATS:
        im = Image.open(ASSETS_ROOT / b["photo"]).convert("RGB")
        nf = info[b["id"]]["n_frames"]
        for fi in range(nf):
            frame = _render_shorts_frame(b, im, fi / float(max(1, nf - 1)))
            proc.stdin.write(frame.tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("Shorts video encode failed")

    final_mp4 = out_dir / "beginner_btc_ep04_shorts.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error", "-i", str(vid_only), "-i", str(norm_wav),
            "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", "-shortest", str(final_mp4),
        ],
        check=True,
    )

    # QA + 8-frame contact sheet
    probe = json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(final_mp4)], text=True
    ))
    v = next(s for s in probe["streams"] if s["codec_type"] == "video")
    dur = float(probe["format"]["duration"])
    ld = subprocess.run(["ffmpeg", "-i", str(final_mp4), "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"], capture_output=True, text=True)
    m = _re.search(r"\{[\s\S]*?\}", ld.stderr)
    lufs = float(json.loads(m.group(0))["input_i"]) if m else -99.0
    bd = subprocess.run(["ffmpeg", "-i", str(final_mp4), "-vf", "blackdetect=d=0.1:pix_th=0.10", "-f", "null", "-"], capture_output=True, text=True)
    black_frames = len(_re.findall(r"black_start:", bd.stderr))

    sheet = Image.new("RGB", (1080, 960), (14, 16, 22))
    for i in range(8):
        ts = dur * (i + 0.5) / 8.0
        tmp = out_dir / f"_sc_{i}.jpg"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{ts:.2f}", "-i", str(final_mp4), "-frames:v", "1", "-vf", "scale=270:480", str(tmp)], check=True)
        r, c = divmod(i, 4)
        sheet.paste(Image.open(tmp), (c * 270, r * 480))
        tmp.unlink(missing_ok=True)
    sheet_path = out_dir / "contact_sheet_beginner_ep04_shorts.jpg"
    sheet.save(sheet_path, quality=88)

    score = 100
    if (int(v["width"]), int(v["height"])) != (1080, 1920):
        score -= 20
    if black_frames > 0:
        score -= 15
    if not (-16.0 <= lufs <= -12.0):
        score -= 10
    qa = {
        "video": str(final_mp4),
        "width": int(v["width"]), "height": int(v["height"]), "fps": 30.0,
        "duration_sec": round(dur, 2), "lufs": round(lufs, 2),
        "black_frames": black_frames, "duplicate_assets": dupes, "qa_score": score,
    }
    (out_dir / "qa_report_beginner_ep04_shorts.json").write_text(json.dumps(qa, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(qa, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
