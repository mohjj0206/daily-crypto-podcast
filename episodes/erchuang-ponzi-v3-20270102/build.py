#!/usr/bin/env python3
# Ponzi v3 remake: unified-builder layout (full-frame material, small keyword
# pill, subtitle reserve), per-beat precise B-roll (Pexels search by keyword),
# person photo right side only on first beat, large quote, cat bottom-right.
import json, os, re, subprocess, sys, urllib.request, urllib.parse
from PIL import Image, ImageDraw, ImageFont
HERE=os.path.dirname(os.path.abspath(__file__)); os.chdir(HERE)
ROOT=os.path.abspath(os.path.join(HERE,"..",".."))
W,H=1920,1080
FB="/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
FR="/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
def run(c): subprocess.run(c,check=True)
def dur(p): return float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",p]))
def font(s,b=True): return ImageFont.truetype(FB if b else FR,s)
PEOPLE={
 "taleb":("納西姆·塔雷伯","《黑天鵝》作者","https://commons.wikimedia.org/wiki/Special:FilePath/Nassim_Nicholas_Taleb_DLD_2009-012_(cropped).jpg?width=1000"),
 "buffett":("華倫·巴菲特","Berkshire Hathaway","https://commons.wikimedia.org/wiki/Special:FilePath/Warren_Buffett_in_2010.jpg?width=1000"),
 "dimon":("傑米·戴蒙","摩根大通執行長","https://commons.wikimedia.org/wiki/Special:FilePath/Jamie_Dimon,_CEO_of_JPMorgan_Chase.jpg?width=1000"),
 "scaramucci":("安東尼·斯卡拉穆奇","SkyBridge Capital 創辦人","../erchuang-ponzi-20270102/scaramucci_photo.jpg"),
 "saylor":("麥可·塞勒","Strategy 創辦人","../erchuang-ponzi-20270102/saylor_photo.jpg"),
 "dalio":("瑞·達里歐","橋水基金創辦人","https://commons.wikimedia.org/wiki/Special:FilePath/Web_Summit_2018_-_Forum_-_Day_2,_November_7_HM1_7481_(44858045925).jpg?width=1000"),
}
CAT={"explain":"cat_solo_explain.mp4","emphasize":"cat_solo_emphasize.mp4","curious":"cat_solo_curious.mp4",
 "shocked":"cat_solo_shocked.mp4","roast":"cat_solo_roast.mp4","serious":"cat_solo_emphasize.mp4","warn":"cat_solo_roast.mp4"}
FALLBACK=["assets/broll_3d/broll2_wallstreet.mp4","assets/broll_3d/broll3_vault.mp4",
 "assets/broll_3d/metaphor_bull_vs_bear.mp4","assets/broll_3d/broll1_shatter.mp4"]
# two precise queries per scene (beat1, beat2)
Q={
"s01":("man writing blackboard mathematics","bitcoin coin falling chart"),
"s02":("businessman pointing camera talking","money pyramid scheme cash"),
"s03":("gold bullion ingots","gold coins pile treasure"),
"s04":("pyramid money","cash counting hands money"),
"s05":("checklist clipboard","balance scale justice"),
"s06":("man reading book library","bitcoin coin rotating macro"),
"s07":("inflation grocery prices market","bitcoin price chart down"),
"s08":("mathematics equations blackboard","calculator finance numbers"),
"s09":("justice scale statue law","man thinking question"),
"s10":("rat poison farm field","stock market trading floor"),
"s11":("farm land field harvest","apartment building city rent"),
"s12":("stock chart graph screen","people queue waiting"),
"s13":("bank building","pet rock stone hand"),
"s14":("bank vault","network nodes"),
"s15":("courtroom gavel judgment","empty factory abandoned"),
"s16":("open ledger book accounting","blockchain network digital"),
"s17":("gold coins","gold bar safe deposit"),
"s18":("half full glass water","man thinking office"),
"s19":("skyscraper building manhattan","digital city night lights"),
"s20":("coffee cup cafe table","apartment keys"),
"s21":("gold bitcoin coins","bitcoin coin close up"),
"s22":("government building capitol","storm clouds warning"),
"s23":("road fork signpost","magnifying glass"),
"s24":("clothes store shopping price label","luxury watch close up"),
"s25":("man asking question hand","accounting calculator ledger"),
"s26":("luxury sports car driving","business meeting people office"),
"s27":("people raising hands meeting vote","two men debate discussion"),
"s28":("cat watching screen home","bitcoin piggy bank saving"),
}
azure=0
def tts(name,text):
    global azure; out=f"tts_{name}.mp3"
    if os.path.exists(out) and os.path.getsize(out)>3000: return out
    key=os.environ["AZURE_SPEECH_KEY"]; region=os.environ.get("AZURE_SPEECH_REGION","eastasia")
    ssml=(f'<speak version="1.0" xml:lang="zh-TW"><voice name="zh-TW-HsiaoChenNeural">'
          f'<prosody rate="+20%">{text}</prosody></voice></speak>')
    req=urllib.request.Request(f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
        data=ssml.encode(),method="POST",headers={"Ocp-Apim-Subscription-Key":key,
        "Content-Type":"application/ssml+xml","X-Microsoft-OutputFormat":"audio-24khz-96kbitrate-mono-mp3"})
    open(out,"wb").write(urllib.request.urlopen(req,timeout=60).read()); azure+=len(text); return out
