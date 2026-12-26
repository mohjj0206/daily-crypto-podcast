"""Generic visuals for Beginner EP08 (CoolWallet setup & recovery backup), adapted from EP04 skeleton.
Deep-navy cards, orange accent, subtitle zone y>880 reserved.
All numbers come from beat fields (verified script), never hardcoded here
except layout. UI images are CoolWallet official product/help-center example images plus one Mo real screenshot with balance masked; no address/QR/seed shown.
"""
from __future__ import annotations
import math
from functools import lru_cache
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps
from .series_studio_renderers import draw_fitted_text_box

W,H=1920,1080
BG=(12,16,26); CARD=(22,30,48); ORANGE=(242,153,74); YELLOW=(250,204,21)
CYAN=(56,189,248); GREEN=(74,222,128); RED=(248,80,80); WHITE=(245,247,250)
MUTED=(170,180,200); DARK=(10,14,26)

@lru_cache(maxsize=64)
def _font(path,size): return ImageFont.truetype(path,size)
def _ease(x): x=max(0.0,min(1.0,x)); return 1-(1-x)**3
def _bg(kicker="比特幣新手10堂課 · 第 8 堂"):
    img=Image.new("RGB",(W,H),BG); d=ImageDraw.Draw(img,"RGBA")
    for i in range(0,W,160): d.line([(i,0),(i-300,H)],fill=(255,255,255,10),width=2)
    return img,d
def _pill(d,x,y,text,font,fill,fg=DARK):
    bb=d.textbbox((0,0),text,font=font); w=bb[2]-bb[0]+44; h=54
    d.rounded_rectangle([x,y,x+w,y+h],27,fill=fill)
    d.text((x+22,y+8),text,font=font,fill=fg); return w
def _header(d,font_path,title,subtitle=None,badge="2026 實戰教學"):
    _pill(d,64,44,"比特幣新手10堂課 · 第 8 堂",_font(font_path,30),ORANGE)
    _pill(d,W-330,44,badge,_font(font_path,30),YELLOW)
    d.text((64,128),title,font=_font(font_path,64),fill=WHITE)
    if subtitle: d.text((64,212),subtitle,font=_font(font_path,36),fill=MUTED)
def _wrap(d,text,font,max_w):
    lines=[];cur=""
    for ch in text:
        if d.textlength(cur+ch,font=font)<=max_w or not cur: cur+=ch
        else: lines.append(cur);cur=ch
    if cur: lines.append(cur)
    return lines
def _check(d,cx,cy,r,color=GREEN):
    d.ellipse([cx-r,cy-r,cx+r,cy+r],outline=color,width=6)
    d.line([(cx-r*0.45,cy),(cx-r*0.1,cy+r*0.4),(cx+r*0.5,cy-r*0.4)],fill=color,width=7,joint="curve")

