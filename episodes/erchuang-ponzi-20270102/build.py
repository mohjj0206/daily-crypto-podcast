#!/usr/bin/env python3
# Ponzi celebrity commentary long: narration-led, person photos + B-roll bg,
# cat host bottom-right half-size, dual-colour subtitles, source labels.
import json, os, subprocess, sys, urllib.request, hashlib
from PIL import Image, ImageDraw, ImageFont, ImageFilter
HERE=os.path.dirname(os.path.abspath(__file__)); os.chdir(HERE)
ROOT=os.path.abspath(os.path.join(HERE,"..",".."))
W,H=1920,1080
FB="/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
FR="/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
def run(c): print("+"," ".join(str(x) for x in c[:5]),flush=True); subprocess.run(c,check=True)
def dur(p): return float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",p]))
def font(s,b=True): return ImageFont.truetype(FB if b else FR,s)
PEOPLE={
 "taleb":("納西姆·塔雷伯","《黑天鵝》作者","https://commons.wikimedia.org/wiki/Special:FilePath/Nassim_Nicholas_Taleb_DLD_2009-012_(cropped).jpg?width=1000"),
 "buffett":("華倫·巴菲特","Berkshire Hathaway","https://commons.wikimedia.org/wiki/Special:FilePath/Warren_Buffett_in_2010.jpg?width=1000"),
 "dimon":("傑米·戴蒙","摩根大通執行長","https://commons.wikimedia.org/wiki/Special:FilePath/Jamie_Dimon,_CEO_of_JPMorgan_Chase.jpg?width=1000"),
 "scaramucci":("安東尼·斯卡拉穆奇","SkyBridge Capital 創辦人","scaramucci_photo.jpg"),
 "saylor":("麥可·塞勒","Strategy 創辦人","saylor_photo.jpg"),
 "dalio":("瑞·達里歐","橋水基金創辦人","https://commons.wikimedia.org/wiki/Special:FilePath/Web_Summit_2018_-_Forum_-_Day_2,_November_7_HM1_7481_(44858045925).jpg?width=1000"),
}
BROLL=["assets/broll_3d/broll2_wallstreet.mp4","assets/broll_3d/broll3_vault.mp4",
 "assets/broll_3d/metaphor_bull_vs_bear.mp4","assets/broll_3d/broll1_shatter.mp4",
 "assets/broll_ai_concepts/metaphor_bull_vs_bear.mp4","assets/broll_ai_concepts/broll3_vault.mp4"]
CAT={"explain":"cat_solo_explain.mp4","emphasize":"cat_solo_emphasize.mp4","curious":"cat_solo_curious.mp4",
 "shocked":"cat_solo_shocked.mp4","roast":"cat_solo_roast.mp4","serious":"cat_solo_emphasize.mp4","warn":"cat_solo_roast.mp4"}
azure_chars=0
def tts(name,text):
    global azure_chars; out=f"tts_{name}.mp3"
    if os.path.exists(out) and os.path.getsize(out)>5000: return out
    key=os.environ["AZURE_SPEECH_KEY"]; region=os.environ.get("AZURE_SPEECH_REGION","eastasia")
    ssml=(f'<speak version="1.0" xml:lang="zh-TW"><voice name="zh-TW-HsiaoChenNeural">'
          f'<prosody rate="+20%">{text}</prosody></voice></speak>')
    req=urllib.request.Request(f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
        data=ssml.encode(),method="POST",headers={"Ocp-Apim-Subscription-Key":key,
        "Content-Type":"application/ssml+xml","X-Microsoft-OutputFormat":"audio-24khz-96kbitrate-mono-mp3"})
    data=urllib.request.urlopen(req,timeout=60).read(); open(out,"wb").write(data)
    azure_chars+=len(text); return out
def fetch_photo(person):
    name,role,src=PEOPLE[person]; out=f"photo_{person}.jpg"
    if os.path.exists(out):
        try: Image.open(out).verify(); return out
        except Exception: os.remove(out)
    if not src.startswith("http"):
        return src if os.path.exists(src) else None
    try:
        req=urllib.request.Request(src,headers={"User-Agent":"MeowWoofCrypto/1.0"})
        open(out,"wb").write(urllib.request.urlopen(req,timeout=60).read())
        Image.open(out).verify(); return out
    except Exception as e:
        print("photo fail",person,e); return None