def fetch_photo(person):
    out=f"photo_{person}.jpg"
    if os.path.exists(out):
        try: Image.open(out).verify(); return out
        except Exception: os.remove(out)
    src=PEOPLE[person][2]
    if not src.startswith("http"):
        return src if os.path.exists(src) else None
    try:
        req=urllib.request.Request(src,headers={"User-Agent":"MeowWoofCrypto/1.0"})
        open(out,"wb").write(urllib.request.urlopen(req,timeout=60).read()); Image.open(out).verify(); return out
    except Exception as e: print("photo fail",person,e); return None
used_urls=set()
NEG_TAGS={"beer","alcohol","pub","deer","dance","dancing","concert","party","green-screen","chroma-key","animation","cartoon","watch","wristwatch","ocean","sea","waves","landscape","rocks","beach"}
def fetch_broll(query,name):
    out=f"broll_{name}.mp4"
    if os.path.exists(out) and os.path.getsize(out)>50000: return out,"Pixabay"
    key=os.environ.get("PIXABAY_API_KEY","")
    try:
        params=urllib.parse.urlencode({"key":key,"q":query,"video_type":"film","safesearch":"true","per_page":20,"order":"popular"})
        req=urllib.request.Request("https://pixabay.com/api/videos/?"+params,headers={"User-Agent":"daily-crypto-podcast/1.0"})
        payload=json.loads(urllib.request.urlopen(req,timeout=60).read().decode())
        qtokens=set(query.split())
        hits=sorted(payload.get("hits") or [],key=lambda h:-len(qtokens & set((h.get("tags") or "").replace(","," ").split())))
        for minov in (2,1):
          for h in hits:
             vids=h.get("videos") or {}
             cand=None
             for size in ("medium","large","small"):
                 v=vids.get(size) or {}
                 if v.get("url") and v.get("width",0)>=960: cand=v["url"]; break
             if not cand or cand in used_urls: continue
             tagset=set((h.get("tags") or "").replace(","," ").split())
             if tagset & NEG_TAGS: continue
             overlap=len(qtokens & tagset)
             if overlap<minov: continue
             try:
                 req=urllib.request.Request(cand,headers={"User-Agent":"daily-crypto-podcast/1.0"})
                 data=urllib.request.urlopen(req,timeout=120).read()
                 if len(data)<100000: continue
                 open(out,"wb").write(data)
                 if dur(out)>=3:
                     used_urls.add(cand); print("broll ok",name,query,"tags",h.get("tags"),flush=True); return out,"Pixabay"
             except Exception as e: print("broll dl fail",e)
    except Exception as e: print("broll search fail",query,e)
    fb=os.path.join(ROOT,FALLBACK[hash(name)%len(FALLBACK)])
    print("broll FALLBACK",name,query,flush=True); return fb,"repo-fallback"
def wrap(d,text,f,maxw):
    lines=[];cur=""
    for ch in text:
        if d.textlength(cur+ch,font=f)>maxw and cur: lines.append(cur);cur=ch
        else: cur+=ch
    if cur: lines.append(cur)
    return lines
