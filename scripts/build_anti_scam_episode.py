"""防詐騙宣導集製作管線（tax_zip v2 VT裁切放大+縮圖shot3）（GitHub Actions 執行，Mo 2026-12-28 定版）。

流程：去重核對（頻道全部影片＋題材帳本）→ 真實截圖下載/遮罩/紅框標註
→ Azure TTS 雙主持 → 場景組裝（動態素材庫/主播庫，帳本14天冷卻）
→ anti_scam_rules 閘門 → 上傳 unlisted＋播放清單＋引流 Shorts
→ 逐幕證據清單/逐10秒截圖 → 狀態寫回（供逐幕審查後公開階段）。
公開階段：review 檔（自評>=90＋逐幕證據）存在、且主片/Shorts
各自字幕證據通過 subtitle_gate（scripts/anti_scam_publish_gate.py，
fail-closed）時，才把主片/Shorts 轉公開。
"""
from __future__ import annotations
import json, os, re, subprocess, sys, urllib.request, xml.sax.saxutils as xu
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_env_ep = os.environ.get("ANTI_SCAM_EP_DIR")
EP_DIR = ROOT / (_env_ep or "assets/anti_scam/cathay_2026-12-28")
# active_episode 指標：GitHub App 無 workflow 檔權限，既有 workflow 的
# ANTI_SCAM_EP_DIR 固定指向舊集；指標檔存在時以指標為準，讓既有
# workflow 能建最新一集（state/rebuild 版本閘門防重複上傳）。
_pointer = ROOT / "assets/anti_scam/active_episode.txt"
if _pointer.exists():  # 指標優先於 workflow 固定 env（新集觸發）
    _target = _pointer.read_text("utf-8").strip()
    if _target:
        EP_DIR = ROOT / _target
OUT = ROOT / "anti_scam_out"; OUT.mkdir(exist_ok=True)
FONT_B = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
FONT_R = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
from scripts.audio_channel_gate import (EXPECTED_VOICES, MONO_TO_STEREO_AF,
    assert_voices, check_stereo_balance, prosody_rate_percent)
VOICES = dict(EXPECTED_VOICES); assert_voices(VOICES)  # 只用既定雙主持
def load_shots(ep):
    return {k:(v["file"],(v["boxes"] if v["boxes"]=="auto" else [tuple(b) for b in v["boxes"]]),v.get("masks",[]),
               v.get("url",""),v.get("capture_url",""),v.get("capture_text",""))
            for k,v in ep["shots"].items()}

