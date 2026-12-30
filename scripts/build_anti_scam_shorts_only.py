"""防詐騙引流 Shorts 單獨重做（不重做主片；Mo 2026-12-30 LINE集 Shorts 版面升級）。

版面 v2（1080x1920，填滿、零深藍空白）：
- 標題帶 0-180，headline 72px 黃字
- 真截圖高 900（y180-1080，寬依比例 664-886，舊版僅約472寬），紅框邊，
  背景為同截圖放大模糊填滿（不再深藍空白）；三幕輪用 shot1/2/3 不重複
- 判別句大字帶 y1080-1210，紅底白字 48px 一行
- 主播寬 840（y1210-約1683，舊版540）
- 字幕保留區 y1683-1920 黑帶，62px（舊版54），最上層零遮擋
音訊：Azure 既定雙主持 1.2 倍（builder tts/prosody），concat 後 loudnorm
-14 LUFS，check_stereo_balance 雙聲道閘門擋交付（舊版 Shorts 閘門被關閉）。
模式：SHORTS_MODE=build（預設，上傳新 Shorts unlisted，不刪舊）；
SHORTS_MODE=delete_old（新版逐幀確認後，刪 state.old_shorts_id 並寫回）。
不觸碰主片、不觸碰 anti_scam_episode.yml（中華電信集並行製作中）。
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("ANTI_SCAM_EP_DIR",
                      "assets/anti_scam/line_fake_verify_redo_2026-12-30")
from scripts import build_anti_scam_episode as B
from scripts.audio_channel_gate import MONO_TO_STEREO_AF, check_stereo_balance

SHOT_KEYS = ["shot1", "shot2", "shot3"]

def render_shorts_v2(ep, shots):
    from PIL import Image
    audios, chars = [], 0
    for i, l in enumerate(ep["shorts_lines"]):
        a = B.OUT / f"shorts_v2_{i}.mp3"
        chars += B.tts(l["text"], l["speaker"], a)
        audios.append(a)
    scenes = []
    for i, (l, a) in enumerate(zip(ep["shorts_lines"], audios)):
        d = B.dur(a) + 0.2
        out = B.OUT / f"shorts_v2_scene_{i}.mp4"
        key = SHOT_KEYS[i % len(SHOT_KEYS)]
        shot_path = shots[key]
        with Image.open(shot_path) as im:
            sw = int(900 * im.width / im.height) // 2 * 2
        sx = (1080 - sw) // 2
        host = B.host_clip(l["speaker"], "explain")
        fc = (
            f"[0:v]scale=1080:1920:force_original_aspect_ratio=increase,"
            f"crop=1080:1920,gblur=sigma=42,eq=brightness=-0.32:saturation=0.85[bg];"
            f"[0:v]scale={sw}:900[shot];[1:v]scale=840:-2[host];"
            f"[bg][shot]overlay=x={sx}:y=180[tmp];"
            f"[tmp][host]overlay=x=(W-w)/2:y=1210,"
            f"drawbox=x={sx-4}:y=176:w={sw+8}:h=908:color=0xE61E28:t=6,"
            f"drawbox=x=0:y=0:w=iw:h=180:color=black@0.72:t=fill,"
            f"drawtext=fontfile={B.FONT_B}:text='{B.esc(ep.get('shorts_headline','防詐騙宣導'))}':"
            f"fontcolor=0xFFD166:fontsize=72:x=(w-text_w)/2:y=52,"
            f"drawbox=x=0:y=1080:w=iw:h=130:color=0xB3121F@0.94:t=fill,"
            f"drawtext=fontfile={B.FONT_B}:text='{B.esc(ep['one_line_verdict'])}':"
            f"fontcolor=white:fontsize=48:x=(w-text_w)/2:y=1120,"
            f"drawbox=x=0:y=1683:w=iw:h=237:color=black@0.88:t=fill")
        for ci, (ca, cb, txt) in enumerate(B.sub_chunks(l["text"], d, per=13)):
            sf = B.OUT / f"ssub_v2_{i}_{ci}.txt"; sf.write_text(txt, "utf-8")
            fc += (f",drawtext=fontfile={B.FONT_B}:textfile={sf}:"
                   f"fontcolor=white:fontsize=62:x=(w-text_w)/2:y=1762:"
                   f"enable='between(t\\,{ca:.2f}\\,{cb:.2f})'")
        fc += "[v]"
        B.run(["ffmpeg", "-y", "-loop", "1", "-i", str(shot_path),
               "-stream_loop", "-1", "-i", str(host), "-i", str(a),
               "-filter_complex", fc, "-map", "[v]", "-map", "2:a",
               "-t", f"{d:.2f}", "-af", f"apad,{MONO_TO_STEREO_AF}",
               "-ac", "2", "-r", "30", "-c:v", "libx264",
               "-preset", "veryfast", "-crf", "19", "-c:a", "aac",
               "-ar", "48000", str(out)])
        scenes.append(out)
    lst = B.OUT / "shorts_v2_list.txt"
    lst.write_text("\n".join(f"file '{s.name}'" for s in scenes))
    raw = B.OUT / "shorts_v2_raw.mp4"
    B.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
           "-c", "copy", str(raw)])
    out = B.OUT / "shorts.mp4"
    B.run(["ffmpeg", "-y", "-i", str(raw), "-af",
           "loudnorm=I=-14:TP=-2.5:LRA=11", "-map", "0:v", "-map", "0:a",
           "-c:v", "copy", "-c:a", "aac", "-ar", "48000", "-ac", "2",
           str(out)])
    return out, B.dur(out), chars

def main():
    ep = json.loads((B.EP_DIR / "episode.json").read_text("utf-8"))
    state_p = B.EP_DIR / "state.json"
    state = json.loads(state_p.read_text("utf-8"))
    mode = os.environ.get("SHORTS_MODE", "build")
    yt = B.yt_client()
    if mode == "delete_old":
        old = state.get("old_shorts_id")
        assert old and old != state.get("shorts_id"), f"無待刪舊Shorts: {state}"
        yt.videos().delete(id=old).execute()
        print("DELETED_OLD_SHORTS", old)
        state["old_shorts_deleted"] = old
        state.pop("old_shorts_id", None)
        state_p.write_text(json.dumps(state, ensure_ascii=False, indent=1), "utf-8")
        B.commit_state_back(state_p)
        return
    assert state.get("main_id"), "主片ID缺失，擋下"
    main_id = state["main_id"]
    shots = B.fetch_shots(ep)
    mp4, dur_s, chars = render_shorts_v2(ep, shots)
    audio = check_stereo_balance(str(mp4))  # 雙聲道閘門，擋交付
    print("shorts audio gate", audio)
    probe = B.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                   "-show_entries", "stream=width,height,r_frame_rate",
                   "-of", "json", str(mp4)]).stdout
    print("probe", probe)
    desc = f"https://www.youtube.com/watch?v={main_id}\n" + ep.get("shorts_desc", "")
    new_id = B.upload(yt, mp4, ep["shorts_title"], desc, ep["tags"])
    B.run(["ffmpeg", "-y", "-i", str(mp4), "-vf", "fps=1/2",
           str(B.OUT / "shorts_frame_%03d.jpg")])
    evidence = {"episode": ep["topic_key"], "main_id": main_id,
                "old_shorts_id": state.get("shorts_id"), "new_shorts_id": new_id,
                "duration_sec": dur_s, "azure_chars_new": chars,
                "voices": B.VOICES, "speech_rate_factor": 1.2,
                "audio_gate": audio, "probe": json.loads(probe),
                "layout": "v2 shot_h900 host_w840 headline72 verdict48 sub62"}
    (B.OUT / "evidence.json").write_text(
        json.dumps(evidence, ensure_ascii=False, indent=1), "utf-8")
    state["old_shorts_id"] = state.get("shorts_id")
    state["shorts_id"] = new_id
    state["shorts_duration_sec"] = dur_s
    state["shorts_layout"] = "v2_fill_2026-12-30"
    state_p.write_text(json.dumps(state, ensure_ascii=False, indent=1), "utf-8")
    print("UPLOADED_NEW_SHORTS_UNLISTED", json.dumps(evidence, ensure_ascii=False))
    B.commit_state_back(state_p)

if __name__ == "__main__":
    main()