def overlay(scene,beat,idx,total,credit):
    img=Image.new("RGBA",(W,H),(0,0,0,0)); d=ImageDraw.Draw(img,"RGBA")
    person=scene["person"]; show_photo=(person!="none" and beat==0)
    # keyword pill top-left (small, <=25% cover)
    kw=scene["keyword"]
    d.rounded_rectangle([48,44,48+min(760,120+len(kw)*64),140],24,fill=(90,30,140,225))
    d.text((84,62),kw,font=font(56),fill=(255,255,255))
    d.text((56,156),scene.get("source",""),font=font(32),fill=(255,255,255),stroke_width=2,stroke_fill=(0,0,0))
    d.text((W-420,44),"示意影片",font=font(34),fill=(255,255,255),stroke_width=2,stroke_fill=(0,0,0))
    d.text((W-420,92),f"Credit: {credit}",font=font(30,False),fill=(255,255,255),stroke_width=2,stroke_fill=(0,0,0))
    if show_photo:
        ph=fetch_photo(person)
        if ph:
            p=Image.open(ph).convert("RGB")
            # crop-fill right panel 600x760
            scale=max(600/p.width,620/p.height); p=p.resize((int(p.width*scale),int(p.height*scale)))
            x=(p.width-600)//2; p=p.crop((x,0,x+600,620))
            img.paste(p,(W-648,180)); d.rectangle([W-648,180,W-48,800],outline=(255,215,0),width=5)
            name,role,_=PEOPLE[person]
            d.rounded_rectangle([W-648,700,W-48,816],16,fill=(0,0,0,215))
            d.text((W-616,710),name,font=font(42),fill=(255,255,255))
            d.text((W-616,762),role,font=font(26,False),fill=(170,220,255))
        if scene.get("quote_zh"):
            qx,qw=64,1120
            d.rounded_rectangle([qx,610,qx+qw,830],24,fill=(0,0,0,205),outline=(255,215,0),width=3)
            y=634
            for ln in wrap(d,scene["quote_en"],font(38,False),qw-64)[:2]:
                d.text((qx+32,y),ln,font=font(38,False),fill=(200,225,255)); y+=48
            for ln in wrap(d,scene["quote_zh"],font(52),qw-64)[:2]:
                d.text((qx+32,y+8),ln,font=font(52),fill=(255,255,255)); y+=68
    out=f"ov_{scene['id']}_{beat}.png"; img.save(out); return out,show_photo
def subtitle_png(text,out):
    img=Image.new("RGBA",(W,220),(0,0,0,0)); d=ImageDraw.Draw(img)
    lines=wrap(d,text,font(54),1500); bh=64*len(lines)+36; y0=220-bh-14
    d.rounded_rectangle([150,y0,W-150,206],28,fill=(0,0,0,205))
    for i,ln in enumerate(lines):
        w=d.textlength(ln,font=font(54)); d.text(((W-w)/2,y0+18+i*64),ln,font=font(54),fill=(255,230,80))
    img.save(out); return out
def split_beats(text):
    parts=[];cur=""
    for ch in text:
        cur+=ch
        if ch in "。！？" and len(cur)>=28: parts.append(cur);cur=""
    if cur: parts.append(cur)
    if len(parts)<2: return [text]
    mid=len(parts)//2
    return ["".join(parts[:mid]),"".join(parts[mid:])]
def chunks(text,n=40):
    parts=[];cur=""
    for ch in text:
        cur+=ch
        if ch in "。！？，、" and len(cur)>=n: parts.append(cur);cur=""
    if cur: parts.append(cur)
    return parts or [text]