def wrap(d,text,f,maxw):
    lines=[]; cur=""
    for ch in text:
        if d.textlength(cur+ch,font=f)>maxw and cur: lines.append(cur); cur=ch
        else: cur+=ch
    if cur: lines.append(cur)
    return lines
def card(scene,idx,total):
    img=Image.new("RGBA",(W,H),(8,12,28,110)); d=ImageDraw.Draw(img,"RGBA")
    for x in range(0,W,72): d.line([(x,0),(x,H)],fill=(255,255,255,14))
    for y in range(0,H,72): d.line([(0,y),(W,y)],fill=(255,255,255,14))
    person=scene["person"]; left = idx%2==0
    if person!="none":
        ph=fetch_photo(person)
        if ph:
            p=Image.open(ph).convert("RGB"); p.thumbnail((760,860))
            x=1080 if left else 80; img.paste(p,(x,60))
            d.rectangle([x,60,x+p.width,60+p.height],outline=(255,215,0),width=5)
        name,role,_=PEOPLE[person]
        tx=90 if left else 980
        d.rounded_rectangle([tx,120,tx+760,300],24,fill=(10,16,40,225),outline=(90,220,255),width=3)
        d.text((tx+36,145),name,font=font(58),fill=(255,255,255))
        d.text((tx+36,225),role,font=font(36,False),fill=(170,220,255))
    else:
        tx=90
    d.rounded_rectangle([tx,340,tx+760,470],24,fill=(90,30,140,235))
    d.text((tx+36,365),scene["chapter"],font=font(40),fill=(255,255,255))
    for i,ln in enumerate(wrap(d,scene["keyword"],font(72),690)[:2]):
        d.text((tx+36,485+i*88),ln,font=font(72),fill=(255,215,0))
    y=690
    if scene.get("quote_en"):
        d.rounded_rectangle([tx,y,tx+700,y+200],20,fill=(0,0,0,190),outline=(255,255,255),width=2)
        for i,ln in enumerate(wrap(d,scene["quote_en"],font(30,False),640)[:2]):
            d.text((tx+30,y+16+i*40),ln,font=font(30,False),fill=(255,255,255))
        for i,ln in enumerate(wrap(d,scene["quote_zh"],font(36),640)[:2]):
            d.text((tx+30,y+108+i*48),ln,font=font(38),fill=(255,255,255))
    d.text((60,36),scene.get("source","示意影片"),font=font(34),fill=(255,255,255),
           stroke_width=2,stroke_fill=(0,0,0))
    d.text((60,H-52),f"名人訪談·喵解讀  {idx+1}/{total}",font=font(30,False),fill=(180,200,230))
    out=f"card_{scene['id']}.png"; img.save(out); return out
def subtitle_png(text,out):
    img=Image.new("RGBA",(W,220),(0,0,0,0)); d=ImageDraw.Draw(img)
    lines=wrap(d,text,font(54),1500)
    # split long narration into <=2 line chunks handled by caller segments
    bh=64*len(lines)+36; y0=220-bh-16
    d.rounded_rectangle([150,y0,W-150,220-16],28,fill=(0,0,0,205))
    for i,ln in enumerate(lines):
        w=d.textlength(ln,font=font(54)); d.text(((W-w)/2,y0+18+i*64),ln,font=font(54),fill=(255,230,80))
    img.save(out); return out
def chunks(text,n=42):
    parts=[]; cur=""
    for ch in text:
        cur+=ch
        if ch in "。！？" and len(cur)>=n: parts.append(cur); cur=""
    if cur: parts.append(cur)
    return parts
