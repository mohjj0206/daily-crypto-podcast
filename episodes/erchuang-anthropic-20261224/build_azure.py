#!/usr/bin/env python3
"""二創 Anthropic 密碼學正式版（10-15分）：r6 版型參數 + 章節教學。
版型一證據全幅(左黃字關鍵詞同步切換/左上來源/右上章節/底部雙色單行字幕)為主，
版型二自製圖表數字動畫+會動主播庫窗穿插。證據卡自製引文卡標來源，不冒充截圖。
配音：Azure 金鑰僅 GitHub Secrets、本機無；Google TTS 429；Edge 連線被擋 -> 本機 Piper 備援（回報註明）。"""
import subprocess, os, re, math, json
from PIL import Image, ImageDraw, ImageFont
from scenes import SCENES
os.chdir(os.path.dirname(os.path.abspath(__file__)))
HOSTDIR="host"
FB="/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"; FR="/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
def F(s,b=True): return ImageFont.truetype(FB if b else FR,s)
Y=(255,215,0);W=(255,255,255);CY=(90,220,255);R=(255,90,90);G=(110,255,170);M=(170,185,210);O=(255,150,60);P=(190,140,255)
ACC={"Y":Y,"CY":CY,"R":R,"G":G,"O":O,"P":P}
def run(c): subprocess.run(c,check=True)
def dur(f): return float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",f]))
def clamp(x): return max(0,min(1,x))
def stage(p,i,n=3):
    x=clamp((p-i/(n+1))*4); return x*x*(3-2*x)  # smoothstep平滑揭示