def main():
    data=json.load(open("scenes.json",encoding="utf-8")); scenes=data["scenes"]
    segs=[]; meta=[]; pexels_ok=0; beats_total=0
    for idx,s in enumerate(scenes):
        beats=split_beats(s["text"])
        for bi,btext in enumerate(beats):
            beats_total+=1
            name=f"{s['id']}_{bi}"
            audio=tts(name,btext); total=dur(audio)+0.3
            query=Q[s["id"]][min(bi,1)]
            bg,credit=fetch_broll(query,name)
            if credit=="Pixabay": pexels_ok+=1
            ov,show_photo=overlay(s,bi,idx,len(scenes),credit)
            cat=os.path.join(ROOT,"assets/vtuber_speaker_bound_clips",CAT[s["emo"]])
            parts=chunks(btext); weights=[len(p) for p in parts]; tw=sum(weights)
            inputs=["-stream_loop","-1","-i",bg,"-loop","1","-i",ov,"-stream_loop","-1","-i",cat,"-i",audio]
            filt=("[0:v]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080[bg];"
                  "[1:v]format=rgba[ov];[bg][ov]overlay=0:0[v1]")
            if show_photo:
                filt+=";[v1]null[v2]"
            else:
                filt+=";[2:v]scale=500:-2[cathost];[v1][cathost]overlay=W-w-28:H-h-170[v2]"
            t=0.0
            for j,p in enumerate(parts):
                sp=subtitle_png(p,f"sub_{name}_{j}.png"); inputs+=["-loop","1","-i",sp]
                seg_d=total*weights[j]/tw; prev="v2" if j==0 else f"v{j+2}"
                filt+=f";[{4+j}:v]format=rgba[sub{j}];[{prev}][sub{j}]overlay=0:H-236:enable='between(t,{t:.2f},{t+seg_d:.2f})'[v{j+3}]"
                t+=seg_d
            last=f"v{len(parts)+2}"; seg=f"seg_{name}.mp4"
            run(["ffmpeg","-y","-v","error"]+inputs+["-filter_complex",filt,"-map",f"[{last}]","-map","3:a",
                 "-t",f"{total:.2f}","-r","30","-c:v","libx264","-pix_fmt","yuv420p","-preset","veryfast","-crf","20",
                 "-af","loudnorm=I=-14:TP=-1.5,aresample=48000,aformat=channel_layouts=stereo","-c:a","aac","-b:a","160k",seg])
            segs.append(seg)
            meta.append({"beat":name,"scene":s["id"],"keyword":s["keyword"],"query":query,"credit":credit,
                         "person":s["person"],"show_photo":show_photo,"duration":round(total,2),
                         "narration":btext[:80],"source":s.get("source")})
            print(name,round(total,1),credit,flush=True)
    open("concat.txt","w").write("\n".join(f"file '{x}'" for x in segs))
    run(["ffmpeg","-y","-v","error","-f","concat","-safe","0","-i","concat.txt","-c","copy","long_raw.mp4"])
    bgm=os.path.join(ROOT,"assets/audio/bgm_ambient.wav")
    if os.path.exists(bgm):
        run(["ffmpeg","-y","-v","error","-i","long_raw.mp4","-stream_loop","-1","-i",bgm,
             "-filter_complex","[1:a]volume=0.07[bgm];[0:a][bgm]amix=inputs=2:duration=first:dropout_transition=2,loudnorm=I=-14:TP=-1.5,aresample=48000[a]",
             "-map","0:v","-map","[a]","-c:v","copy","-c:a","aac","-b:a","160k","long.mp4"])
    else:
        os.rename("long_raw.mp4","long.mp4")
    total=dur("long.mp4")
    # contact sheet: mid frame of every beat segment
    os.makedirs("evidence",exist_ok=True); thumbs=[]
    for seg in segs:
        th=f"evidence/{seg}.jpg"
        run(["ffmpeg","-y","-v","error","-ss",str(max(0.5,dur(seg)/2)),"-i",seg,"-frames:v","1","-vf","scale=320:180",th])
        thumbs.append(th)
    cols=8; rows=(len(thumbs)+cols-1)//cols
    sheet=Image.new("RGB",(cols*320,rows*180),(0,0,0))
    for i,th in enumerate(thumbs): sheet.paste(Image.open(th),((i%cols)*320,(i//cols)*180))
    sheet.save("evidence/contact-sheet.jpg",quality=85)
    run(["ffmpeg","-y","-v","error","-i","long.mp4","-frames:v","1","evidence/first-frame.jpg"])
    # thumbnail
    th=Image.new("RGB",(1280,720),(10,14,34)); d=ImageDraw.Draw(th,"RGBA")
    ph=fetch_photo("taleb")
    if ph:
        p=Image.open(ph).convert("RGB"); scale=max(560/p.width,720/p.height)
        p=p.resize((int(p.width*scale),int(p.height*scale))); p=p.crop((0,0,560,720)); th.paste(p,(720,0))
    for i,ln in enumerate(["比特幣","是不是龐氏？","誰承諾報酬？"]):
        d.text((48,90+i*150),ln,font=font(104),fill=(255,215,0) if i==1 else (255,255,255),stroke_width=3,stroke_fill=(0,0,0))
    th.save("thumbnail.jpg",quality=92)
    out={"title":"比特幣是不是龐氏？Taleb 罵開放式龐氏，Scaramucci 一句話回擊｜名人訪談·喵解讀",
         "duration_sec":round(total,1),"beats":beats_total,"pexels_beats":pexels_ok,
         "azure_chars":azure,"voice":"Azure zh-TW-HsiaoChenNeural +20% (1.2x)",
         "layout":"unified full-frame material, keyword pill, photo right first beat, large quote, cat bottom-right",
         "meta":meta}
    json.dump(out,open("meta.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
    print("DONE",total,"beats",beats_total,"pixabay",pexels_ok,"azure",azure)
    if pexels_ok < beats_total*0.8: raise SystemExit(f"B-roll precise gate fail {pexels_ok}/{beats_total}")
if __name__=="__main__": main()