def main():
    data=json.load(open("scenes.json",encoding="utf-8")); scenes=data["scenes"]
    segs=[]; meta=[]
    for idx,s in enumerate(scenes):
        audio=tts(s["id"],s["text"]); total=dur(audio)+0.35
        bg=os.path.join(ROOT,BROLL[idx%len(BROLL)])
        cardp=card(s,idx,len(scenes))
        cat=os.path.join(ROOT,"assets/vtuber_speaker_bound_clips",CAT[s["emo"]])
        parts=chunks(s["text"]); weights=[len(p) for p in parts]; tw=sum(weights)
        inputs=["-stream_loop","-1","-i",bg,"-loop","1","-i",cardp,"-stream_loop","-1","-i",cat,"-i",audio]
        filt=("[0:v]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,"
              "eq=brightness=-0.35:saturation=0.7[bg];"
              "[1:v]format=rgba,colorchannelmixer=aa=0.92[card];"
              "[bg][card]overlay=0:0[v1];"
              "[2:v]scale=520:-2[cathost];[v1][cathost]overlay=W-w-36:H-h-150[v2]")
        t=0.0
        for j,p in enumerate(parts):
            sp=subtitle_png(p,f"sub_{s['id']}_{j}.png"); inputs+=["-loop","1","-i",sp]
            seg_d=total*weights[j]/tw
            prev="v2" if j==0 else f"v{j+2}"
            filt+=f";[{4+j}:v]format=rgba[sub{j}];[{prev}][sub{j}]overlay=0:H-236:enable='between(t,{t:.2f},{t+seg_d:.2f})'[v{j+3}]"
            t+=seg_d
        last=f"v{len(parts)+2}"
        seg=f"seg_{s['id']}.mp4"
        run(["ffmpeg","-y","-v","error"]+inputs+["-filter_complex",filt,"-map",f"[{last}]","-map","3:a",
             "-t",f"{total:.2f}","-r","30","-c:v","libx264","-pix_fmt","yuv420p","-preset","veryfast","-crf","20",
             "-af","loudnorm=I=-14:TP=-1.5,aresample=48000,aformat=channel_layouts=stereo","-c:a","aac","-b:a","160k",seg])
        segs.append(seg); meta.append({"id":s["id"],"chapter":s["chapter"],"keyword":s["keyword"],
            "claim":s["text"][:60],"source":s.get("source"),"person":s["person"],
            "broll_keywords":s["broll"],"broll_score":s["score"],"duration":round(total,2)})
        print(s["id"],round(total,1),flush=True)
    open("concat.txt","w").write("\n".join(f"file '{x}'" for x in segs))
    run(["ffmpeg","-y","-v","error","-f","concat","-safe","0","-i","concat.txt","-c","copy","long_raw.mp4"])
    bgm=os.path.join(ROOT,"assets/audio/bgm_ambient.wav")
    run(["ffmpeg","-y","-v","error","-i","long_raw.mp4","-stream_loop","-1","-i",bgm,
         "-filter_complex","[1:a]volume=0.07[bgm];[0:a][bgm]amix=inputs=2:duration=first:dropout_transition=2,loudnorm=I=-14:TP=-1.5,aresample=48000[a]",
         "-map","0:v","-map","[a]","-c:v","copy","-c:a","aac","-b:a","160k","long.mp4"])
    total=dur("long.mp4")
    # thumbnail: Taleb right, conflict text left
    th=Image.new("RGB",(1280,720),(10,14,34)); d=ImageDraw.Draw(th,"RGBA")
    ph=fetch_photo("taleb")
    if ph:
        p=Image.open(ph).convert("RGB"); p.thumbnail((560,720)); th.paste(p,(1280-p.width,0))
    d.rectangle([0,0,760,720],fill=(10,14,34,235))
    for i,(ln,col) in enumerate([("比特幣是",(255,255,255)),("龐氏騙局？",(255,80,80)),("誰承諾報酬？",(255,215,0))]):
        d.text((48,90+i*150),ln,font=font(112),fill=col,stroke_width=3,stroke_fill=(0,0,0))
    d.rounded_rectangle([48,560,620,650],18,fill=(255,215,0))
    d.text((78,578),"名人訪談·喵解讀",font=font(48),fill=(0,0,0))
    th.save("thumbnail.jpg",quality=92)
    os.makedirs("evidence",exist_ok=True); t=0.0; thumbs=[]
    for i,m in enumerate(meta):
        run(["ffmpeg","-y","-v","error","-ss",f"{t+m['duration']/2:.2f}","-i","long.mp4","-frames:v","1",f"evidence/{i:02d}_{m['id']}.jpg"])
        thumbs.append(Image.open(f"evidence/{i:02d}_{m['id']}.jpg").resize((480,270))); t+=m["duration"]
    cols=4; rows=(len(thumbs)+cols-1)//cols
    sheet=Image.new("RGB",(cols*480,rows*270),(0,0,0))
    for i,im in enumerate(thumbs): sheet.paste(im,((i%cols)*480,(i//cols)*270))
    sheet.save("evidence/contact-sheet.jpg",quality=88)
    json.dump({"title":data["title"],"duration_sec":round(total,1),"azure_chars_synthesized":azure_chars,
               "voice":"Azure zh-TW-HsiaoChenNeural +20% (1.2x)","scenes":meta},
              open("meta.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
    print("TOTAL",round(total,1),"azure_chars",azure_chars)
if __name__=="__main__": main()