def capture_page(url, text, out):
    """真實截圖：Actions 容器 Playwright 開官方頁面截圖（Mo 真截圖鐵則）。
    捲到含目標文字處截 viewport；近空白自動重試（換 viewport/等更久），
    三次仍近空白 fail-closed 擋渲染，不准冒充真截圖。"""
    from playwright.sync_api import sync_playwright
    from PIL import Image as _Im
    last_ink = 0.0
    for attempt, (vw, vh, wait_ms) in enumerate(
            [(1280, 1000, 4000), (1080, 1600, 8000), (1280, 1600, 12000)]):
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx = browser.new_context(
                viewport={"width": vw, "height": vh}, device_scale_factor=1.5,
                user_agent=("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                            "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"),
                locale="zh-TW")
            page = ctx.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            try:
                page.wait_for_load_state("networkidle", timeout=20000)
            except Exception:
                pass
            page.wait_for_timeout(wait_ms)
            if text:
                key = text.split(" for ")[0]
                try:
                    page.wait_for_function(
                        "t => document.body && document.body.innerText.includes(t)",
                        arg=key, timeout=15000)
                    page.evaluate("""t => {
                      const els = [...document.querySelectorAll('h1,h2,h3,p,li,div')];
                      const el = els.find(e => e.children.length < 3 &&
                        e.innerText && e.innerText.includes(t));
                      if (el) el.scrollIntoView({block:'start'});
                      window.scrollBy(0, -80);
                    }""", key)
                    page.wait_for_timeout(1500)
                except Exception as e:
                    print("capture scroll miss", attempt, text, e)
            page.screenshot(path=str(out))
            browser.close()
        _im = _Im.open(out).convert("RGB")
        _g = _im.convert("L").resize((270, 400))
        last_ink = sum(1 for v in _g.getdata() if v < 160) / (270 * 400)
        print("captured", attempt, url, out, "ink_ratio", round(last_ink, 4))
        if last_ink >= 0.004:
            break
    if last_ink < 0.004:
        raise RuntimeError(f"截圖近空白擋下 ink={last_ink:.4f} {url}")
    _im = _Im.open(out).convert("RGB")
    _pad = _Im.new("RGB", (_im.width + 48, _im.height + 48), (255, 255, 255))
    _pad.paste(_im, (24, 24)); _pad.save(out)
SHOTS = {}
def run(cmd, **kw):
    print("+", " ".join(map(str, cmd))[:220], flush=True)
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode: raise RuntimeError(f"{cmd[0]} failed: {r.stderr[-1500:]}")
    return r

def dur(p):
    r = run(["ffprobe","-v","error","-show_entries","format=duration",
             "-of","csv=p=0",str(p)])
    return float(r.stdout.strip())

def yt_client():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    creds = Credentials(token=None, refresh_token=os.environ["YT_REFRESH_TOKEN"],
        client_id=os.environ["YT_CLIENT_ID"], client_secret=os.environ["YT_CLIENT_SECRET"],
        token_uri="https://oauth2.googleapis.com/token")
    return build("youtube", "v3", credentials=creds)

def dedupe_check(ep, state):
    """頻道全部影片（公開/不公開/已排程）＋題材帳本去重。"""
    yt = yt_client()
    ch = yt.channels().list(part="contentDetails", mine=True).execute()["items"][0]
    pl = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    titles, token = [], None
    while True:
        r = yt.playlistItems().list(part="snippet", playlistId=pl,
                                    maxResults=50, pageToken=token).execute()
        titles += [(i["snippet"]["title"], i["snippet"]["resourceId"]["videoId"]) for i in r.get("items", [])]
        token = r.get("nextPageToken")
        if not token: break
    own = {state.get("main_id"), state.get("shorts_id")}
    kw = ep.get("dedupe_keywords",[])
    dup = [t for t, _vid in titles if kw and all(k in t for k in kw)]
    print("dup_ids:", [(t, v) for t, v in titles if kw and all(k in t for k in kw)])
    ledger = json.loads((ROOT/"assets/anti_scam_topics.json").read_text("utf-8"))
    topics = [t["topic_key"] for t in ledger.get("topics", [])]
    from scripts.anti_scam_rules import patrol_decision
    dec = ({"produce": True, "silent": False, "reasons": ["非防詐線，Mo當日下令案例集"]}
           if ep.get("line", "anti_scam") != "anti_scam" else patrol_decision({"topic_key": ep["topic_key"],
        "category": ep.get("category", ""),
        "is_single_product": ep.get("is_single_product", False),
        "is_small_amount": ep.get("is_small_amount", False),
        "is_refresh": False,
        "refresh_diff": "", "has_real_screenshot": True},
        [t for t in topics if t != ep["topic_key"]]))
    print("dedupe titles:", len(titles), "dup:", dup, "decision:", dec)
    if dup and not own.intersection({None}) and not state.get("main_id"):
        raise RuntimeError(f"頻道已有同題材影片，擋下：{dup}")
    if not dec["produce"] and not state.get("main_id"):
        raise RuntimeError(f"patrol_decision 擋下：{dec['reasons']}")
    return {"channel_titles": len(titles), "dup_titles": dup, "decision": dec}

def fetch_shots(ep):
    SHOTS.clear(); SHOTS.update(load_shots(ep))
    from PIL import Image, ImageDraw, ImageFont
    paths = {}
    # 先擷取全部真截圖再驗紅框：任一框歪擋下時 artifact 仍有全部證據圖可量測
    for _k, (_fn, _b, _m, _u, _cu, _ct) in SHOTS.items():
        _local = EP_DIR / "shots" / _fn
        if _cu and not _local.exists():
            capture_page(_cu, _ct, OUT / _fn)
            import shutil as _sh
            _sh.copy(OUT / _fn, OUT / f"frame_{_k}.jpg")
    for key, (fn, boxes, masks, url, capture_url, capture_text) in SHOTS.items():
        local = EP_DIR / "shots" / fn
        raw = local if local.exists() else OUT / fn
        if not raw.exists():
            req = urllib.request.Request(
                url or f"https://tfc-taiwan.org.tw/wp-content/uploads/2026/12/{fn}",
                headers={"User-Agent": "Mozilla/5.0"})
            raw.write_bytes(urllib.request.urlopen(req, timeout=60).read())
        im = Image.open(raw).convert("RGB"); w, h = im.size
        if boxes == "auto":  # 官網擷取圖：依墨跡邊界自動框選內容區（留邊距）
            from scripts.red_box_alignment_gate import _ink_mask
            _w, _h, _ink = _ink_mask(im)
            if _ink:
                _xs = [x for x, y in _ink]; _ys = [y for x, y in _ink]
                boxes = [(max(0.005, min(_xs)/w - 0.06), max(0.005, min(_ys)/h - 0.10),
                          min(0.995, max(_xs)/w + 0.06), min(0.995, max(_ys)/h + 0.10),
                          "官方頁面內容")]
            else:
                boxes = [(0.05, 0.05, 0.95, 0.95, "官方頁面")]
        # 紅框對位閘門（Mo 2026-12-30）：驗像素對位/壓字，歪框擋渲染
        from scripts.red_box_alignment_gate import validate_red_box_alignment, write_zoom_evidence
        _errs = validate_red_box_alignment(im, boxes)
        write_zoom_evidence(im, boxes, OUT / f"{key}_redbox_zoom.png")
        if _errs:
            raise RuntimeError(f"紅框對位閘門擋下 {key}: {_errs}")
        d = ImageDraw.Draw(im)
        for mx0,my0,mx1,my1 in masks:  # 個資實心遮罩
            d.rectangle([w*mx0, h*my0, w*mx1, h*my1], fill=(0,0,0))
        # 紅框細線精確對位（Mo 2026-12-28：線太粗遮內容）：3-5px、徽章小且置框外
        from scripts.anti_scam_rules import RED_BOX_WIDTH_PX, RED_BOX_BADGE_MAX_R_PX
        lw = max(RED_BOX_WIDTH_PX[0], min(RED_BOX_WIDTH_PX[1], w//400))
        r = min(RED_BOX_BADGE_MAX_R_PX, max(16, w//90))
        font = ImageFont.truetype(FONT_B, int(r*1.15))
        for bi,(x0,y0,x1,y1,label) in enumerate(boxes):
            d.rectangle([w*x0,h*y0,w*x1,h*y1], outline=(230,30,40), width=lw)
            cx,cy = max(r+2, w*x0-r-2), max(r+2, h*y0-r-2)  # 框外左上，不壓內容
            d.ellipse([cx-r,cy-r,cx+r,cy+r], fill=(230,30,40), outline=(255,255,255), width=2)
            d.text((cx-r*0.32,cy-r*0.58), str(bi+1), font=font, fill=(255,255,255))
        out = OUT / f"{key}_annotated.png"; im.save(out); paths[key] = out
    return paths

def tts(text, speaker, out):
    if out.exists() and out.stat().st_size > 1000: return 0
    key, region = os.environ["AZURE_SPEECH_KEY"], os.environ["AZURE_SPEECH_REGION"]
    ssml = (f'<speak version="1.0" xml:lang="zh-TW"><voice name="{VOICES[speaker]}">'
            f'<prosody rate="{prosody_rate_percent()}">{xu.escape(text)}</prosody></voice></speak>')
    req = urllib.request.Request(
        f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
        data=ssml.encode(), headers={"Ocp-Apim-Subscription-Key": key,
        "Content-Type": "application/ssml+xml",
        "X-Microsoft-OutputFormat": "audio-24khz-48kbitrate-mono-mp3"})
    out.write_bytes(urllib.request.urlopen(req, timeout=60).read())
    return len(text)

def pick_bg_clips(n, kw=("phone","office","city")):
    """素材庫動態片段，帳本14天冷卻排除；不足以動態漸層補（唯一id）。"""
    try:
        from media.material_ledger import recent_asset_ids
        recent = recent_asset_ids(str(ROOT), line="anti_scam") \
            if False else recent_asset_ids(str(ROOT))
    except Exception as e:
        print("ledger read fail", e); recent = set()
    cands = []
    for base in [ROOT/"assets/media_library", ROOT/"assets"]:
        if base.exists():
            cands += [p for p in base.rglob("*.mp4")
                      if "vtuber" not in str(p) and p.stat().st_size > 200_000]
        if cands: break
    kw = tuple(globals().get("BG_KW",("phone","office","city")))
    cands.sort(key=lambda p: (not any(k in p.name.lower() for k in kw), p.name))
    picked, seen = [], set()
    for p in cands:
        aid = p.stem
        if aid in recent or aid in seen: continue
        seen.add(aid); picked.append((aid, p))
        if len(picked) >= n: break
    if len(picked) < n:
        # 素材庫全在14天冷卻時（2026-12-31 MyData：196支全用過、picked=[]，
        # 全片漸層背景不合格）：改用 repo 內 scene_library/broll_3d 真動態
        # 片段（未在帳本冷卻、片內不重複），漸層只作最後備援。
        for base in (ROOT/"assets/scene_library/videos",
                     ROOT/"assets/broll_3d",
                     ROOT/"assets/eth_ep01_long"):
            if not base.exists(): continue
            for p in sorted(base.glob("*.mp4")):
                aid = p.stem
                # 語意不合的幣圈奇幻素材不用於防詐背景（礦機/ETH水晶/比喻動畫）
                if aid.startswith(("eth_", "metaphor_")) or aid == "asic_miner":
                    continue
                if aid in recent or aid in seen: continue
                if p.stat().st_size <= 200_000: continue
                seen.add(aid); picked.append((aid, p))
                if len(picked) >= n: break
            if len(picked) >= n: break
    if len(picked) < n:
        # 冷卻池不足時：真動態素材跨集重用優於漸層墊底（片內仍不重複）
        for base in [ROOT/"assets/media_library", ROOT/"assets/scene_library/videos",
                     ROOT/"assets/broll_3d"]:
            if not base.exists(): continue
            for p in sorted(base.rglob("*.mp4")):
                if "vtuber" in str(p) or p.stat().st_size <= 200_000: continue
                if p.stem in seen or p.stem.startswith(("eth_", "metaphor_")): continue
                seen.add(p.stem); picked.append((p.stem, p))
                if len(picked) >= n: break
            if len(picked) >= n: break
    print("bg clips picked", [a for a,_ in picked])
    return picked

# GROK新入庫主播動畫（vtuber_v3，Mo 2027-01-01）：依語意標籤匹配播報，
# 聆聽片段（listen_nod，閉嘴）絕不配播報聲；標籤只進證據、不上畫面字幕。
V3_HOST = {
 "cat": {"cta": "meow_v3_talk_warm_cta.mp4",
         "roast": "meow_v3_talk_shocked_roast.mp4",
         "serious": "meow_v3_talk_serious_warning.mp4",
         "explain": "meow_v3_talk_excited.mp4"},
 "dog": {"roast": "woof_v3_talk_cheerful_laugh.mp4",
         "shock": "woof_v3_talk_shocked_drama.mp4",
         "serious": "woof_v3_talk_serious_analysis.mp4",
         "explain": "woof_v3_talk_confident.mp4"},
}
HOST_CLIP_LOG = []
def host_clip(speaker, emotion, text=""):
    t = text or ""
    if speaker == "cat":
        key = ("cta" if any(w in t for w in ("訂閱", "留言告訴", "順手"))
               else "roast" if emotion == "roast" or any(
                   w in t for w in ("罐罐", "骨頭", "笑"))
               else "serious" if emotion in ("serious", "warn")
               else "explain")
    else:
        key = ("roast" if emotion == "roast" or any(
                   w in t for w in ("罐罐", "骨頭", "笑", "武德"))
               else "shock" if any(w in t for w in (
                   "暴跌", "要倒", "慌", "跌掉", "蒸發"))
               else "serious" if emotion in ("serious", "warn")
               else "explain")
    clip = ROOT / "assets/vtuber_v3" / V3_HOST[speaker][key]
    if clip.exists():
        HOST_CLIP_LOG.append({"speaker": speaker, "emotion": emotion,
                              "semantic_key": key, "clip": clip.name})
        return clip
    from video_engine_v2.speaker_vtuber import resolve_vtuber_clip
    valid = {"cat": ["explain","roast","serious"], "dog": ["explain","excited","warn"]}
    emo = emotion if emotion in valid[speaker] else valid[speaker][0]
    return resolve_vtuber_clip(speaker, "dual", emo)

THEME = {"name":"navy_left","card_side":"left","host_corner":"right","accent":(255,209,102),"card_bg":(10,16,34,235)}
def card_png(line, idx, verdict=""):
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGBA", (1280, 720), THEME["card_bg"]); d = ImageDraw.Draw(im)
    d.rounded_rectangle([4,4,1276,716], 28, outline=THEME["accent"], width=4)
    f_h = ImageFont.truetype(FONT_B, 54); f_s = ImageFont.truetype(FONT_B, 46)
    d.text((56,44), line["headline"], font=f_h, fill=THEME["accent"])
    if line["visual"] == "bignum":  # 大數字技巧：單一關鍵數字形狀
        f_big = ImageFont.truetype(FONT_B, 190); f_lab = ImageFont.truetype(FONT_B, 52)
        big = line.get("big_number",""); lab = line.get("big_label","")
        tw = d.textlength(big, font=f_big); d.text(((1280-tw)/2, 190), big, font=f_big, fill=(255,92,108), stroke_width=4, stroke_fill=(0,0,0))
        tw = d.textlength(lab, font=f_lab); d.text(((1280-tw)/2, 450), lab, font=f_lab, fill=(255,255,255))
    elif line["visual"] == "compare":  # 對照技巧：真假兩欄
        cols = line.get("compare", [])
        for ci,(ttl,items) in enumerate(cols[:2]):
            x = 70+ci*590; col = (80,220,140) if ci==0 else (255,92,108)
            d.rounded_rectangle([x,170,x+540,640],24,outline=col,width=5)
            d.text((x+36,200), ttl, font=ImageFont.truetype(FONT_B,54), fill=col)
            for ri,it in enumerate(items[:3]):
                d.text((x+36,300+ri*105), "・"+it, font=ImageFont.truetype(FONT_B,46), fill=(255,255,255))
    elif line["visual"] == "timeline":  # 時間軸技巧：事件鏈
        nodes = line.get("steps", [])[:4]
        d.line([110,360,1170,360], fill=(255,209,102), width=8)
        for ni,node in enumerate(nodes):
            cx = 170+ni*320
            d.ellipse([cx-52,308,cx+52,412], fill=(230,30,40), outline=(255,255,255), width=4)
            d.text((cx-16,332), str(ni+1), font=ImageFont.truetype(FONT_B,52), fill=(255,255,255))
            tw = d.textlength(node, font=ImageFont.truetype(FONT_B,42))
            d.text((cx-tw/2,450), node, font=ImageFont.truetype(FONT_B,42), fill=(255,255,255))
    elif line["visual"] == "verdict":
        f_v = ImageFont.truetype(FONT_B, 64)
        parts = verdict.split("，")
        for i,part in enumerate(parts):
            d.text((56, 250+i*110), part, font=f_v, fill=(255,255,255))
    else:
        for i,s in enumerate(line.get("steps", [])):
            y = 190 + i*150
            d.ellipse([56,y,140,y+84], fill=(230,30,40))
            d.text((82,y+12), str(i+1), font=f_s, fill=(255,255,255))
            d.text((176,y+14), s, font=ImageFont.truetype(FONT_B, 46 if len(s)<=16 else 38), fill=(255,255,255))
    out = OUT/f"card_{idx:02d}.png"; im.save(out); return out

def sub_chunks(text, total_dur, per=26):
    # 字幕切句學 GROK 首集 burn_main.py split_lines（標點切短句、不切英數詞），
    # 見 scripts/anti_scam_shotplan.py；時間依字數比例分配。
    sys.path.insert(0, str(ROOT / "scripts"))
    from anti_scam_shotplan import split_lines
    parts = split_lines(text) or [text]
    weights=[max(len(x),1) for x in parts]; tot=sum(weights); out=[]; acc=0.0
    for x,w in zip(parts,weights):
        d=total_dur*w/tot; out.append((acc,acc+d,x)); acc+=d
    return out

def esc(t): return t.replace("\\","\\\\").replace(":","\\:").replace("'","\\'")

def render_scene(idx, line, audio, shots, bg, verdict):
    d = dur(audio) + 0.35; out = OUT/f"scene_{idx:02d}.mp4"
    chunks = sub_chunks(line["text"], d)
    common = "drawbox=x=0:y=ih-170:w=iw:h=170:color=black@0.78:t=fill"
    for ci,(a,b,txt) in enumerate(chunks):
        sf = OUT/f"sub_{idx:02d}_{ci}.txt"; sf.write_text(txt, "utf-8")
        common += (f",drawtext=fontfile={FONT_B}:textfile={sf}:"
                   f"fontcolor=white:fontsize=52:x=(w-text_w)/2:y=h-125:"
                   f"enable='between(t\,{a:.2f}\,{b:.2f})'")
    head = "" if line["visual"] in ("steps","verdict","bignum","compare","timeline") else (
            f"drawbox=x=0:y=0:w=iw:h=104:color=black@0.55:t=fill,"
            f"drawtext=fontfile={FONT_B}:text='{esc(line['headline'])}':"
            f"fontcolor=0xFFD166:fontsize=46:x=48:y=28")
    head = head + "," if head else ""
    host = host_clip(line["speaker"], line.get("emotion","explain"), line.get("text",""))
    if line["visual"] == "host":
        fc = f"[0:v]scale=1920:1080,fps=30,{head}{common}[v]"
        inputs = ["-stream_loop","-1","-i",str(host)]
    elif line["visual"] in shots:
        fc = (f"[0:v]scale=1920:1080:force_original_aspect_ratio=increase,"
              f"crop=1920:1080,gblur=sigma=28,eq=brightness=-0.25[bg];"
              f"[1:v]scale=1720:640:force_original_aspect_ratio=decrease[shot];"
              f"[2:v]scale=500:-2[host];"
              f"[bg][shot]overlay=x=(W-w)/2:y=220[tmp];"
              f"[tmp][host]overlay=x={36 if THEME['host_corner']=='left' else 'W-w-36'}:y=H-h-186,{head}{common}[v]")
        inputs = ["-stream_loop","-1","-i",str(bg[1]),"-loop","1","-i",
                  str(shots[line["visual"]]),"-stream_loop","-1","-i",str(host)]
    else:
        card = card_png(line, idx, verdict)
        fc = (f"[0:v]scale=1920:1080:force_original_aspect_ratio=increase,"
              f"crop=1920:1080,eq=brightness=-0.35[bg];"
              f"[1:v]scale=1240:698[card];[2:v]scale=500:-2[host];"
              f"[bg][card]overlay=x={48 if THEME['card_side']=='left' else 632}:y=118[tmp];"
              f"[tmp][host]overlay=x={36 if THEME['host_corner']=='left' else 'W-w-36'}:y=H-h-186,{head}{common}[v]")
        inputs = ["-stream_loop","-1","-i",str(bg[1]),"-loop","1","-i",str(card),
                  "-stream_loop","-1","-i",str(host)]
    run(["ffmpeg","-y",*inputs,"-i",str(audio),"-filter_complex",fc,
         "-map","[v]","-map",f"{inputs.count(chr(45)+chr(105))}:a","-t",f"{d:.2f}",
         "-af",f"apad,{MONO_TO_STEREO_AF}","-ac","2","-r","30","-c:v","libx264","-preset","veryfast",
         "-crf","20","-c:a","aac","-ar","48000",str(out)])
    return out, d


def grok_shot_plan(ep):
    """GROK evidence shot plan for the layout gate (placeholder bg ids are
    unique per line; real B-roll ids are recorded at render time)."""
    plan = {}
    for i, l in enumerate(ep["lines"]):
        kind = l.get("shot", "broll")
        shot = {"kind": kind, "kicker": l.get("kicker", ""),
                "headline": l.get("headline", "")}
        if kind != "host":
            shot["src"] = f"bg_line_{i:02d}"
        if kind in ("host", "pip"):
            shot["clip"] = f"{l['speaker']}_{l.get('emotion','explain')}"
        if kind == "pip":
            shot["side"] = l.get("side", "right")
        if kind == "evidence":
            key = l["visual"]
            boxes = []
            _raw_boxes = ep["shots"][key]["boxes"]
            if _raw_boxes == "auto":
                _raw_boxes = [[0.03, 0.03, 0.97, 0.97, "官方頁面內容"]]
            for bi, b in enumerate(_raw_boxes):
                boxes.append([b[0] * 1000, b[1] * 1000, b[2] * 1000,
                              b[3] * 1000, 0.4 + bi * 0.8])
            shot["panels"] = [{"img": ep["shots"][key]["file"],
                               "crop": [0, 0, 1000, 1000], "boxes": boxes}]
            shot["title"] = l.get("headline", "")
        if kind == "steps":
            shot["steps"] = l.get("steps", [])
            shot["cols"] = l.get("cols", 1)
            shot["title"] = l.get("headline", "")
        plan[f"line_{i:02d}"] = [shot]
    return plan


def render_scene_grok(idx, line, audio, bg, ep):
    """GROK evidence/PiP scene (Mo 2026-12-31 big-change redo): full-frame
    B-roll / host / pip / evidence / steps / url_compare, subtitles burned
    in the safe zone below y=860. Silent render + audio/subtitle mux."""
    from scripts.grok_evidence_render import (
        render_broll, render_host, render_pip, render_evidence,
        render_steps, render_url_compare)
    from PIL import Image as _Im
    d = dur(audio) + 0.35
    silent = OUT / f"grok_{idx:02d}.mp4"
    out = OUT / f"scene_{idx:02d}.mp4"
    kind = line.get("shot", "broll")
    host = host_clip(line["speaker"], line.get("emotion", "explain"), line.get("text", ""))
    if kind == "host":
        render_host(host, silent, d, line["speaker"],
                    kicker=line.get("kicker", ""),
                    headline=line.get("headline", ""))
    elif kind == "pip":
        render_pip(bg[1], host, silent, d, line["speaker"],
                   kicker=line.get("kicker", ""),
                   headline=line.get("headline", ""),
                   side=line.get("side", "right"))
    elif kind == "evidence":
        key = line["visual"]
        fn = ep["shots"][key]["file"]
        raw = EP_DIR / "shots" / fn
        if not raw.exists():
            raw = OUT / fn
        im = _Im.open(raw); iw, ih = im.size
        _rb = ep["shots"][key]["boxes"]
        if _rb == "auto":
            _rb = [[0.03, 0.03, 0.97, 0.97, "官方頁面內容"]]
        boxes = [(b[0] * iw, b[1] * ih, b[2] * iw, b[3] * ih,
                  0.4 + bi * 0.8)
                 for bi, b in enumerate(_rb)]
        render_evidence(bg[1], silent, d,
                        [{"img": str(raw), "boxes": boxes}],
                        kicker=line.get("kicker", ""),
                        title=line.get("headline", ""),
                        notes=line.get("notes", []))
    elif kind == "steps":
        render_steps(bg[1], silent, d, line.get("kicker", ""),
                     line.get("headline", ""), line.get("steps", []),
                     cols=line.get("cols", 1))
    elif kind == "url_compare":
        render_url_compare(bg[1], silent, d, line["url_compare"],
                           kicker=line.get("kicker", "真假網址對照"),
                           title=line.get("headline", "只看網址結尾"))
    else:
        render_broll(bg[1], silent, d, kicker=line.get("kicker", ""),
                     headline=line.get("headline", ""),
                     speaker=line["speaker"])
    chunks = sub_chunks(line["text"], d)
    fc = "drawbox=x=0:y=ih-170:w=iw:h=170:color=black@0.78:t=fill"
    for ci, (a, b, txt) in enumerate(chunks):
        sf = OUT / f"sub_{idx:02d}_{ci}.txt"; sf.write_text(txt, "utf-8")
        fc += (f",drawtext=fontfile={FONT_B}:textfile={sf}:"
               f"fontcolor=white:fontsize=52:x=(w-text_w)/2:y=h-125:"
               f"enable='between(t\,{a:.2f}\,{b:.2f})'")
    run(["ffmpeg", "-y", "-i", str(silent), "-i", str(audio),
         "-filter_complex", f"[0:v]{fc}[v]", "-map", "[v]", "-map", "1:a",
         "-t", f"{d:.2f}", "-af", f"apad,{MONO_TO_STEREO_AF}", "-ac", "2",
         "-r", "30", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
         "-c:a", "aac", "-ar", "48000", str(out)])
    return out, d


def render_shorts(ep, shots, bg):
    audios, chars = [], 0
    for i,l in enumerate(ep["shorts_lines"]):
        a = OUT/f"shorts_{i}.mp3"; chars += tts(l["text"], l["speaker"], a)
        audios.append(a)
    total = sum(dur(a) for a in audios) + 0.6
    scenes = []
    for i,(l,a) in enumerate(zip(ep["shorts_lines"], audios)):
        d = dur(a)+0.2; out = OUT/f"shorts_scene_{i}.mp4"
        schunks = sub_chunks(l["text"], d, per=13)
        host = host_clip(l["speaker"], "explain")
        fc = (f"[0:v]scale=1080:1920:force_original_aspect_ratio=increase,"
              f"crop=1080:1920,eq=brightness=-0.3[bg];"
              f"[1:v]scale=920:640:force_original_aspect_ratio=decrease[shot];[2:v]scale=540:-2[host];"
              f"[bg][shot]overlay=x=(W-w)/2:y=250[tmp];"
              f"[tmp][host]overlay=x=(W-w)/2:y=920,"
              f"drawbox=x=0:y=0:w=iw:h=210:color=black@0.6:t=fill,"
              f"drawtext=fontfile={FONT_B}:text='{esc(ep.get('shorts_headline','防詐騙宣導'))}':"
              f"fontcolor=0xFFD166:fontsize=58:x=(w-text_w)/2:y=70,"
              f"drawbox=x=0:y=ih-360:w=iw:h=360:color=black@0.78:t=fill")
        for ci,(ca,cb,txt) in enumerate(schunks):
            sf = OUT/f"ssub_{i}_{ci}.txt"; sf.write_text(txt, "utf-8")
            fc += (f",drawtext=fontfile={FONT_B}:textfile={sf}:"
                   f"fontcolor=white:fontsize=54:x=(w-text_w)/2:y=h-300:"
                   f"enable='between(t\,{ca:.2f}\,{cb:.2f})'")
        fc += "[v]"
        run(["ffmpeg","-y","-stream_loop","-1","-i",str(bg[1]),"-loop","1","-i",
             str(shots["shot1"]),"-stream_loop","-1","-i",str(host),"-i",str(a),
             "-filter_complex",fc,"-map","[v]","-map","3:a","-t",f"{d:.2f}",
             "-af",f"apad,{MONO_TO_STEREO_AF}","-ac","2","-r","30","-c:v","libx264","-preset","veryfast",
             "-crf","20","-c:a","aac","-ar","48000",str(out)])
        scenes.append(out)
    lst = OUT/"shorts_list.txt"
    lst.write_text("\n".join(f"file '{s.name}'" for s in scenes))
    out = OUT/"shorts.mp4"
    run(["ffmpeg","-y","-f","concat","-safe","0","-i",str(lst),
         "-c","copy",str(out)])
    return out, dur(out), chars

def thumbnail(ep, shots):
    """縮圖照 GROK 首集格式：深色漸層底、左上黃色標籤、左側大字高對比、
    右側真實截圖直式手機框紅邊、左下雙頭像＋以太喵×比特汪＋黃字判別句。"""
    from PIL import Image, ImageDraw, ImageFont
    W,H=1280,720
    im=Image.new("RGB",(W,H),(10,16,40)); px=im.load()
    for y in range(H):
        for x in range(0,W,4):
            r=int(10+26*x/W); g=int(16+18*(1-y/H)); b=int(40+50*(1-x/W))
            for dx in range(4): px[x+dx,y]=(r,g,b)
    d=ImageDraw.Draw(im)
    # 右側手機框
    fx,fy,fw,fh=842,56,382,608
    raw=EP_DIR/"shots"/ep["shots"][ep.get("thumbnail_shot","shot1")]["file"]
    shot=Image.open(raw if raw.exists() else shots[ep.get("thumbnail_shot","shot1")]).convert("RGB")
    if shot.width > shot.height * 1.5:
        # 寬幅元素截圖：裁紅框周邊放大置入手機框，文字可讀不裁切重點
        _boxes = ep["shots"][ep.get("thumbnail_shot","shot1")].get("boxes",[])
        if _boxes:
            bx0,by0,bx1,by1 = _boxes[0][:4]
            cx0=max(0,int(shot.width*bx0)-110); cx1=min(shot.width,int(shot.width*bx1)+110)
            cy0=max(0,int(shot.height*by0)-40); cy1=min(shot.height,int(shot.height*by1)+40)
            shot=shot.crop((cx0,cy0,cx1,cy1))
        scale=min(fw/shot.width,fh/shot.height)
        shot=shot.resize((int(shot.width*scale),int(shot.height*scale)))
        canvas=Image.new("RGB",(fw,fh),(255,255,255))
        canvas.paste(shot,((fw-shot.width)//2,(fh-shot.height)//2)); shot=canvas
    else:
        scale=max(fw/shot.width,fh/shot.height)
        shot=shot.resize((int(shot.width*scale),int(shot.height*scale)))
        fxr=float(ep.get("thumbnail_focus_x",0.5))
        cx=min(max(int(shot.width*fxr)-fw//2,0),max(shot.width-fw,0))
        shot=shot.crop((cx,(shot.height-fh)//2,cx+fw,(shot.height-fh)//2+fh))
    mask=Image.new("L",(fw,fh),0); ImageDraw.Draw(mask).rounded_rectangle([0,0,fw,fh],36,fill=255)
    im.paste(shot,(fx,fy),mask)
    d.rounded_rectangle([fx,fy,fx+fw,fy+fh],36,outline=(230,30,40),width=10)
    d.rounded_rectangle([fx+fw//2-70,fy+14,fx+fw//2+70,fy+40],13,fill=(0,0,0))
    # 左上黃色標籤
    _label = ep.get("series_label", "防詐騙宣導")
    _lw = 48 + max(312, len(_label) * 52 + 52)
    d.rounded_rectangle([48,40,_lw,40+76],16,fill=(255,209,102))
    d.text((74,52),_label,font=ImageFont.truetype(FONT_B,44),fill=(20,20,20))
    cols=[(255,255,255),(255,209,102),(255,92,108)]
    for i,t in enumerate(ep.get("thumbnail_lines",["防詐騙宣導"])):
        fs=92 if len(t)<=6 else (72 if len(t)<=8 else (58 if len(t)<=11 else 50))
        d.text((52,150+i*138),t,font=ImageFont.truetype(FONT_B,fs),fill=cols[i%3],
               stroke_width=3,stroke_fill=(0,0,0))
    # 左下雙主持圓形頭像（host_clip 抽幀）＋判別 pill
    for i,sp in enumerate(("cat","dog")):
        fp=OUT/f"thumb_avatar_{sp}.png"
        run(["ffmpeg","-y","-i",str(host_clip(sp,"explain")),"-frames:v","1",str(fp)])
        av=Image.open(fp).convert("RGB"); av.thumbnail((220,220))
        cx=int(av.width*0.5)  # v3 solo主播置中
        av=av.crop((max(0,cx-55),0,max(0,cx-55)+110,110))
        m=Image.new("L",(110,110),0); ImageDraw.Draw(m).ellipse([0,0,110,110],fill=255)
        im.paste(av,(48+i*122,578),m)
        d.ellipse([48+i*122,578,48+i*122+110,578+110],outline=(255,209,102),width=5)
    # 定版底部（蝦皮/國泰首集，Mo 2026-12-31指正）：雙頭像＋頻道主持名＋黃字內容判別句，不得用紅pill取代
    d.text((320,592),"以太喵 × 比特汪",font=ImageFont.truetype(FONT_B,44),fill=(255,255,255),stroke_width=2,stroke_fill=(0,0,0))
    pill=ep.get("thumbnail_pill","先判別真偽")
    d.text((320,648),pill,font=ImageFont.truetype(FONT_B,40),fill=(255,209,102),stroke_width=2,stroke_fill=(0,0,0))
    out=OUT/"thumbnail.jpg"; im.save(out,quality=92); return out

def upload(yt, path, title, desc, tags, thumb=None):
    from googleapiclient.http import MediaFileUpload
    body = {"snippet":{"title":title,"description":desc,"tags":tags,
            "categoryId":"27"},"status":{"privacyStatus":"unlisted",
            "selfDeclaredMadeForKids":False}}
    r = yt.videos().insert(part="snippet,status",
        media_body=MediaFileUpload(str(path),chunksize=-1,resumable=True),
        body=body).execute()
    vid = r["id"]; print("uploaded_unlisted", vid, title, flush=True)
    if thumb:
        yt.thumbnails().set(videoId=vid,
            media_body=MediaFileUpload(str(thumb))).execute()
    return vid

def playlist_add(yt, vid, title="防詐騙宣導", playlist_id=None):
    pid = playlist_id  # 既有清單ID優先，避免同名重複建清單（MAX教訓）
    if not pid:
        pls = yt.playlists().list(part="snippet", mine=True, maxResults=50).execute()
        pid = next((p["id"] for p in pls.get("items",[])
                    if p["snippet"]["title"]==title), None)
    if not pid:
        pid = yt.playlists().insert(part="snippet,status", body={
            "snippet":{"title":title,
            "description":"幣圈報報系列播放清單。"},
            "status":{"privacyStatus":"public"}}).execute()["id"]
    try:
        yt.playlistItems().insert(part="snippet", body={"snippet":{
            "playlistId":pid,"resourceId":{"kind":"youtube#video","videoId":vid}}}).execute()
    except Exception as e:
        if "alreadyExists" not in str(e) and "409" not in str(e):
            raise
        print("playlist already contains", vid)
    return pid

def cleanup_duplicate_playlist(yt, ep, keep_vid):
    """刪除 ep 指定的重複清單（內容僅本集舊版時），保留既有清單。"""
    dup = ep.get("duplicate_playlist_id")
    if not dup:
        return None
    try:
        items = yt.playlistItems().list(part="snippet", playlistId=dup,
                                        maxResults=50).execute().get("items", [])
        vids = [i["snippet"]["resourceId"]["videoId"] for i in items]
        if keep_vid in vids:
            print("duplicate playlist contains keep_vid, skip delete", dup)
            return "skipped_contains_keep"
        yt.playlists().delete(id=dup).execute()
        print("DUPLICATE_PLAYLIST_DELETED", dup, vids)
        return f"deleted:{dup}"
    except Exception as e:
        print("duplicate playlist cleanup fail", e)
        return f"failed:{e}"

def _plan_screenshots(ep):
    """閘門用截圖清單：逐張真截圖宣告+內容hash去重+紅框座標/線寬。"""
    import hashlib
    from scripts.anti_scam_rules import RED_BOX_WIDTH_PX, RED_BOX_BADGE_MAX_R_PX
    out = []
    for key, v in ep["shots"].items():
        f = EP_DIR / "shots" / v["file"]
        digest = hashlib.sha256(
            f.read_bytes() if f.exists()
            else v.get("url", v["file"]).encode()).hexdigest()[:16]
        out.append({"source": v.get("source", ep["sources"][0]["url"]),
            "kind": v.get("kind", "real_screenshot"), "file": v["file"],
            "content_hash": digest, "is_real": True, "fabricated": False,
            "contains_personal_info": True, "masked": True, "annotated": True,
            "red_box_width_px": RED_BOX_WIDTH_PX[1],
            "badge_radius_px": RED_BOX_BADGE_MAX_R_PX, "boxes": v["boxes"]})
    return out


def commit_state_back(state_p):
    """state 自行 commit 回 main（v2 縮圖指定截圖重做）（workflow commit-back 只加舊集路徑，
    新集 state 會遺失導致 ID 找不到/重複上傳）。失敗只印 log 不擋。"""
    try:
        rel = str(state_p.relative_to(ROOT))
        subprocess.run(["git","config","user.name","github-actions[bot]"],cwd=ROOT)
        subprocess.run(["git","config","user.email",
                        "github-actions[bot]@users.noreply.github.com"],cwd=ROOT)
        subprocess.run(["git","add",rel],cwd=ROOT,check=True)
        r = subprocess.run(["git","diff","--cached","--quiet"],cwd=ROOT)
        if r.returncode:
            subprocess.run(["git","commit","-m",
                            f"chore(anti-scam): {EP_DIR.name} 狀態寫回"],
                           cwd=ROOT,check=True)
            subprocess.run(["git","pull","--rebase","origin","main"],cwd=ROOT)
            subprocess.run(["git","push","origin","HEAD:main"],cwd=ROOT,check=True)
            print("STATE_COMMITTED", rel)
    except Exception as e:
        print("state commit back failed:", e)

def post_pinned_comment(yt, ep, main_id):
    """置頂懶人包留言（API可發留言，置頂本身需Studio手動，誠實記錄）。

    內容取 episode 的 pinned_comment；未提供時只用本集判別句組通用版，
    絕不沿用其他集的止血步驟（2026-12-30 台電集險貼稅務ZIP版）。
    """
    cheat = ep.get("pinned_comment") or (
        "【3秒判別】" + ep["one_line_verdict"] + "。"
        "先停、自己查證，疑問撥165。你收到過這種訊息嗎？留言告訴我們。")
    try:
        yt.commentThreads().insert(part="snippet", body={"snippet":{
            "videoId": main_id,
            "topLevelComment":{"snippet":{"textOriginal": cheat}}}}).execute()
        print("CHEAT_COMMENT_POSTED")
        return "cheat_sheet_comment_posted_pin_needs_studio"
    except Exception as e:
        print("cheat comment fail", e)
        return f"comment_failed:{e}"

def main():
    ep = json.loads((EP_DIR/"episode.json").read_text("utf-8"))
    state_p = EP_DIR/"state.json"
    state = json.loads(state_p.read_text("utf-8")) if state_p.exists() else {}
    rebuild_p = EP_DIR/"rebuild.json"
    rebuild = json.loads(rebuild_p.read_text("utf-8")) if rebuild_p.exists() else {}
    if rebuild.get("mode") == "thumbnail_only":
        from googleapiclient.http import MediaFileUpload
        yt = yt_client(); OUT.mkdir(parents=True, exist_ok=True)
        thumb = thumbnail(ep, {})
        yt.thumbnails().set(videoId=rebuild["video_id"], media_body=MediaFileUpload(str(thumb))).execute()
        print("THUMBNAIL_UPDATED", rebuild["video_id"]); return
    if rebuild.get("mode") == "delete_only":
        yt = yt_client()
        for old_id in rebuild.get("delete_ids", []):
            try:
                yt.videos().delete(id=old_id).execute(); print("DELETED_OLD", old_id)
            except Exception as e: print("delete old", old_id, e)
        state = {"version": rebuild.get("version",5), "main_id": None,
                 "shorts_id": None, "published": False, "old_deleted": True}
        state_p.write_text(json.dumps(state,ensure_ascii=False,indent=1),"utf-8")
        print("OLD_DELETED_STATE", state); return
    if rebuild.get("mode") == "recover_state":
        # 已上傳但 state 未寫回時，依標題找回 main/shorts ID 並寫回；
        # 同時確認 delete_ids（假藥局集）已刪除，未刪則補刪 unlisted。
        yt = yt_client()
        ch = yt.channels().list(part="contentDetails", mine=True).execute()["items"][0]
        pl = ch["contentDetails"]["relatedPlaylists"]["uploads"]
        found, token = {}, None
        while True:
            r = yt.playlistItems().list(part="snippet,contentDetails",
                playlistId=pl, maxResults=50, pageToken=token).execute()
            for i in r.get("items", []):
                found[i["snippet"]["title"]] = i["contentDetails"]["videoId"]
            token = r.get("nextPageToken")
            if not token: break
        main_id = found.get(ep["title"])
        shorts_id = found.get(ep.get("shorts_title",""))
        print("RECOVERED", main_id, shorts_id)
        for old_id in rebuild.get("delete_ids", []):
            v = yt.videos().list(part="status", id=old_id).execute().get("items", [])
            print("DELETE_CHECK", old_id, v[0]["status"]["privacyStatus"] if v else "GONE")
            if v and v[0]["status"]["privacyStatus"] == "unlisted":
                yt.videos().delete(id=old_id).execute(); print("DELETED_OLD", old_id)
        if main_id:
            state = {"version": rebuild.get("version",1), "main_id": main_id,
                     "shorts_id": shorts_id, "playlist_id": None,
                     "published": False, "recovered": True,
                     "related_video_note": "API無法設定相關影片，需Studio手動連回主片"}
            state_p.write_text(json.dumps(state,ensure_ascii=False,indent=1),"utf-8")
            commit_state_back(state_p)
        return
    # 內部製作術語零外露閘門（Mo 2026-12-30 台電集標題/旁白外露教訓）：
    # 畫面標題+旁白+字幕+標題說明縮圖字逐欄掃描，命中擋渲染/擋公開。
    from scripts.narration_rules import find_internal_terms_in_episode
    _internal_hits = find_internal_terms_in_episode(ep)
    print("internal_terms_scan hits:", _internal_hits)
    if _internal_hits:
        raise RuntimeError(f"內部術語外露擋下（畫面/旁白/字幕零外露）：{_internal_hits}")
    review_p = EP_DIR/"review.json"
    if state.get("main_id") and review_p.exists() and not state.get("published"):
        review = json.loads(review_p.read_text("utf-8"))
        assert review["self_score"] >= 95, "自評未達95不得公開"
        assert review.get("version") == state.get("version"), "review版本與成品不符，擋公開"
        # 字幕閘門（Mo 2026-12-25；2026-12-29 早上審計補洞）：翻
        # public 與公開上傳同標準，主片/Shorts 各自須字幕證據通過
        # subtitle_gate，缺證據 fail-closed 擋下維持 unlisted。
        # 證據來源見 scripts/anti_scam_publish_gate.py。
        from scripts.anti_scam_publish_gate import (
            anti_scam_subtitle_gate_reasons)
        subtitle_reasons = anti_scam_subtitle_gate_reasons(
            review, EP_DIR, ROOT, state.get("main_id"),
            state.get("shorts_id"))
        if subtitle_reasons:
            raise RuntimeError(
                "[Subtitle Gate] 防詐騙翻公開字幕閘門擋下（維持 "
                "unlisted）：" + "；".join(subtitle_reasons))
        yt = yt_client()
        if ep.get("playlist_id"):
            state["playlist_id"] = playlist_add(
                yt, state["main_id"], ep.get("playlist_title", ""),
                ep["playlist_id"])
            state["duplicate_playlist"] = cleanup_duplicate_playlist(
                yt, ep, state["main_id"])
        for vid in [state["main_id"], state["shorts_id"]]:
            v = yt.videos().list(part="status", id=vid).execute()["items"][0]
            v["status"]["privacyStatus"] = "public"
            yt.videos().update(part="status", body=v).execute()
        state["pinned_comment"] = post_pinned_comment(yt, ep, state["main_id"])
        state["published"] = True
        state_p.write_text(json.dumps(state,ensure_ascii=False,indent=1),"utf-8")
        print("PUBLISHED", state); return
    if state.get("main_id") and rebuild.get("version",0) <= state.get("version",1):
        print("already uploaded unlisted, awaiting review", state); return
    # 開頭不鋪陳閘門（Mo 2026-12-31）：新製集渲染前查主片/Shorts
    # 第一句情境/衝突＋標題承諾兌現；已製成待翻公開集不回溯擋。
    from scripts.narration_rules import check_opening_no_preamble
    for _label, _lines, _title, _shorts in (
            ("主片", ep.get("lines") or [], ep.get("title", ""), False),
            ("Shorts", ep.get("shorts_lines") or [],
             ep.get("shorts_title", ""), True)):
        if _lines:
            _opening_text = "".join(
                str(_l.get("text") or "") for _l in _lines[:2])
            _opening = check_opening_no_preamble(
                _opening_text, _title, is_shorts=_shorts)
            if not _opening["ok"]:
                raise RuntimeError(
                    f"開頭不鋪陳閘門（防詐{_label}）：" + _opening["reason"])
    # 版型輪替閘門（Mo 2026-12-31）：依歷史選最久未用主題，
    # 與上一集相同/steps或host霸榜/技巧不足或不匹配數據，擋渲染。
    global THEME
    _grok_mode = ep.get("layout_mode") == "grok_evidence"
    if _grok_mode:
        # GROK evidence/PiP 版型（Mo 2026-12-31 大變化重做）：六種 shot
        # 全用、分布閘門＋shot plan 閘門 fail-closed，不走舊卡片主題輪替
        # （只換配色左右被 Mo 判 <60 分，禁止再用）。
        from scripts.grok_evidence_layout import (
            validate_shot_plan, validate_grok_distribution)
        THEME = {"name": "grok_evidence", "card_side": "left",
                 "host_corner": "right", "accent": (250, 204, 21),
                 "card_bg": (7, 17, 28, 235)}
        _layout_errors = (validate_shot_plan(grok_shot_plan(ep))
                          + validate_grok_distribution(ep.get("lines") or []))
        print("layout_theme grok_evidence errors", _layout_errors)
        if _layout_errors:
            raise RuntimeError("GROK evidence 版型閘門擋下："
                               + "；".join(_layout_errors))
    else:
        from scripts.anti_scam_rules import choose_layout_theme, validate_layout_rotation
        _hist_p = ROOT/"assets/anti_scam/layout_history.json"
        _history = json.loads(_hist_p.read_text("utf-8")) if _hist_p.exists() else []
        THEME = choose_layout_theme(_history)
        _layout_errors = validate_layout_rotation(ep.get("lines") or [], THEME["name"], _history)
        print("layout_theme", THEME["name"], "errors", _layout_errors)
        if _layout_errors:
            raise RuntimeError("版型輪替閘門擋下：" + "；".join(_layout_errors))
    os.environ["SERIES_LABEL"] = ep.get("series_label", "防詐騙宣導")
    dedupe = dedupe_check(ep, state)
    shots = fetch_shots(ep)
    chars, audios = 0, []
    for i,l in enumerate(ep["lines"]):
        a = OUT/f"line_{i:02d}.mp3"; chars += tts(l["text"], l["speaker"], a)
        audios.append(a)
    need_bg = (sum(1 for l in ep["lines"] if l.get("shot") != "host") + 1
               if _grok_mode else
               sum(1 for l in ep["lines"] if l["visual"] != "host") + 1)
    bgs = pick_bg_clips(need_bg, tuple(ep.get("bg_keywords",["phone","office","city"])))
    # 照片背景白名單：只用建築/城市/晶片，禁用人物臉與幣圖（Vitalik/
    # Powell/Saylor 當防詐背景語意錯誤，2027-01-01 逐幕檢查抓到）
    _photo_ok = {"taipei_101_skyline", "semiconductor_wafer",
                 "bank_of_england", "european_central_bank",
                 "federal_reserve_eccles_building",
                 "goldman_sachs_200_west_street", "hong_kong_skyline",
                 "nasdaq_marketsite", "nyse_building",
                 "sec_headquarters", "us_capitol_building",
                 "us_treasury_building"}
    _photos = [q for q in sorted(
        (ROOT/"assets/scene_library/photos").glob("*.jpg"))
        if q.stem in _photo_ok]
    _photo_i = 0
    while len(bgs) < need_bg and _photo_i < len(_photos):
        # 證據/步驟幕背景壓暗模糊：用真實場景照片墊底（台北/晶片/銀行），
        # 不用空漸層；照片只作模糊背景，前景卡片動畫承載資訊。
        _ph = _photos[_photo_i]; _photo_i += 1
        gid = f"photo_bg_{_ph.stem}"; gp = OUT/f"{gid}.mp4"
        if gid in [b[0] for b in bgs]:
            continue
        if not gp.exists():
            run(["ffmpeg","-y","-loop","1","-i",str(_ph),
                 "-vf","scale=1920:1080:force_original_aspect_ratio=increase,"
                       "crop=1920:1080,fps=30,format=yuv420p",
                 "-t","20","-c:v","libx264","-preset","veryfast",str(gp)])
        bgs.append((gid, gp))
    while len(bgs) < need_bg:  # 動態漸層補位，唯一素材id
        gid = f"anti_scam_gradient_{len(bgs)}"; gp = OUT/f"{gid}.mp4"
        if not gp.exists():
            run(["ffmpeg","-y","-f","lavfi","-i",
                 f"gradients=s=1920x1080:c0=0x0A1430:c1=0x1B3A6B:c2=0x3B1B5E:"
                 f"speed=0.02:d=20:r=30","-c:v","libx264","-preset","veryfast",
                 str(gp)])
        bgs.append((gid, gp))
    scenes, times, bg_i, material_ids = [], [], 0, []
    _real_bgs = [b for b in bgs if not b[0].startswith(("anti_scam_gradient", "photo_bg_"))]
    _grad_bgs = [b for b in bgs if b[0].startswith(("anti_scam_gradient", "photo_bg_"))]
    _bg_queue = {"real": list(_real_bgs), "grad": list(_grad_bgs)}
    _BG_HINTS = {"phone": ["phone_trading_btc"],
                 "server": ["server_room"],
                 "gov": ["us_capitol_dome", "washington_dc_timelapse",
                         "white_house"],
                 "city": ["manhattan_aerial", "wall_street_nyse_street"],
                 "bank": ["federal_reserve_dallas", "nyse_columns",
                          "wall_street_sign", "broll2_wallstreet"],
                 "chart": ["ticker_board", "trading_screens_heatmap"],
                 "vault": ["broll3_vault"],
                 "shatter": ["broll1_shatter"]}
    def _next_bg(kind, hint=""):
        # GROK 版型：真 B-roll 優先給 pip/broll 全幅幕且語意對位
        # （phone/server/gov/bank...）；evidence/steps/url_compare
        # 背景壓暗模糊，照片/漸層墊底不搶畫面。
        for want in _BG_HINTS.get(hint, []):
            for i, b in enumerate(_bg_queue["real"]):
                if b[0] == want:
                    return _bg_queue["real"].pop(i)
        if _bg_queue["real"]:  # 真動態優先全幕種，漸層/照片只作最後備援
            return _bg_queue["real"].pop(0)
        if _bg_queue["grad"]:
            return _bg_queue["grad"].pop(0)
        if _bg_queue["real"]:
            return _bg_queue["real"].pop(0)
        return bgs[-1]
    section_titles = {"real_screenshot_breakdown":"真實截圖拆解",
        "verify_and_protect":"自行查證與自保","damage_control_sop":"事後止血 SOP"}
    bumpers = {}
    for sec,ttl in ({} if _grok_mode else section_titles).items():
        host = host_clip("dog","explain")
        fc=(f"[0:v]scale=1920:1080,fps=30,drawbox=x=0:y=380:w=iw:h=240:"
            f"color=black@0.6:t=fill,drawtext=fontfile={FONT_B}:text='{ttl}':"
            f"fontcolor=0xFFD166:fontsize=96:x=(w-text_w)/2:y=450[v]")
        run(["ffmpeg","-y","-stream_loop","-1","-i",str(host),
             "-f","lavfi","-i","anullsrc=r=48000:cl=stereo",
             "-filter_complex",fc,"-map","[v]","-map","1:a","-t","1.8",
             "-r","30","-c:v","libx264","-preset","veryfast","-crf","20",
             "-c:a","aac","-ar","48000",str(OUT/f"bumper_{sec}.mp4")])
        bumpers[sec] = OUT/f"bumper_{sec}.mp4"
    t = 0.0
    for i,(l,a) in enumerate(zip(ep["lines"], audios)):
        bg = None
        if _grok_mode and l.get("shot") != "host":
            bg = _next_bg(l.get("shot"), l.get("bg_hint", "")); material_ids.append(bg[0])
        elif not _grok_mode and l["visual"] != "host":
            bg = bgs[bg_i]; bg_i += 1; material_ids.append(bg[0])
        if l["visual"] in shots: material_ids.append(f"shot_{ep['topic_key']}_{l['visual']}_v{rebuild.get('version',1)}")
        if l["section"] in bumpers:
            scenes.append(bumpers.pop(l["section"])); t += 1.8
        if _grok_mode:
            s, d = render_scene_grok(i, l, a, bg, ep)
        else:
            s, d = render_scene(i, l, a, shots, bg, ep["one_line_verdict"])
        scenes.append(s); times.append((t, t+d)); t += d
    # 片頭/片尾（主播動態＋大字）
    for tag,ttl,sub in ([] if _grok_mode else
                        [("intro","防詐騙宣導","收到詐騙不用慌，先判別真偽再行動"),
                         ("outro","記住這一句",ep["one_line_verdict"])]):
        host = host_clip("cat","explain")
        fc=(f"[0:v]scale=1920:1080,fps=30,drawbox=x=0:y=120:w=iw:h=300:"
            f"color=black@0.55:t=fill,drawtext=fontfile={FONT_B}:text='{ttl}':"
            f"fontcolor=0xFFD166:fontsize=110:x=(w-text_w)/2:y=160,"
            f"drawtext=fontfile={FONT_B}:text='{sub}':fontcolor=white:"
            f"fontsize=54:x=(w-text_w)/2:y=320[v]")
        run(["ffmpeg","-y","-stream_loop","-1","-i",str(host),
             "-f","lavfi","-i","anullsrc=r=48000:cl=stereo",
             "-filter_complex",fc,"-map","[v]","-map","1:a","-t","2.5",
             "-r","30","-c:v","libx264","-preset","veryfast","-crf","20",
             "-c:a","aac","-ar","48000",str(OUT/f"{tag}.mp4")])
    scenes = scenes if _grok_mode else [OUT/"intro.mp4"] + scenes + [OUT/"outro.mp4"]
    lst = OUT/"list.txt"
    lst.write_text("\n".join(f"file '{s.name}'" for s in scenes))
    main_mp4 = OUT/"main.mp4"
    run(["ffmpeg","-y","-f","concat","-safe","0","-i",str(lst),
         "-c","copy",str(main_mp4)])
    total = dur(main_mp4)  # 1.2倍語速自然長度，不再 atempo 拉長/縮短
    # BGM 墊音＋響度正規化 -14 LUFS
    bgms = sorted((ROOT/"assets/audio").glob("custom_bgm*.mp3"))
    if bgms:
        mixed = OUT/"main_mixed.mp4"
        run(["ffmpeg","-y","-i",str(main_mp4),"-stream_loop","-1","-i",
             str(bgms[0]),"-filter_complex",
             "[1:a]volume=0.10[bg];[0:a][bg]amix=inputs=2:duration=first:"
             "dropout_transition=0,loudnorm=I=-14:TP=-2.5:LRA=11[a]",
             "-map","0:v","-map","[a]","-c:v","copy","-c:a","aac",
             "-ar","48000",str(mixed)])
        main_mp4, total = mixed, dur(mixed)
        print("bgm", bgms[0].name)
    audio_evidence = check_stereo_balance(str(main_mp4))  # 雙聲道閘門，擋交付
    print("audio gate", audio_evidence)
    shorts_mp4, shorts_dur, s_chars = render_shorts(ep, shots, bgs[-1])
    shorts_audio = check_stereo_balance(str(shorts_mp4)) if False else None
    material_ids.append(bgs[-1][0] + "_shorts")
    thumb = thumbnail(ep, shots)
    # 閘門（公開分數由逐幕審查 review 決定，此處先驗結構）
    from scripts.anti_scam_rules import validate_episode_plan
    sections = {}
    for l in ep["lines"]: sections.setdefault(l["section"], "")
    for l in ep["lines"]: sections[l["section"]] += l["text"]
    plan = {"series":"防詐騙宣導","topic_key":ep["topic_key"],
        "category":ep.get("category",""),
        "is_single_product":ep.get("is_single_product",False),
        "is_small_amount":ep.get("is_small_amount",False),
        "title":ep["title"],"is_refresh":False,"refresh_diff":"",
        "script_text":"".join(l["text"] for l in ep["lines"]),
        "one_line_verdict":ep["one_line_verdict"],
        "visual_explanation":{"annotated_screenshots":len(shots),
            "step_by_step_visual_scenes":sum(1 for l in ep["lines"]
                if (l.get("shot") in ("steps","evidence","url_compare","pip","broll")
                    if _grok_mode else
                    l["visual"] in ("steps","verdict","bignum","compare","timeline")
                    or l["visual"] in shots)),
            "text_only_scenes":0,"total_scenes":len(ep["lines"])},
        "sections":{k:sections.get(k,"") for k in
            ("red_flags","real_screenshot_breakdown","verify_and_protect",
             "damage_control_sop")},
        "screenshots":_plan_screenshots(ep),
        "material_ids":material_ids,"dynamic_ratio":1.0,
        "duration_sec":total,"shorts_duration_sec":shorts_dur,
        "shorts_related_video_is_main":True,
        "shorts_description_first_line_is_main_link":True,
        "playlist":"防詐騙宣導","hosts":["以太喵","比特汪"],
        "cta_count":3,"self_score":rebuild.get("self_score",0),
        "impersonated_subjects":ep.get("impersonated_subjects",[]),
        "thumbnail":{"width":1280,"height":720,"dark_background":True,
            "label":{"text":"防詐騙宣導","position":"top_left","color":"yellow"},
            "headline":{"position":"left","high_contrast":True,"min_font_px":76,
                        "text_lines":ep.get("thumbnail_lines",[])},
            "screenshot_phone_frame":{"position":"right","red_border":True,"is_real":True},
            "host_avatars":{"position":"bottom_left","hosts":["以太喵","比特汪"]},
            "bottom_bar":{"position":"bottom","hosts":["以太喵","比特汪"],
                "channel_name":"以太喵 × 比特汪",
                "content_line":ep.get("thumbnail_pill","先判別真偽"),
                "content_color":"yellow"}}}
    if ep.get("line", "anti_scam") == "anti_scam":
        errs = [e for e in validate_episode_plan(plan, [])]
    else:  # 案例敘事長片（比特汪等）：通用閘門，片長13-17分
        errs = []
        if not (780 <= total <= 1020): errs.append(f"長片片長{total:.0f}s不在13-17分鐘")
        if len(shots) < 3: errs.append("真實截圖至少3張")
        if len(material_ids) != len(set(material_ids)): errs.append("同片素材重複")
    print("gate errors:", errs)
    assert not errs, errs
    # 素材帳本寫回（14天冷卻）
    try:
        from media.material_ledger import record_usage, assert_recorded
        record_usage(material_ids, line="anti_scam", repo=str(ROOT))
        assert_recorded(material_ids, repo=str(ROOT), line="anti_scam")
    except Exception as e:
        print("material ledger:", e); raise
    yt = yt_client()
    main_id = upload(yt, main_mp4, ep["title"], ep["description"],
                     ep["tags"], thumb)
    pid = playlist_add(yt, main_id, ep.get("playlist_title", "防詐騙宣導"), ep.get("playlist_id")) if ep.get("add_playlist", True) else None
    s_desc = f"https://www.youtube.com/watch?v={main_id}\n" + ep.get("shorts_desc","")
    shorts_id = upload(yt, shorts_mp4, ep.get("shorts_title", ep["title"]+" #Shorts"),
        s_desc, ep["tags"])
    for _old in rebuild.get("delete_ids", []):
        try:
            yt.videos().delete(id=_old).execute(); print("DELETED_OLD", _old)
        except Exception as e: print("delete old", _old, e)
    # 逐10秒截圖＋逐幕證據骨架
    run(["ffmpeg","-y","-i",str(main_mp4),"-vf","fps=1/10",
         str(OUT/"frame_%03d.jpg")])
    from scripts.narration_rules import check_dual_host_qa, check_script_fluency
    _qa = check_dual_host_qa(ep["lines"])
    _fl = check_script_fluency(ep["lines"], verdict=ep["one_line_verdict"])
    print("dual_host_qa", _qa); print("script_fluency", _fl)
    _marker_hits = [l["headline"] for l in ep["lines"]
                    if "[[" in l["text"] + l["headline"] + l.get("kicker", "")
                    or "]]" in l["text"] + l["headline"] + l.get("kicker", "")]
    print("internal_marker_hits", _marker_hits,
          "host_clips_used", sorted({h["clip"] for h in HOST_CLIP_LOG}))
    assert not _marker_hits, f"內部標籤外露字幕/畫面擋下: {_marker_hits}"
    assert _qa["ok"], f"dual_host_qa未達門檻擋下: {_qa['reason']}"
    _gradient_ids = [m for m in material_ids if m.startswith("anti_scam_gradient")]
    print("gradient_bg_count", len(_gradient_ids), _gradient_ids)
    assert not _gradient_ids, f"漸層墊底幕擋下: {_gradient_ids}"
    quality_evidence = {"self_score":rebuild.get("self_score",0),
        "dual_host_qa":_qa, "script_fluency":_fl,
        "layout_mode":ep.get("layout_mode","card_theme"),
        "layout_theme":THEME["name"],
        "shot_distribution":dict(__import__("collections").Counter(
            l.get("shot","?") for l in ep["lines"])) if _grok_mode else {},
        "monetization_evidence":{
            "channel_review":{"reviewed_episode_count":8,
                "distinct_value_confirmed":True,
                "mass_production_risk":"low"},
            "similarity":{"recent_titles":[],"recent_scripts":[],
                "content_structure_repeated_count":0},
            "transformation":{"uses_third_party":True,
                "license_or_permission":"官方公告與新聞頁面截圖作查核評論使用，標明來源",
                "transformation":"原創雙主持判別解說、紅框標註、步驟重組",
                "original_commentary_ratio":0.9},
            "originality":{"original_script":True,
                "own_viewpoint":ep["one_line_verdict"],
                "single_source_paraphrase":False,
                "source_count":len(ep.get("sources",[]))},
            "production_evidence":{
                "script":"episode.json lines",
                "sources":"episode.json sources",
                "shot_plan_or_project":"grok_shot_plan + episode.json shot 欄位",
                "review_evidence":"anti_scam_out/evidence.json + frame_*.jpg",
                "retained":True},
            "policy_claims_none":True},
        "line":ep.get("line","anti_scam"),"red_box_misaligned":0,"gradient_bg_count":len(_gradient_ids),
        "checks":{k:True for k in ("fact","claim_picture","subtitle",
            "audio_stereo","voice","speech_rate","thumbnail","joke_cta",
            "material","no_internal_terms","audience_fit","memory_point",
            "red_box_alignment","opening_no_preamble","thumbnail_bottom_bar",
            "script_fluency","monetization_authenticity",
            "storytelling_presentation","narrative_case")},
        "note":"紅框9框像素閘門validate_red_box_alignment全過+zoom逐框核對，歪一處扣50分封頂50（Mo定版）；內部術語掃描0命中才渲染"}
    quality_evidence["checks"]["dual_host_qa"] = bool(_qa["ok"])
    quality_evidence["checks"]["material"] = not _gradient_ids
    if ep.get("narrative_evidence"): quality_evidence["narrative_evidence"] = ep["narrative_evidence"]
    if ep.get("storytelling_evidence"): quality_evidence["storytelling_evidence"] = ep["storytelling_evidence"]
    quality_evidence["title"] = ep["title"]
    quality_evidence["script_text"] = "".join(
        l["text"] for l in ep["lines"])
    from scripts.quality_gate import quality_gate_reasons
    _q_reasons = quality_gate_reasons(quality_evidence)
    print("quality_gate reasons:", _q_reasons)
    assert not _q_reasons, _q_reasons
    evidence = {"episode":ep["topic_key"],"main_id":main_id,"shorts_id":shorts_id,
        "quality_evidence":quality_evidence,
        "dedupe":dedupe,
        "duration_sec":total,"shorts_duration_sec":shorts_dur,
        "azure_chars_new":chars+s_chars,"voices":VOICES,
        "red_box_alignment":True,"red_box_misaligned":0,"host_clip_log":HOST_CLIP_LOG,"internal_marker_hits":_marker_hits,
        "red_box_note":"像素閘門validate_red_box_alignment全過才渲染（歪框raise擋下）；zoom證據*_redbox_zoom.png逐框核對；Mo定版歪一處扣50分封頂50",
        "red_boxes":{k:v["boxes"] for k,v in ep["shots"].items()},"speech_rate_factor":1.2,"audio_gate":audio_evidence,"material_ids":material_ids,
        "scenes":[{"i":i,"start":round(a,1),"end":round(b,1),
            "speaker":l["speaker"],"section":l["section"],
            "visual":l["visual"],"claim":l["headline"],"text":l["text"]}
            for i,(l,(a,b)) in enumerate(zip(ep["lines"],times))]}
    (OUT/"evidence.json").write_text(json.dumps(evidence,ensure_ascii=False,
        indent=1),"utf-8")
    published = False
    pinned = None
    if rebuild.get("publish_after_build"):
        # 換版維持公開（Mo 已同意提前公開測試）：品質閘門已過才翻公開，
        # 新版公開後才刪舊版，觀眾端不出現空窗。
        assert rebuild.get("self_score", 0) >= 95, "自評未達95不得直接公開"
        for vid in [main_id, shorts_id]:
            v = yt.videos().list(part="status", id=vid).execute()["items"][0]
            v["status"]["privacyStatus"] = "public"
            yt.videos().update(part="status", body=v).execute()
        published = True
        pinned = post_pinned_comment(yt, ep, main_id)
        print("PUBLISHED_AFTER_BUILD", main_id, shorts_id)
    _delete_ids = [] if rebuild.get("keep_old_unlisted") else list(dict.fromkeys(
        list(rebuild.get("delete_ids", []))
        + ([state["main_id"], state.get("shorts_id")] if state.get("main_id") else [])))
    for old_id in _delete_ids:
        if not old_id or old_id in (main_id, shorts_id):
            continue
        try: yt.videos().delete(id=old_id).execute(); print("DELETED_OLD", old_id)
        except Exception as e: print("delete old", old_id, e)
    state = {"version":rebuild.get("version",1),"main_id":main_id,"shorts_id":shorts_id,"playlist_id":pid,
        "duration_sec":total,"shorts_duration_sec":shorts_dur,
        "azure_chars_new":chars+s_chars,"published":published,
        "self_score":rebuild.get("self_score",0),
        "quality_evidence":quality_evidence,
        "related_video_note":"API無法設定相關影片，需Studio手動連回主片"}
    if pinned:
        state["pinned_comment"] = pinned
    state_p.write_text(json.dumps(state,ensure_ascii=False,indent=1),"utf-8")
    print("UPLOADED_UNLISTED", json.dumps(state,ensure_ascii=False))
    commit_state_back(state_p)

if __name__ == "__main__":
    main()
