#!/usr/bin/env python3
# Bitdog misc: gym prepaid. Unified builder render path (Hub §34).
import json, os, subprocess, sys, urllib.request, urllib.parse
from PIL import Image, ImageDraw, ImageFont
HERE=os.path.dirname(os.path.abspath(__file__)); os.chdir(HERE)
ROOT=os.path.abspath(os.path.join(HERE,"..","..")); sys.path.insert(0,ROOT)
W,H=1920,1080
FB="/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"; FR="/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
def run(c): subprocess.run(c,check=True)
def dur(p): return float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",p]))
def font(s,b=True): return ImageFont.truetype(FB if b else FR,s)
DOG={"explain":"dog_solo_deadpan.mp4","warn":"dog_solo_warn.mp4","analyze":"dog_solo_analyze.mp4",
 "summarize":"dog_solo_summarize.mp4","deadpan":"dog_solo_deadpan.mp4","excited":"dog_solo_excited.mp4"}
azure=0
def tts(name,text):
    global azure; out=f"tts_{name}.mp3"
    if os.path.exists(out) and os.path.getsize(out)>3000: return out
    key=os.environ["AZURE_SPEECH_KEY"]; region=os.environ.get("AZURE_SPEECH_REGION","eastasia")
    ssml=(f'<speak version="1.0" xml:lang="zh-TW"><voice name="zh-TW-YunJheNeural">'
          f'<prosody rate="+20%">{text}</prosody></voice></speak>')
    req=urllib.request.Request(f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
        data=ssml.encode(),method="POST",headers={"Ocp-Apim-Subscription-Key":key,
        "Content-Type":"application/ssml+xml","X-Microsoft-OutputFormat":"audio-24khz-96kbitrate-mono-mp3"})
    open(out,"wb").write(urllib.request.urlopen(req,timeout=60).read()); azure+=len(text); return out
used=set()
NEG={"beer","alcohol","pub","deer","dance","dancing","concert","party","green","screen","chroma","animation","cartoon","ocean","sea","beach","landscape","bear","doctor","airport","headset","fireplace","salon","duck","bird","chipmunk","rodent","mask","covid","metro","christmas","boy","child","hazmat","playing","gambling","poker","statue","monument","tobacco","supermarket"}
def fetch_broll(query,name):
    out=f"broll_{name}.mp4"
    if os.path.exists(out) and os.path.getsize(out)>50000: return out
    key=os.environ.get("PIXABAY_API_KEY","")
    words=query.split()
    variants=[query," ".join(words[:2])," ".join(words[-2:])]
    for vi,query in enumerate(dict.fromkeys(variants)):
        r=_fetch_variant(query,name,key,2 if vi==0 else 1)
        if r: return r
    raise SystemExit(f"B-roll precise gate fail {name} {query}")
def _fetch_variant(query,name,key,minov=2):
    out=f"broll_{name}.mp4"
    params=urllib.parse.urlencode({"key":key,"q":query,"video_type":"film","safesearch":"true","per_page":20,"order":"popular"})
    req=urllib.request.Request("https://pixabay.com/api/videos/?"+params,headers={"User-Agent":"daily-crypto-podcast/1.0"})
    payload=json.loads(urllib.request.urlopen(req,timeout=60).read().decode())
    qt=set(query.split())
    hits=sorted(payload.get("hits") or [],key=lambda h:-len(qt & set((h.get("tags") or "").replace(","," ").split())))
    for minov in (minov,):
        for h in hits:
            tagset=set((h.get("tags") or "").replace(","," ").split())
            if tagset & NEG: continue
            if len(qt & tagset)<minov: continue
            cand=None
            for size in ("medium","large","small"):
                v=(h.get("videos") or {}).get(size) or {}
                if v.get("url") and v.get("width",0)>=960: cand=v["url"]; break
            if not cand or cand in used: continue
            try:
                data=urllib.request.urlopen(urllib.request.Request(cand,headers={"User-Agent":"daily-crypto-podcast/1.0"}),timeout=120).read()
                if len(data)<100000: continue
                open(out,"wb").write(data)
                if dur(out)>=3:
                    used.add(cand); print("broll ok",name,query,"tags",h.get("tags"),flush=True); return out
            except Exception as e: print("dl fail",e)
    return None