def ass_time(s): return f"{int(s//3600)}:{int(s%3600//60):02d}:{s%60:05.2f}"
def make_ass(name,lines):
    head="""[Script Info]
ScriptType: v4.00+
PlayResX: 1280
PlayResY: 720
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: SubCmt,Noto Sans CJK TC,56,&H0000D7FF,&H00FFFFFF,&H00000000,&HA0000000,-1,0,0,0,100,100,0,0,1,4,1,2,40,360,36,1
Style: SubOrig,Noto Sans CJK TC,58,&H00FFFFFF,&H00FFFFFF,&H00000000,&HA0000000,-1,0,0,0,100,100,0,0,1,4,1,2,40,40,40,1
Style: SrcCmt,Noto Sans CJK TC,24,&H0000D7FF,&H00FFFFFF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,2,1,7,26,26,22,1
Style: SrcOrig,Noto Sans CJK TC,24,&H00FFFFFF,&H00FFFFFF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,2,1,7,26,26,22,1
Style: Chap,Noto Sans CJK TC,26,&H0000D7FF,&H00FFFFFF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,2,1,9,26,26,22,1
Style: Key,Noto Sans CJK TC,50,&H0000D7FF,&H00FFFFFF,&H00000000,&H60000000,-1,0,0,0,100,100,0,0,1,4,2,1,48,48,120,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev="".join(f"Dialogue: 0,{ass_time(a)},{ass_time(b)},{st},,0,0,0,,{tx}\n" for a,b,st,tx in lines)
    open(f"{name}.ass","w").write(head+ev)
def sub_lines(text,total,style):
    raw=[p for p in re.split(r"(?<=[。？！：，、；])",text) if p];parts=[]
    for p in raw:
        while len(p)>15: parts.append(p[:15]);p=p[15:]
        if p: parts.append(p)
    lines=[];t=0
    for p in parts:
        d=total*len(p)/len(text);lines.append((t,t+d,style,p));t+=d
    return lines

cat=Image.open("cat_avatar.png").convert("RGBA").resize((150,150))
mask=Image.new("L",(150,150),0);ImageDraw.Draw(mask).ellipse([0,0,150,150],fill=255)
badge=Image.new("RGBA",(160,160),(0,0,0,0));badge.paste(cat,(5,5),mask)
ImageDraw.Draw(badge).ellipse([5,5,155,155],outline=(255,200,60,255),width=4)
badge.save("cat_badge.png")

import html, urllib.request, urllib.error, time
AZURE_CHARS=0
def tts(name,text):
    global AZURE_CHARS
    if not os.path.exists(f"{name}.mp3"):
        key=os.environ["AZURE_SPEECH_KEY"]; region=os.environ.get("AZURE_SPEECH_REGION","eastasia")
        ssml=f"<speak version='1.0' xml:lang='zh-TW'><voice name='zh-TW-HsiaoChenNeural'><prosody rate='-8%'>{html.escape(text)}</prosody></voice></speak>"
        req=urllib.request.Request(f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",data=ssml.encode(),headers={"Ocp-Apim-Subscription-Key":key,"Content-Type":"application/ssml+xml","X-Microsoft-OutputFormat":"audio-24khz-96kbitrate-mono-mp3","User-Agent":"daily-crypto-podcast"})
        for attempt in range(3):
            try:
                data=urllib.request.urlopen(req,timeout=120).read(); break
            except urllib.error.HTTPError as e:
                print("Azure HTTP",e.code,name,flush=True)
                if e.code==429 and attempt<2: time.sleep(25); continue
                raise
        open(f"{name}_raw.mp3","wb").write(data); time.sleep(3.2)
        AZURE_CHARS+=len(text)
        run(["ffmpeg","-y","-v","error","-i",f"{name}_raw.mp3","-filter:a","loudnorm=I=-14:TP=-1.5",f"{name}.mp3"])
    return dur(f"{name}.mp3")

def evidence_card(name,title,lines,accent):
    im=Image.new("RGB",(1280,720),(11,16,32));d=ImageDraw.Draw(im)
    for yy in range(720):
        c=(11+int(14*yy/720),16+int(10*yy/720),32+int(22*yy/720));d.line([(0,yy),(1280,yy)],fill=c)
    for x in range(0,1280,56): d.line([(x,0),(x,720)],fill=(24,34,58))
    d.rectangle([0,0,1280,8],fill=Y)
    for yy in range(720):
        v=int(10+8*yy/720);d.line([(0,yy),(620,yy)],fill=(v,v+4,v+14))
    d.rounded_rectangle([656,110,1240,600],18,fill=(246,243,235),outline=accent,width=6)
    d.rounded_rectangle([656,110,1240,164],18,fill=accent);d.rectangle([656,140,1240,164],fill=accent)
    d.text((688,120),title,font=F(33),fill=(15,20,35))
    yy=196
    for ln in lines:
        d.text((692,yy),ln,font=F(30,False),fill=(28,32,44));yy+=50
    d.text((692,552),"自製引文卡 · 非截圖",font=F(20,False),fill=(120,125,140))
    im.save(f"{name}_card.png")

def bg(title):
    im=Image.new("RGB",(1280,720),(11,16,32));d=ImageDraw.Draw(im)
    for yy in range(720):
        c=(11+int(14*yy/720),16+int(10*yy/720),32+int(22*yy/720));d.line([(0,yy),(1280,yy)],fill=c)
    for x in range(0,900,56): d.line([(x,0),(x,720)],fill=(26,36,60))
    d.rectangle([0,0,1280,8],fill=Y);d.text((44,30),title,font=F(44),fill=Y)
    d.text((44,640),"幣圈報報 · 自製圖表",font=F(20,False),fill=M)
    return im,d
def big(d,xy,t,s,c,anchor="la"): d.text(xy,t,font=F(s),fill=c,anchor=anchor,stroke_width=2,stroke_fill=(0,0,0))
def arrow(d,x1,y1,x2,y2,c,w=8):
    d.line([(x1,y1),(x2,y2)],fill=c,width=w);a=math.atan2(y2-y1,x2-x1)
    for da in (2.7,-2.7): d.line([(x2,y2),(x2+26*math.cos(a+da),y2+26*math.sin(a+da))],fill=c,width=w)

def d_roadmap(p):
    im,d=bg("八個問題，一次聊完")
    items=["兩件事分清楚","格密碼是什麼","銀河級成本","比特幣為什麼沒事","222篇筆記審查","存量舊幣隱患","頻道立場"]
    for i,t in enumerate(items):
        s=stage(p,i,7)
        if s<=0: continue
        x=60;y=130+i*68
        d.rounded_rectangle([x,y,x+820,y+58],14,outline=CY,width=4)
        big(d,(x+24,y+10),f"{i+1}",32,Y);big(d,(x+80,y+12),t,28,W)
    return im
def d_two_events(p):
    im,d=bg("先恐慌，後狂歡")
    d.line([(80,380),(860,380)],fill=M,width=6)
    pts=[("12/1","541頁攻擊論文",R,"市場恐慌"),("12/23","222篇防禦筆記",G,"市場狂歡")]
    for i,(t,v,c,mood) in enumerate(pts):
        x=240+i*460;s=stage(p,i);yy=int(380-110*s)
        d.ellipse([x-24,yy-24,x+24,yy+24],fill=c);d.line([(x,yy),(x,380)],fill=c,width=4)
        big(d,(x,180),t,44,c,"ma");big(d,(x,430),v,32,W,"ma");big(d,(x,485),mood,30,c,"ma")
    if stage(p,2)>0: big(d,(460,565),"原文都不支持",36,Y,"ma")
    return im
def d_lattice(p):
    im,d=bg("格密碼：高維格子點")
    s=stage(p,0)
    for i in range(9):
        for j in range(6):
            x=110+i*85;y=190+j*62
            if (i+j)/14<s: d.ellipse([x-7,y-7,x+7,y+7],fill=CY)
    if stage(p,1)>0:
        arrow(d,195,252,535,438,Y,7);big(d,(365,300),"最短向量？",34,Y,"ma")
    if stage(p,2)>0: big(d,(460,580),"高維度下極難計算",34,G,"ma")
    return im
def d_pages(p):
    im,d=bg("四篇論文：一攻三守")
    s=stage(p,0);big(d,(60,165),"攻擊篇",34,R)
    d.rounded_rectangle([60,220,60+int(760*s),300],12,fill=R)
    big(d,(84,238),"283 頁 · 銀河級量子演算法",32,(20,20,20))
    big(d,(60,330),"銀河級量子演算法 · 挑戰格密碼",28,W)
    s2=stage(p,1);big(d,(60,415),"防守三篇",34,G)
    d.rounded_rectangle([60,470,60+int(700*s2),535],12,fill=G)
    big(d,(84,484),"258 頁 · 三篇防守",32,(20,20,20))
    big(d,(60,555),"補強非結構化格密碼理論基礎",28,W)
    return im
def d_cost(p):
    im,d=bg("2^1000 次運算，還不夠")
    s=stage(p,0);big(d,(70,185),"2^1000",int(60+70*s),CY)
    big(d,(70,350),"假設攻擊者擁有的量子運算量",30,M)
    big(d,(70,402),"約 10^301，比宇宙原子數還大",30,W)
    if stage(p,1)>0:
        d.rounded_rectangle([60,475,860,572],16,outline=R,width=6)
        big(d,(460,500),"仍遠低於攻擊所需成本",38,R,"ma")
    return im
def d_asymptotic(p):
    im,d=bg("漸近贏，具體輸")
    d.line([(90,540),(860,540)],fill=M,width=4);d.line([(90,540),(90,170)],fill=M,width=4)
    big(d,(860,555),"規模 n",26,M,"ma");big(d,(90,140),"攻擊成本",26,M,"ma")
    s=stage(p,0)
    pts=[(90+int(700*t),540-int(330*(t**2.2))) for t in [i/40*s for i in range(41)]]
    if len(pts)>1: d.line(pts,fill=R,width=6)
    big(d,(640,215),"已知最佳攻擊",28,R)
    pts2=[(90+int(700*t),540-int(330*(t**1.15))*0.55) for t in [i/40*stage(p,1) for i in range(41)]]
    if len(pts2)>1: d.line(pts2,fill=CY,width=6)
    big(d,(600,420),"新演算法（漸近更優）",28,CY)
    x=90+int(700*0.24);d.line([(x,540),(x,210)],fill=Y,width=4)
    big(d,(x,575),"n=256 固定",26,Y,"ma")
    return im
def d_locks(p):
    im,d=bg("兩把鎖，別搞混")
    d.rounded_rectangle([50,180,430,545],16,outline=O,width=6);big(d,(240,210),"格密碼",40,O,"ma")
    big(d,(240,285),"後量子標準",32,W,"ma");big(d,(240,345),"ML-KEM / ML-DSA",28,CY,"ma")
    if stage(p,1)>0: big(d,(240,440),"長期餘裕被挑戰",32,O,"ma")
    d.rounded_rectangle([470,180,870,545],16,outline=G,width=6);big(d,(670,210),"橢圓曲線",40,G,"ma")
    big(d,(670,285),"比特幣現行簽章",32,W,"ma");big(d,(670,345),"這次沒被打到",28,CY,"ma")
    if stage(p,2)>0: big(d,(670,440),"量子風險是另一條線",32,Y,"ma")
    big(d,(450,330),"≠",44,Y,"ma")
    return im
def d_keys(p):
    im,d=bg("兩把鑰匙的設計")
    d.rounded_rectangle([60,230,380,470],16,outline=CY,width=6)
    big(d,(220,265),"日常鑰匙",38,CY,"ma");big(d,(220,335),"橢圓曲線 P-521",29,W,"ma");big(d,(220,390),"輕便 · 省手續費",27,M,"ma")
    if stage(p,1)>0: arrow(d,400,350,520,350,Y,10);big(d,(460,285),"綁定",30,Y,"ma")
    if stage(p,2)>0:
        d.rounded_rectangle([540,230,870,470],16,outline=G,width=6)
        big(d,(705,265),"備份鑰匙",38,G,"ma");big(d,(705,335),"SHRINCS 雜湊簽章",29,W,"ma");big(d,(705,390),"笨重 · 抗量子",27,M,"ma")
    big(d,(460,530),"威脅成真：禁用舊鑰匙，用備份取錢",32,Y,"ma")
    return im
def d_block(p):
    im,d=bg("抗量子簽名，吃掉區塊")
    rows=[("Taproot 現行",4728,"筆/區塊",G),("無狀態 SHRINCS",321,"筆/區塊",R)]
    for i,(t,v,u,c) in enumerate(rows):
        s=stage(p,i);y=205+i*165;big(d,(50,y),t,32,W)
        w=int(720*(v/4728)*s)
        d.rounded_rectangle([50,y+52,50+max(w,14),y+112],10,fill=c)
        big(d,(68+max(w,14),y+60),f"約 {int(v*s):,} {u}",32,c)
    big(d,(460,570),"容量代價約 93% · 安全升級不是免費",32,Y,"ma")
    return im
def d_oldcoins(p):
    im,d=bg("沒補的那個洞：存量舊幣")
    d.rounded_rectangle([50,190,430,540],16,outline=G,width=6);big(d,(240,225),"未來新錢包",38,G,"ma")
    big(d,(240,320),"圖紙已審查",34,W,"ma");big(d,(240,400),"三處隱患已挑出",29,CY,"ma")
    if stage(p,1)>0:
        d.rounded_rectangle([470,190,870,540],16,outline=R,width=6);big(d,(670,225),"存量舊幣",38,R,"ma")
        big(d,(670,320),"原文未觸及",34,W,"ma");big(d,(670,400),"凍結？放任？未回答",29,Y,"ma")
    return im
def d_migration(p):
    im,d=bg("不押注單一數學假設")
    items=[("持續遷移","後量子標準推進",CY),("混合方案","不同數學基礎",G),("快速替換","單一演算法可換",Y)]
    for i,(t,v,c) in enumerate(items):
        x=50+i*285;s=stage(p,i)
        if s<=0: continue
        yy=int(230+(1-s)*50)
        d.rounded_rectangle([x,yy,x+260,yy+240],16,outline=c,width=6)
        big(d,(x+130,yy+55),t,36,c,"ma");big(d,(x+130,yy+140),v,27,W,"ma")
    big(d,(460,545),"安全目標：分散假設，不是選最強",33,Y,"ma")
    return im
def d_signals(p):
    im,d=bg("接下來，盯三個訊號")
    items=[("抗量子提案","走到哪一步",CY),("存量舊幣","怎麼處理",Y),("量子硬體","錯誤率里程碑",G)]
    for i,(t,v,c) in enumerate(items):
        x=50+i*285;s=stage(p,i)
        d.arc([x+30,200,x+230,400],180,360,fill=c,width=14)
        a=math.radians(180+140*s);d.line([(x+130,300),(x+130+85*math.cos(a),300+85*math.sin(a))],fill=c,width=8)
        big(d,(x+130,420),t,29,W,"ma");big(d,(x+130,465),v,26,c,"ma")
    big(d,(460,545),"不盯恐慌標題，盯工程進度",34,Y,"ma")
    return im

def d_todo(p):
    im,d=bg("現在該做什麼？")
    items=[("不用重寫錢包","原文：無緊急遷移理由",G),("不重複用地址","今天就能做",CY),("保管好私鑰","備份與冷錢包",Y),("盯升級路徑","提案與舊幣處理",O)]
    for i,(t,v,c) in enumerate(items):
        ss=stage(p,i,4)
        if ss<=0: continue
        y=160+i*105
        d.rounded_rectangle([60,y,860,y+86],14,outline=c,width=4)
        big(d,(95,y+20),"✓",38,c);big(d,(160,y+22),t,33,W);big(d,(520,y+26),v,26,c)
    return im

DESIGNS={k:v for k,v in list(globals().items()) if k.startswith("d_")}
CATFILE={"normal":"ether-meow-normal-v1.mp4","explain":"ether-meow-explain-v1.mp4","warn":"ether-meow-warn-v1.mp4",
"audit":"ether-meow-audit-v1.mp4","serious":"ether-meow-serious-v2.mp4","listen":"ether-meow-listen-v1.mp4","shocked":"ether-meow-shocked-v1.mp4"}

BLACKLIST=["鉤子","hook","Hook","簡報主題","衝突開場","版型一","版型二","逗哏","捧哏","拆解","我們沒這麼偉大","沒這麼偉大"]  # Mo 23:55分享討論;12-25討論用語零外露
for _sc in SCENES:
    for _w in BLACKLIST: assert _w not in str(_sc), f"internal term {_w} in {_sc[0]}"

# v5 gates (Mo 12-25): interview preceded by 重點 intro; commentary quotes key sentence; subs contiguous aligned
for _i,_sc in enumerate(SCENES):
    if _sc[1]=="I":
        assert _i>0 and "先聽重點" in SCENES[_i-1][2], f"{_sc[0]} interview must be preceded by 先聽重點 scene"
        assert "「" in _sc[5][3] and "」" in _sc[5][3], f"{_sc[0]} commentary must quote key sentence"
        _subs=_sc[5][2]
        assert all(abs(_subs[j+1][0]-_subs[j][1])<0.01 for j in range(len(_subs)-1)), f"{_sc[0]} subs not contiguous/aligned"
assert SCENES[0][2].startswith("開場"), "first scene must be 開場說明"
assert SCENES[-1][2].startswith("結尾"), "last scene must be 結尾"
assert "SubCmt,Noto Sans CJK TC,56" in open(__file__).read() and "SubOrig,Noto Sans CJK TC,58" in open(__file__).read(), "subtitle font floor"
FPS=30  # Mo 23:55 圖卡30fps
meta=[];t0=0.0
for name,kind,chap,key,text,extra in SCENES:
    total=dur(extra[0]) if kind=="I" else tts(name,text)
    meta.append({"id":name,"type":kind,"chapter":chap,"start":round(t0,2),"dur":round(total,2),"chars":len(text)})
    t0+=total
    if os.path.exists(f"seg_{name}.mp4") and os.path.getsize(f"seg_{name}.mp4")>100000:
        print(name,"cached",flush=True);continue
    if kind=="I":
        clip,src,subs,cmt=extra
        assert subs and subs[0][0]<=1.0, f"{name} interview subs must start at 0"
        _cov=sum(y-x for x,y,_ in subs); _span=subs[-1][1]-subs[0][0]
        assert _cov/_span>=0.95, f"{name} interview translation coverage {_cov/_span:.2f} < 0.95 (漏句)"
        assert all(subs[i+1][0]-subs[i][1]<=2.0 for i in range(len(subs)-1)), f"{name} interview sub gap >2s"
        _scale=total/subs[-1][1]
        ass=[(0,total,"SrcOrig",src),(0,total,"Chap",chap),(0,total,"Key",key.replace("\n","\\N"))]
        ass+=[(x*_scale,y*_scale,"SubOrig",tx) for x,y,tx in subs]
        make_ass(name,ass)
        run(["ffmpeg","-y","-v","error","-i",clip,"-filter_complex",f"[0:v]scale=1280:720,ass={name}.ass[v];[0:a]loudnorm=I=-14:TP=-1.5[a]",
             "-map","[v]","-map","[a]","-c:v","libx264","-preset","veryfast","-r","30","-c:a","aac","-ar","48000","-ac","2",f"seg_{name}_orig.mp4"])
        # Mo 20:06: commentary voice+ yellow subtitle interleaved under interview (freeze frame)

        cdur=tts(f"{name}_cmt",cmt)
        run(["ffmpeg","-y","-v","error","-sseof","-0.5","-i",clip,"-frames:v","1",f"{name}_freeze.jpg"])
        cass=[(0,cdur,"SrcCmt","幣圈報報 · 評論")]+sub_lines(cmt,cdur,"SubCmt")
        make_ass(f"{name}_cmt",cass)
        run(["ffmpeg","-y","-v","error","-loop","1","-i",f"{name}_freeze.jpg","-stream_loop","-1","-i",f"{HOSTDIR}/ether-meow-explain-v1.mp4","-i",f"{name}_cmt.mp3",
             "-filter_complex",f"[0:v]scale=1280:720[bg];[1:v]crop=520:520:320:90,scale=280:280[h];[bg][h]overlay=972:412,ass={name}_cmt.ass[v]","-map","[v]","-map","2:a","-c:v","libx264","-preset","veryfast","-r","30","-c:a","aac","-ar","48000","-ac","2","-t",str(cdur),f"seg_{name}_cmt.mp4"])
        open(f"{name}_list.txt","w").write(f"file 'seg_{name}_orig.mp4'\nfile 'seg_{name}_cmt.mp4'\n")
        run(["ffmpeg","-y","-v","error","-f","concat","-safe","0","-i",f"{name}_list.txt","-c","copy",f"seg_{name}.mp4"])
        total=total+cdur; meta[-1]["dur"]=round(total,2); t0+=cdur
    elif kind=="E":
        # Mo 20:01 style: big VTuber host explains, minimal left info, no dense card
        title,lines,src,acc,substyle,key2=extra
        im=Image.new("RGB",(1280,720),(11,16,32));d=ImageDraw.Draw(im)
        for yy in range(720):
            d.line([(0,yy),(1280,yy)],fill=(11+int(14*yy/720),16+int(10*yy/720),32+int(22*yy/720)))
        for x in range(0,700,56): d.line([(x,0),(x,720)],fill=(24,34,58))
        d.rectangle([0,0,1280,8],fill=Y)
        d.text((48,70),title,font=F(40),fill=ACC[acc])
        yy=150
        for ln in lines[:4]:
            d.text((48,yy),ln,font=F(30,False),fill=W);yy+=52
        d.text((48,640),"自製引文整理 · 非截圖",font=F(20,False),fill=M)
        im.save(f"{name}_card.png")
        srcstyle="SrcOrig" if substyle=="SubOrig" else "SrcCmt"
        split=total*0.55
        ass=[(0,total,srcstyle,src),(0,total,"Chap",chap),
             (0,split,"Key","{\\pos(48,470)}"+key.replace("\n","\\N")),(split,total,"Key","{\\pos(48,470)}"+key2.replace("\n","\\N"))]
        ass+=sub_lines(text,total,substyle)
        make_ass(name,ass)
        emo=["explain","normal","audit","shocked"][len(meta)%4]
        host=f"{HOSTDIR}/{CATFILE[emo]}"
        run(["ffmpeg","-y","-v","error","-loop","1","-i",f"{name}_card.png","-stream_loop","-1","-i",host,"-i",f"{name}.mp3",
             "-filter_complex",f"[1:v]crop=520:520:320:90,scale=280:280[h];[0:v][h]overlay=972:412,ass={name}.ass[v]",
             "-map","[v]","-map","2:a","-c:v","libx264","-preset","veryfast","-r","30","-c:a","aac","-ar","48000","-ac","2","-t",str(total),f"seg_{name}.mp4"])
    else:
        emo=extra[0];fn=DESIGNS[key]
        ass=[(0,total,"SrcCmt","幣圈報報 · 分享與討論"),(0,total,"Chap",chap)]+sub_lines(text,total,"SubCmt")
        make_ass(name,ass)
        frames=int(total*FPS);host=f"{HOSTDIR}/{CATFILE[emo]}"
        cmd=["ffmpeg","-y","-v","error","-f","rawvideo","-pix_fmt","rgb24","-s","1280x720","-r",str(FPS),"-i","-",
             "-stream_loop","-1","-i",host,"-i",f"{name}.mp3",
             "-filter_complex",f"[1:v]crop=520:520:320:90,scale=280:280[h];[0:v][h]overlay=972:412,ass={name}.ass,fps=30[v]",
             "-map","[v]","-map","2:a","-c:v","libx264","-preset","veryfast","-c:a","aac","-ar","48000","-ac","2","-t",str(total),f"seg_{name}.mp4"]
        proc=subprocess.Popen(cmd,stdin=subprocess.PIPE)
        for i in range(frames): proc.stdin.write(fn(i/max(frames-1,1)).tobytes())
        proc.stdin.close();proc.wait();assert proc.returncode==0,name
    print(name,kind,chap,round(total,1),flush=True)

with open("list.txt","w") as f:
    for s in SCENES: f.write(f"file 'seg_{s[0]}.mp4'\n")
run(["ffmpeg","-y","-v","error","-f","concat","-safe","0","-i","list.txt","-c","copy","long-azure.mp4"])
json.dump(meta,open("meta-azure.json","w"),ensure_ascii=False,indent=1)
_iv=sum(m["dur"] for m in meta if m["type"]=="I");_tot=dur("long-azure.mp4")
print("TOTAL",round(_tot,1),"interview",round(_iv,1),"ratio",round(_iv/_tot,3))
assert _iv/_tot>=0.50, "interview ratio below 50%"
assert _tot>=600, f"total {_tot:.0f}s below 10min"


# ---- Shorts (Azure voice, same card design as r1) ----
SHORTS_TEXT="AI寫了五百四十一頁論文，比特幣被破解了嗎？審查小組說，就算給攻擊者二的一千次方次量子運算，攻擊格密碼還是遠遠不夠。那筆帳不是比特幣的，比特幣用的根本是另一把鎖。但三週後兩百二十二篇筆記，又挑出三處實戰隱患，還有一個洞沒補。完整分享在主片，點進來看一起討論，順手訂閱幣圈報報。"
stotal=tts("shorts",SHORTS_TEXT)
im=Image.new("RGB",(1080,1920),(10,14,30));d=ImageDraw.Draw(im)
for yy in range(1920):
    d.line([(0,yy),(1080,yy)],fill=(10+int(8*yy/1920),14+int(8*yy/1920),30+int(20*yy/1920)))
d.rectangle([0,0,1080,10],fill=Y)
d.text((540,150),"Anthropic 541頁論文",font=F(52),fill=CY,anchor="ma")
d.text((540,250),"2^1000",font=F(190),fill=Y,anchor="ma")
d.text((540,500),"次運算還不夠？",font=F(84),fill=W,anchor="ma")
d.rounded_rectangle([90,660,990,790],24,fill=(16,90,55),outline=G,width=5)
d.text((540,695),"這是格密碼的帳，不是比特幣的",font=F(46),fill=W,anchor="ma")
d.text((540,850),"但有一個洞沒補…",font=F(54),fill=R,anchor="ma")
d.rounded_rectangle([240,1420,840,1540],20,outline=Y,width=4)
d.text((540,1452),"完整分享 → 主片",font=F(54),fill=Y,anchor="ma")
im.save("shorts_card.png")
head="[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\nStyle: Sub,Noto Sans CJK TC,54,&H0000D7FF,&H00FFFFFF,&H00000000,&HA0000000,-1,0,0,0,100,100,0,0,1,5,1,2,50,50,120,1\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
ev="".join(f"Dialogue: 0,{ass_time(a)},{ass_time(b)},Sub,,0,0,0,,{tx}\n" for a,b,_,tx in sub_lines(SHORTS_TEXT,stotal,"Sub"))
open("shorts.ass","w").write(head+ev)
run(["ffmpeg","-y","-v","error","-loop","1","-i","shorts_card.png","-stream_loop","-1","-i",f"{HOSTDIR}/ether-meow-explain-v1.mp4","-i","shorts.mp3",
     "-filter_complex","[1:v]crop=520:520:320:90,scale=480:480[h];[0:v][h]overlay=300:920,ass=shorts.ass[v]",
     "-map","[v]","-map","2:a","-c:v","libx264","-preset","veryfast","-r","30","-c:a","aac","-ar","48000","-ac","2","-t",str(stotal),"shorts-azure.mp4"])
print("SHORTS",round(stotal,1),"chars",len(SHORTS_TEXT))
json.dump({"azure_chars_synthesized":AZURE_CHARS,"voice":"zh-TW-HsiaoChenNeural","long_duration":round(dur("long-azure.mp4"),1),"shorts_duration":round(stotal,1)},open("azure_usage.json","w"))
# evidence frames: one per scene at 85% + shorts frame
os.makedirs("evidence",exist_ok=True)
for m in meta:
    run(["ffmpeg","-y","-v","error","-ss",str(m["start"]+m["dur"]*0.85),"-i","long-azure.mp4","-frames:v","1","-vf","scale=320:180",f"evidence/{m['id']}.jpg"])
run(["ffmpeg","-y","-v","error","-ss",str(stotal*0.6),"-i","shorts-azure.mp4","-frames:v","1","-vf","scale=270:480","evidence/shorts.jpg"])
print("AZURE_CHARS",AZURE_CHARS)
