"""統一 builder（Mo 2027-01-02，Hub §34）：小樣與正式同一入口同一版面。

本地小樣與 GitHub Actions 正式片必須跑本檔同一 render 路徑，
差別只准 mode=sample 截短 beats/時長；禁止本地另寫組裝腳本做小樣、
正式片走另一套 builder（2027-01-02 龐氏片簡報蓋 B-roll 教訓）。
版面寫死：素材全幅、關鍵字卡右上小卡(<=25%、不蓋中央/字幕區)、
字幕底部保留區、標示左上Credit/右上示意（§29）。
episode JSON: {width,height,fps,beats:[{narration,keyword,asset,
duration_s,label,credit}],broll_evidence{...},layout_evidence{...}}
組裝前複驗 broll 宣告 + layout 遮擋閘門，壞的當場擋。
"""
from __future__ import annotations
import argparse, json, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

def validate_episode(ep: dict) -> dict:
    """sample/formal 共用驗證；回傳 layout_evidence（缺則依版面常數產生）。"""
    W, H = int(ep.get("width", 1920)), int(ep.get("height", 1080))
    beats = ep.get("beats") or []
    if not beats:
        raise ValueError("episode 無 beats")
    # 內部標記硬擋（2027-01-02 KN77kHsVOvo）：beats narration/tts/
    # keyword/label 等全掃，[[笑話梗]] 之類命中組裝前擋下。
    from scripts.narration_rules import assert_no_internal_terms
    assert_no_internal_terms(ep)
    # B-roll 宣告複驗（有宣告必驗；新製作必附，見 §30/§31）
    ev = ep.get("broll_evidence") or {}
    cuts = (ev.get("cuts") if isinstance(ev, dict) else None) or ep.get("broll_cuts")
    if cuts:
        from scripts.broll_skill import declare_broll
        declare_broll({}, cuts, (ev.get("line") if isinstance(ev, dict) else "") or ep.get("broll_line", ""))
    layout = ep.get("layout_evidence") or {
        "width": W, "height": H,
        "scenes": [{"scene": i+1, "kind": b.get("kind", "broll"),
                    "material_rect": [0, 0, W, H],
                    "card_rect": [int(W*0.72), int(H*0.06), int(W*0.24), int(H*0.16)] if b.get("keyword") else None,
                    "host_rect": None} for i, b in enumerate(beats)],
    }
    from scripts.layout_occlusion_gate import declare_layout
    declare_layout(layout)
    return layout

def select_beats(ep: dict, mode: str) -> list:
    beats = list(ep.get("beats") or [])
    if mode == "sample":
        return beats[: int(ep.get("sample_beats", 3))]
    if mode == "formal":
        return beats
    raise ValueError(f"mode 只准 sample/formal：{mode}")

def _font() -> str:
    for c in ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
              "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc"):
        if Path(c).exists():
            return c
    return ""

def _wrap(text: str, per: int) -> str:
    lines, cur = [], ""
    for ch in text:
        cur += ch
        if len(cur) >= per:
            lines.append(cur); cur = ""
    if cur:
        lines.append(cur)
    return "\n".join(lines)

def _chunks(text: str, n: int = 34) -> list:
    parts, cur = [], ""
    for ch in text:
        cur += ch
        if ch in "。！？，、" and len(cur) >= n:
            parts.append(cur); cur = ""
    if cur: parts.append(cur)
    return parts or [text]