def chart_png(kind,stage):
    out=f"chart_{kind}_{stage}.png"
    img=Image.new("RGB",(W,H),(12,18,38)); d=ImageDraw.Draw(img,"RGBA")
    d.text((80,56),"自製圖表",font=font(34),fill=(160,200,255))
    if kind=="complaints":
        d.text((80,120),"114年健身申訴 5,516件（第1名）",font=font(72),fill=(255,255,255))
        vals=[("113年",1937,(90,160,255)),("114年",5516,(255,90,90))]
        if stage==1: vals=[("全真倒閉",3332,(255,180,60)),("其他健身爭議",2184,(90,200,160))]
        for i,(lab,v,c) in enumerate(vals):
            y=330+i*260; bw=int(850*v/5516)
            d.text((80,y),lab,font=font(52),fill=(255,255,255))
            d.rounded_rectangle([520,y,bw+520,y+110],18,fill=c)
            d.text((540+bw,y+18),f"{v:,}件",font=font(56),fill=(255,255,255))
        d.text((80,880),"來源：行政院消保處114年度統計",font=font(36,False),fill=(200,220,255))
    elif kind=="ledger":
        d.text((80,120),"示範帳本：一年會籍",font=font(72),fill=(255,255,255))
        rows=[("月繳 1,288 × 12","15,456元",(90,160,255)),("年繳優惠","9,999元",(90,220,160))]
        if stage==1: rows=[("帳面省下","5,457元",(255,215,0)),("前提","用滿12個月",(255,120,120))]
        for i,(lab,v,c) in enumerate(rows):
            y=330+i*250; d.rounded_rectangle([120,y,1500,y+170],24,fill=(255,255,255,18),outline=c,width=4)
            d.text((170,y+42),lab,font=font(56),fill=(255,255,255)); d.text((980,y+42),v,font=font(60),fill=c)
        d.text((80,880),"示範試算，非業者報價",font=font(36,False),fill=(200,220,255))
    elif kind=="refund":
        d.text((80,120),"示範：36堂教練課退費",font=font(72),fill=(255,255,255))
        vals=[("總價",64800,(90,160,255)),("已上6堂",10800,(160,160,180)),("剩餘價值",54000,(90,220,160))]
        if stage==1: vals=[("剩餘價值",54000,(90,220,160)),("手續費上限",9000,(255,120,120)),("約拿回",45000,(255,215,0))]
        for i,(lab,v,c) in enumerate(vals):
            y=300+i*190; bw=int(1050*v/64800)
            d.text((80,y),lab,font=font(48),fill=(255,255,255))
            d.rounded_rectangle([520,y,bw+520,y+92],16,fill=c)
            d.text((540+bw,y+14),f"{v:,}元",font=font(50),fill=(255,255,255))
        d.text((80,900),"示範試算；手續費上限依教練契約規定",font=font(36,False),fill=(200,220,255))
    elif kind=="checklist":
        d.text((80,110),"簽約前五格檢查",font=font(76),fill=(255,255,255))
        items=["能不能月繳","審閱期滿3天","7天未使用全額退","退費公式與上限","履約保障哪一家"]
        for i,t in enumerate(items):
            y=260+i*125; hl=(i<=stage*2+1)
            d.rounded_rectangle([140,y,1420,y+96],18,fill=(255,215,0,235) if hl else (255,255,255,28))
            d.text((190,y+18),f"{i+1}. {t}",font=font(50),fill=(20,20,20) if hl else (220,230,255))
    elif kind=="binary":
        d.text((80,120),"你選哪一個？",font=font(80),fill=(255,255,255))
        d.rounded_rectangle([120,320,860,760],28,fill=(40,110,220)); d.text((220,430),"月繳",font=font(96),fill=(255,255,255)); d.text((200,580),"貴一點，自由",font=font(52),fill=(220,240,255))
        d.rounded_rectangle([980,320,1720,760],28,fill=(220,140,30)); d.text((1080,430),"年繳",font=font(96),fill=(255,255,255)); d.text((1040,580),"便宜，綁一年",font=font(52),fill=(255,240,220))
    img.save(out); return out
def split_beats(text):
    parts=[];cur=""
    for ch in text:
        cur+=ch
        if ch in "。！？" and len(cur)>=30: parts.append(cur);cur=""
    if cur: parts.append(cur)
    if len(parts)<2: return [text]
    mid=len(parts)//2; return ["".join(parts[:mid]),"".join(parts[mid:])]