def render_chapter_divider(ch_num,title,subtitle,progress,t,dur,font_path):
    img,d=_bg(); p=_ease(t/0.75)
    _pill(d,64,44,"比特幣新手10堂課 · 第 8 堂",_font(font_path,30),ORANGE)
    d.rounded_rectangle([64,180,64+int(1792*p),196],8,fill=(50,60,84))
    d.rounded_rectangle([64,180,64+int(1792*progress*p),196],8,fill=ORANGE)
    d.text((W//2,330),ch_num,font=_font(font_path,150),fill=ORANGE,anchor="mm")
    d.text((W//2,520),title,font=_font(font_path,84),fill=WHITE,anchor="mm")
    if subtitle: d.text((W//2,640),subtitle,font=_font(font_path,42),fill=MUTED,anchor="mm")
    d.text((W//2,790),"CoolWallet 冷錢包設定",font=_font(font_path,36),fill=CYAN,anchor="mm")
    return np.asarray(img)

def render_info_card(beat,t,dur,font_path):
    img,d=_bg(); variant=beat.get("variant","rows")
    _header(d,font_path,beat.get("title") or beat["display_sub"],beat.get("subtitle"))
    rows=beat.get("rows") or []
    if variant=="flow":
        n=len(rows); bw=min(380,(W-160-40*(n-1))//max(n,1))
        for i,r in enumerate(rows):
            p=_ease((t-0.25*i)/0.5); x=80+i*(bw+40); y=430-int(30*(1-p))
            d.rounded_rectangle([x,y,x+bw,y+240],24,fill=CARD,outline=(ORANGE,CYAN,YELLOW,GREEN)[i%4],width=5)
            for j,ln in enumerate(_wrap(d,r,_font(font_path,36),bw-32)):
                d.text((x+bw//2,y+80+j*52),ln,font=_font(font_path,36),fill=WHITE,anchor="mm")
            if i<n-1: d.text((x+bw+20,y+120),"›",font=_font(font_path,64),fill=YELLOW,anchor="mm")

    elif variant=="compare":
        cols=beat.get("cols") or []
        for ci,col in enumerate(cols[:2]):
            x=90+ci*905; accent=(GREEN if ci==0 else CYAN)
            d.rounded_rectangle([x,310,x+845,850],26,fill=CARD,outline=accent,width=6)
            d.text((x+422,385),col.get("head",""),font=_font(font_path,58),fill=accent,anchor="mm")
            for j,ln in enumerate(col.get("lines",[])[:4]):
                p=_ease((t-0.3*j-0.2*ci)/0.5); yy=500+j*92
                d.ellipse([x+44,yy-16,x+76,yy+16],fill=accent)
                d.text((x+100+int(24*(1-p)),yy),ln,font=_font(font_path,40),fill=WHITE,anchor="lm")
    elif variant=="bignumber":
        p=_ease(t/0.6)
        d.rounded_rectangle([330,320,1590,660],32,fill=CARD,outline=YELLOW,width=6)
        d.text((W//2,425),beat.get("big_label","重點數字"),font=_font(font_path,42),fill=MUTED,anchor="mm")
        d.text((W//2,555),beat.get("code",""),font=_font(font_path,int(90+40*p)),fill=YELLOW,anchor="mm")
        for j,r in enumerate(rows[:2]):
            d.text((W//2,740+j*64),r,font=_font(font_path,40),fill=WHITE,anchor="mm")
    elif variant=="invite":
        p=_ease(t/0.6); code=beat.get("code","")
        d.rounded_rectangle([360,340,1560,640],32,fill=CARD,outline=YELLOW,width=6)
        d.text((W//2,420),"重點數字",font=_font(font_path,40),fill=MUTED,anchor="mm")
        d.text((W//2,540),code,font=_font(font_path,130),fill=YELLOW,anchor="mm")
        d.text((W//2,730),"以你當下頁面顯示為準",font=_font(font_path,38),fill=WHITE,anchor="mm")
    else:
        danger=variant=="danger"
        for i,r in enumerate(rows[:4]):
            p=_ease((t-0.3*i)/0.5); y=320+i*138; x=120-int(60*(1-p))
            col=RED if danger else (ORANGE,CYAN,YELLOW,GREEN)[i%4]
            d.rounded_rectangle([x,y,W-120,y+112],20,fill=CARD,outline=col,width=4)
            d.ellipse([x+34,y+32,x+82,y+80],fill=col)
            d.text((x+58,y+56),str(i+1),font=_font(font_path,36),fill=DARK,anchor="mm")
            lines=_wrap(d,r,_font(font_path,44),W-480)
            for j,ln in enumerate(lines[:2]):
                d.text((x+120,y+56+(j-(len(lines[:2])-1)/2)*54),ln,font=_font(font_path,44),fill=WHITE,anchor="lm")
    return np.asarray(img)

@lru_cache(maxsize=32)
def _load(path): return Image.open(path).convert("RGB")

def render_ui_callout(beat,img_path,t,dur,font_path):
    img,d=_bg()
    src=_load(img_path); tall=src.height>src.width*1.6; portrait=(src.width/max(src.height,1))<1.7
    if portrait:
        # Phone screenshots: use full-height left column so UI text stays
        # readable; title/points move to the right panel.
        tx=520 if tall else 960
        _pill(d,tx,44,"比特幣新手10堂課 · 第 8 堂",_font(font_path,30),ORANGE)
        _pill(d,W-330,44,"2026 實戰教學",_font(font_path,30),YELLOW)
        _title=beat.get("title") or beat["display_sub"]
        _tlines=_wrap(d,_title,_font(font_path,50),W-tx-70)[:2]
        for _j,_ln in enumerate(_tlines):
            d.text((tx,118+_j*62),_ln,font=_font(font_path,50),fill=WHITE)
        d.text((tx,118+len(_tlines)*62+8),beat.get("source_label") or "CoolWallet 官方圖",font=_font(font_path,32),fill=MUTED)
        box=(56,110,480,905) if tall else (56,110,920,905)
    else:
        _header(d,font_path,beat.get("title") or beat["display_sub"],beat.get("source_label") or "CoolWallet 官方圖")
        box=(180,290,1740,780)
    fitted=ImageOps.contain(src,(box[2]-box[0],box[3]-box[1]))
    x=box[0]+(box[2]-box[0]-fitted.width)//2; y=box[1]+(box[3]-box[1]-fitted.height)//2
    img.paste(fitted,(x,y)); d=ImageDraw.Draw(img,"RGBA")
    d.rounded_rectangle([x-6,y-6,x+fitted.width+6,y+fitted.height+6],14,outline=CYAN,width=4)
    cb=beat.get("callout_box")
    if cb:
        pulse=0.75+0.25*math.sin(t*4)
        x1,y1=x+cb[0]*fitted.width,y+cb[1]*fitted.height
        x2,y2=x+cb[2]*fitted.width,y+cb[3]*fitted.height
        d.rounded_rectangle([x1,y1,x2,y2],12,outline=(250,60,60,int(255*pulse)),width=7)
    _pill(d,x+10,y+10,beat.get("badge") or "CoolWallet 官方圖",_font(font_path,28),GREEN)
    points=beat.get("points") or []
    if portrait:
        px=520 if tall else 960
        for i,pt in enumerate(points[:4]):
            p=_ease((t-0.3*i)/0.5); yy=320+i*138
            d.rounded_rectangle([px,yy,1864,yy+112],20,fill=CARD,outline=ORANGE,width=4)
            d.text((px+40,yy+56),str(i+1),font=_font(font_path,40),fill=YELLOW,anchor="mm")
            lines=_wrap(d,pt,_font(font_path,42),1864-px-160)[:2]
            for j,ln in enumerate(lines):
                d.text((px+100,yy+56+(j-0.5)*50 if len(lines)>1 else yy+56),ln,font=_font(font_path,42),fill=WHITE,anchor="lm")
    else:
        n=max(len(points[:3]),1); bw=(W-160-30*(n-1))//n
        for i,pt in enumerate(points[:3]):
            xx=80+i*(bw+30)
            d.rounded_rectangle([xx,790,xx+bw,862],16,fill=CARD,outline=ORANGE,width=3)
            draw_fitted_text_box(d,(xx+14,794,xx+bw-14,858),pt,font_path,fill=WHITE,start_size=28,min_size=16,max_lines=2)
    return np.asarray(img)

def render_laomo(beat,frame_np,t,dur,font_path):
    img,d=_bg(); _header(d,font_path,"老莫避雷","個人經驗分享 · 不是推薦")
    laomo=Image.fromarray(frame_np)
    fitted=ImageOps.fit(laomo,(820,560))
    img.paste(fitted,(64,300)); d=ImageDraw.Draw(img,"RGBA")
    d.rounded_rectangle([58,294,890,866],18,outline=YELLOW,width=5)
    bullets=beat.get("bullets") or []; active=beat.get("active_idx",0)
    for i,b in enumerate(bullets[:5]):
        y=300+i*114; on=i==active; done=i<active
        d.rounded_rectangle([940,y,1856,y+96],18,fill=(52,42,16) if on else CARD,outline=YELLOW if on else (70,80,105),width=5 if on else 3)
        if done: _check(d,990,y+48,22)
        else: d.text((990,y+48),str(i+1),font=_font(font_path,38),fill=YELLOW if on else MUTED,anchor="mm")
        draw_fitted_text_box(d,(1036,y+8,1842,y+88),b,font_path,fill=WHITE if on or done else MUTED,start_size=34,min_size=18,max_lines=2)
    return np.asarray(img)

def render_checklist(beat,t,dur,font_path):
    img,d=_bg(); _header(d,font_path,"實作四檢查點","逐項打勾，才算設定完成")
    items=beat.get("items") or []; active=beat.get("active_idx",0)
    for i,it in enumerate(items[:4]):
        y=320+i*138; on=i==active; done=i<active
        p=_ease(t/0.5) if on else 1.0
        d.rounded_rectangle([160,y,W-160,y+112],20,fill=(20,52,36) if on else CARD,outline=GREEN if on or done else (70,80,105),width=5 if on else 3)
        if done or (on and p>0.6): _check(d,240,y+56,30)
        else: d.ellipse([210,y+26,270,y+86],outline=MUTED,width=5)
        draw_fitted_text_box(d,(312,y+10,W-180,y+102),it,font_path,fill=WHITE if on or done else MUTED,start_size=40,min_size=20,max_lines=2)
    return np.asarray(img)