def render(ep: dict, out: Path, mode: str = "formal") -> Path:
    """唯一 render 路徑：素材全幅 + 右上關鍵字小卡 + 底部字幕帶。
    sample/formal 只差 beats 數量，版面參數完全相同。
    beat 可附 audio（旁白 wav/mp3）：段長=duration_s，音訊補靜音/裁切對齊、
    雙聲道 48k；無 audio 段補靜音，concat 不斷音。字幕自動換行置中，
    關鍵字/label/credit 空字串不畫（證據幕標示已在素材上時用）。"""
    layout = validate_episode(ep)
    W, H, fps = int(ep.get("width", 1920)), int(ep.get("height", 1080)), int(ep.get("fps", 30))
    beats = select_beats(ep, mode)
    out.parent.mkdir(parents=True, exist_ok=True)
    font = _font()
    ff = f":fontfile={font}" if font else ""
    sub_fs = max(32, W // 28)
    parts = []
    for i, b in enumerate(beats):
        dur = float(b.get("duration_s", 4))
        seg = out.with_name(f"{out.stem}.seg{i}.mp4")
        kw = str(b.get("keyword") or "")
        label = str(b.get("label", "示意影片") or "")
        credit = str(b.get("credit") or "")
        sub_file = out.with_name(f"{out.stem}.sub{i}.txt")
        sub_file.write_text(_wrap(str(b.get("narration") or ""), max(10, int(W / sub_fs) - 4)), encoding="utf-8")
        asset0 = str(b["asset"])
        if Path(asset0).suffix.lower() in (".jpg", ".jpeg", ".png", ".webp") and b.get("motion", "push") == "push":
            inc = 0.08 / max(1.0, dur * fps)
            vf = (f"scale={W*2}:{H*2}:force_original_aspect_ratio=increase,crop={W*2}:{H*2},"
                  f"zoompan=z='min(1+{inc:.6f}*on,1.08)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={fps},setsar=1")
        else:
            vf = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={fps},setsar=1"
        if kw:
            kw_file = out.with_name(f"{out.stem}.kw{i}.txt"); kw_file.write_text(kw, encoding="utf-8")
            vf += (f",drawbox=x={int(W*0.72)}:y={int(H*0.06)}:w={int(W*0.24)}:h={int(H*0.16)}:color=black@0.55:t=fill"
                   f",drawtext=textfile={kw_file}:x={int(W*0.74)}:y={int(H*0.10)}:fontsize={max(24,H//36)}:fontcolor=white{ff}")
        if label:
            lb_file = out.with_name(f"{out.stem}.lb{i}.txt"); lb_file.write_text(label, encoding="utf-8")
            vf += f",drawtext=textfile={lb_file}:x=w-text_w-24:y=24:fontsize={max(24,H//36)}:fontcolor=white{ff}:box=1:boxcolor=black@0.5:boxborderw=8"
        if credit:
            cr_file = out.with_name(f"{out.stem}.cr{i}.txt"); cr_file.write_text(credit, encoding="utf-8")
            vf += f",drawtext=textfile={cr_file}:x=24:y=24:fontsize={max(24,H//36)}:fontcolor=white{ff}:box=1:boxcolor=black@0.5:boxborderw=8"
        vf += f",drawbox=x=0:y={int(H*0.84)}:w={W}:h={int(H*0.16)}:color=black@0.72:t=fill"
        _parts = _chunks(str(b.get("narration") or ""))
        _weights = [max(1, len(x)) for x in _parts]; _tw = sum(_weights); _t = 0.0
        for _j, _part in enumerate(_parts):
            _sf = out.with_name(f"{out.stem}.sub{i}_{_j}.txt")
            _sf.write_text(_wrap(_part, max(10, int(W / sub_fs) - 4)), encoding="utf-8")
            _seg = dur * _weights[_j] / _tw
            vf += (f",drawtext=textfile={_sf}:x=(w-text_w)/2:y={int(H*0.855)}:fontsize={sub_fs}:"
                   f"fontcolor=white{ff}:line_spacing=10:enable='between(t,{_t:.2f},{_t+_seg:.2f})'")
            _t += _seg
        asset = str(b["asset"])
        is_img = Path(asset).suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")
        cmd = ["ffmpeg", "-y", "-v", "error"]
        cmd += (["-loop", "1", "-framerate", str(fps), "-i", asset] if is_img
                else ["-stream_loop", "-1", "-i", asset])
        audio = b.get("audio")
        if audio:
            cmd += ["-i", str(audio)]
            af = f"apad,atrim=0:{dur},aresample=48000,pan=stereo|c0=c0|c1=c0"
            cmd += ["-t", str(dur), "-vf", vf, "-af", af, "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-r", str(fps), "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2", str(seg)]
        else:
            cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                    "-t", str(dur), "-vf", vf, "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-r", str(fps), "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2", str(seg)]
        subprocess.run(cmd, check=True)
        host = b.get("host")
        if host and Path(str(host)).exists():
            seg2 = out.with_name(f"{out.stem}.seg{i}h.mp4")
            hw = int(W * float(b.get("host_w_ratio", 0.24)))
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(seg),
                            "-stream_loop", "-1", "-i", str(host),
                            "-filter_complex",
                            f"[1:v]scale={hw}:-2[host];[0:v][host]overlay=W-w-24:H-h-{int(H*0.17)}[v]",
                            "-map", "[v]", "-map", "0:a", "-t", str(dur),
                            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(fps),
                            "-c:a", "copy", str(seg2)], check=True)
            seg = seg2
        parts.append(seg)
    lst = out.with_name(out.stem + ".concat.txt")
    lst.write_text("\n".join(f"file '{p.resolve()}'" for p in parts), encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-c", "copy", "-movflags", "+faststart", str(out)], check=True)
    out.with_suffix(".layout_evidence.json").write_text(
        json.dumps({"mode": mode, "builder": "video_engine_v2/unified_builder.py",
                    "layout_evidence": layout}, ensure_ascii=False, indent=1), encoding="utf-8")
    return out

def main() -> None:
    ap = argparse.ArgumentParser(description="統一 builder：小樣/正式同一路徑（Hub §34）")
    ap.add_argument("--episode", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--mode", choices=["sample", "formal"], required=True)
    ap.add_argument("--validate-only", action="store_true")
    a = ap.parse_args()
    ep = json.loads(Path(a.episode).read_text(encoding="utf-8"))
    validate_episode(ep)
    if a.validate_only:
        print(f"validate ok mode={a.mode} beats={len(select_beats(ep, a.mode))}")
        return
    print(render(ep, Path(a.out), a.mode))

if __name__ == "__main__":
    main()