def main():
    data=json.load(open("scenes.json",encoding="utf-8")); beats=[]; meta=[]
    for s in data["scenes"]:
        for bi,btext in enumerate(split_beats(s["text"])):
            name=f"{s['id']}_{bi}"; audio=tts(name,btext); total=dur(audio)+0.3
            if s.get("chart"):
                asset=chart_png(s["chart"],bi); label="自製圖表"; credit="來源見圖面"
            else:
                asset=fetch_broll(s["q"][min(bi,1)],name); label="示意影片"; credit="Credit: Pixabay"
            host=os.path.join(ROOT,"assets/vtuber_speaker_bound_clips",DOG[s["emo"]])
            beats.append({"narration":btext,"keyword":s["keyword"],"asset":os.path.abspath(asset),
                "audio":os.path.abspath(audio),"duration_s":round(total,2),"label":label,"credit":credit,
                "host":host,"host_w_ratio":0.22,"kind":"chart" if s.get("chart") else "broll"})
            meta.append({"beat":name,"keyword":s["keyword"],"query":s["q"][min(bi,1)],"chart":s.get("chart",""),
                "duration":round(total,2),"narration":btext})
            print(name,round(total,1),s.get("chart") or s["q"][min(bi,1)],flush=True)
    ep={"width":W,"height":H,"fps":30,"beats":beats}
    json.dump(ep,open("episode.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
    from video_engine_v2.unified_builder import render, validate_episode
    validate_episode(ep)
    from pathlib import Path
    render(ep,Path(HERE)/"long_raw.mp4","formal")
    bgm=os.path.join(ROOT,"assets/audio/bgm_ambient.wav")
    if os.path.exists(bgm):
        run(["ffmpeg","-y","-v","error","-i","long_raw.mp4","-stream_loop","-1","-i",bgm,
             "-filter_complex","[1:a]volume=0.06[bgm];[0:a][bgm]amix=inputs=2:duration=first:dropout_transition=2,loudnorm=I=-14:TP=-1.5,aresample=48000[a]",
             "-map","0:v","-map","[a]","-c:v","copy","-c:a","aac","-b:a","160k","long.mp4"])
    else: os.rename("long_raw.mp4","long.mp4")
    total=dur("long.mp4")
    os.makedirs("evidence",exist_ok=True)
    # contact sheet from final at beat midpoints
    thumbs=[]; t=0.0
    for m in meta:
        th=f"evidence/{m['beat']}.jpg"
        run(["ffmpeg","-y","-v","error","-ss",str(t+m["duration"]/2),"-i","long.mp4","-frames:v","1","-vf","scale=320:180",th])
        thumbs.append(th); t+=m["duration"]
    cols=8; rows=(len(thumbs)+cols-1)//cols
    sheet=Image.new("RGB",(cols*320,rows*180),(0,0,0))
    for i,th in enumerate(thumbs): sheet.paste(Image.open(th),((i%cols)*320,(i//cols)*180))
    sheet.save("evidence/contact-sheet.jpg",quality=85)
    run(["ffmpeg","-y","-v","error","-i","long.mp4","-frames:v","1","evidence/first-frame.jpg"])
    # thumbnail: gym frame right, conflict text left
    run(["ffmpeg","-y","-v","error","-ss","20","-i","long.mp4","-frames:v","1","thumb_bg.jpg"])
    bg=Image.open("thumb_bg.jpg").convert("RGB").resize((1280,720))
    th=Image.new("RGB",(1280,720),(10,14,34)); th.paste(bg.crop((760,120,1280,640)).resize((640,720)),(640,0))
    d=ImageDraw.Draw(th,"RGBA"); d.rectangle([0,0,760,720],fill=(10,14,34,235))
    for i,ln in enumerate(["健身房預付一年","真的省錢嗎？","5,516件申訴第一"]):
        d.text((44,80+i*170),ln,font=font(88 if i<2 else 64),fill=(255,215,0) if i==1 else (255,255,255),stroke_width=3,stroke_fill=(0,0,0))
    th.save("thumbnail.jpg",quality=92)
    out={"title":data["title"],"duration_sec":round(total,1),"beats":len(beats),
         "chart_beats":sum(1 for m in meta if m["chart"]),"azure_chars":azure,
         "voice":"Azure zh-TW-YunJheNeural +20% (1.2x)","builder":"video_engine_v2/unified_builder.py formal","meta":meta}
    json.dump(out,open("meta.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
    print("DONE",total,"beats",len(beats),"azure",azure)
if __name__=="__main__": main()
