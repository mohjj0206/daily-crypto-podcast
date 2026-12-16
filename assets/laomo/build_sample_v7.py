#!/usr/bin/env python3
"""
老莫 v7 產生器（程式化拼裝，GitHub Actions 可跑，製片不即時生成）
Mo 2026-12-16 14:59/15:00 五點修正：
1. 變聲器聲音：rubberband 音高 0.86 + 共振峰跟隨偏移 + EQ/壓縮/輕微房間殘響，
   像真人不想露臉也不想暴露聲音而用變聲器；參數 VOICE_CHAIN 定版可調。
2. 邊講邊想：逐句合成，句間插入思考停頓（0.35–0.9s，重點前較長），
   適量口語填充（嗯/這個嘛/怎麼說），停頓時切思考/點頭/點手機片段。
3. 素材庫拼裝：clips/ 預製片段切分手勢庫 GESTURES（10 種），衣服輪替，
   螢幕卡程式繪製透視貼合，單層字幕。GitHub 只執行本程式。
4. 擬真細節：螢幕斜向反光、輕微暗角、底噪房間聲（-48dB 粉紅噪聲）、
   螢幕卡滑入、字幕安全區。
用法：python3 build_sample_v6.py [--out out.mp4] [--audio-only]
旁白原始句檔 audio/sent-*.mp3 預製入庫；缺檔時才用 gTTS 合成（需網路）。
"""
import argparse, json, math, os, subprocess, sys, textwrap
import numpy as np
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter

BASE = Path(__file__).parent
W, H, FPS = 1920, 1080, 20
SW, SH = 1200, 700
NAVY = (13, 27, 56); CARD = (22, 42, 82); WHITE = (240, 244, 250)
MUTED = (160, 178, 205); RED = (255, 99, 99); GREEN = (94, 234, 160)
AMBER = (255, 196, 86); CYAN = (96, 200, 255)
SCREEN_QUAD = [(1087, 186), (1870, 58), (1862, 812), (1091, 738)]

# 變聲器定版參數（ffmpeg filter chain，GitHub runner 內建 ffmpeg 可跑）
VOICE_CHAIN = (
    "atempo=1.32,"
    "rubberband=pitch=0.74:formant=shifted,"
    "equalizer=f=160:width_type=o:width=1:g=5,"
    "equalizer=f=6000:width_type=o:width=1:g=-5,"
    "acompressor=threshold=-18dB:ratio=3:attack=8:release=160,"
    "aecho=0.82:0.55:38:0.10,"
    "aresample=48000"
)
ROOM_TONE_DB = -48  # 房間底噪

# 衣服規則（Mo 2026-12-16 定版）：同一天同一集只穿一套，集間輪替。
# OUTFIT 由日期 seed 決定；本集 grey，整集所有片段必須同套，程式 assert 把關。
OUTFIT = "grey"
# 手勢庫：(片段, 起秒, 訖秒, 衣服)；同一人物同一白牆、一般椅子無靠頭
# （椅背黑塊由 clean_chair 程式修補，片段間一致）、逐段驗收無多手。
GESTURES = {
    "explain_left":  ("explain-grey", 0.3, 4.8, "grey"),    # 左手比劃解說
    "open_hands":    ("explain-grey", 5.2, 9.8, "grey"),    # 雙手攤開
    "tap_phone":     ("tap-grey", 0.5, 5.5, "grey"),        # 低頭點手機
    "point_screen":  ("tap-grey", 7.4, 9.9, "grey"),        # 轉向指螢幕
    "nod":           ("nod-grey", 0.3, 4.8, "grey"),        # 點頭
    "palm_up":       ("nod-grey", 5.2, 7.8, "grey"),        # 掌心向上說明
    "settle":        ("nod-grey", 8.0, 9.9, "grey"),        # 雙手交疊收束
    "think_down":    ("nod-grey", 1.8, 4.6, "grey"),        # 低頭思考（慢速播放）
}
assert all(v[3] == OUTFIT for v in GESTURES.values()), "同集衣服必須同一套"
# 圖層順序（Mo 2026-12-16 定版，寫死）：白牆背景 → 電視螢幕內容 →
# 人物（含手，前層蓋住電視）→ 字幕。手擋電視時人物像素蓋回，邊緣羽化。
LAYER_ORDER = ["wall", "screen", "person", "subtitle"]

# 每幕：(標題, 螢幕行, 圖示, 高亮行, [(句子, 句後停頓秒, 手勢), ...])
# 停頓規則：一般句 0.35–0.5s；重點/結論前 0.7–0.9s；填充詞適量不油。
SCENES = [
 ("今天看三圈數據", [("原則：不聽喊話，看資金做了什麼", WHITE),
   ("只判方向，不給點位", CYAN), ("什麼情況會改變看法，先講明", CYAN)], "rings", 0, [
   ("我是老莫。", 0.5, "explain_left"),
   ("不聽喊話，看資金做了什麼。", 0.45, "open_hands"),
   ("比特幣跌破四萬五，市場一面倒喊熊市沒結束。", 0.7, "explain_left"),
   ("嗯，先別急。急著賣的人，通常賣在最便宜的地方。", 0.5, "nod"),
   ("我們把三圈數據，攤開來看。", 0.4, "point_screen")]),
 ("① 幣圈內圈 12/16", [("BTC 約 $44,851　月跌約三成", WHITE),
   ("恐懼貪婪指數 5 分（極端恐懼 33 天）", RED),
   ("ETF 連 3 日淨流出約 5.3 億美元", RED),
   ("單日爆倉約 7.2 億，多單占大宗", WHITE)], "gauge", 1, [
   ("第一圈，幣圈內圈。", 0.45, "tap_phone"),
   ("比特幣約四萬四千八百美元，月跌約三成。", 0.4, "explain_left"),
   ("恐懼指數只有五分，極端恐懼三十三天。", 0.65, "open_hands"),
   ("ETF連三日流出五點三億，單日爆倉七點二億。", 0.5, "explain_left"),
   ("ETF在流出，散戶在流汗。先看清楚，再說。", 0.45, "nod")]),
 ("② 傳統市場 12/15 收盤", [("標普 500　6,893（-1.3%）", WHITE),
   ("VIX 恐慌指數　25.4，避險升溫", RED),
   ("美債 10 年殖利率　4.84%", WHITE),
   ("美元走強、黃金上漲 → 全市場避險", CYAN)], "bars", 3, [
   ("第二圈，傳統市場。", 0.45, "tap_phone"),
   ("標普跌到六千八百九十三，VIX二十五點四。", 0.4, "explain_left"),
   ("美債殖利率四點八四趴，美元、黃金齊漲，找金靠山。", 0.55, "open_hands"),
   ("翻譯成人話：全市場避險，不只幣圈跌。", 0.45, "palm_up")]),
 ("③ 宏觀", [("核心 PPI +0.4%，高於預期", RED),
   ("聯準會官員放話：可能再緊縮", WHITE),
   ("本週：歐、英、日央行連環決策", WHITE),
   ("主流解讀：還會再跌 → 我只同意一半", AMBER)], "half", 3, [
   ("第三圈，宏觀。", 0.45, "tap_phone"),
   ("核心PPI月增零點四趴，高於預期。", 0.45, "explain_left"),
   ("通膨這東西，膨起來容易，消下去難。", 0.55, "nod"),
   ("聯準會放話再緊縮，歐英日央行連環決策。", 0.6, "explain_left"),
   ("主流解讀說還會再跌。這句話，我只同意一半。", 0.7, "open_hands")]),
 ("背離一：幣在離開交易所", [("交易所儲備 30 天 -9%，連續淨流出", GREEN),
   ("真撤退 → 幣送進交易所賣（現在相反）", WHITE),
   ("賠錢賣的：多是短期持有者割肉", WHITE),
   ("長期持有者賣壓：幾乎沒增加", GREEN),
   ("→ 籌碼弱手換強手，不是資金出逃", CYAN)], "flow", 0, [
   ("背離一，幣在離開交易所。", 0.55, "point_screen"),
   ("交易所儲備三十天降九趴，幣去冷錢包冷靜了。", 0.5, "explain_left"),
   ("這個嘛，真撤退會把幣送進交易所賣。現在恰恰相反。", 0.65, "think_down"),
   ("賣的是短期持有者，長期持有者沒多賣。", 0.5, "palm_up"),
   ("這是籌碼換手，不是資金出逃。", 0.55, "nod")]),
 ("背離二：場外資金沒撤", [("穩定幣市值 30 天 -56 億美元", RED),
   ("但最近 7 天：回升 +0.46%", GREEN),
   ("全市場平均成本約 $50,700", WHITE),
   ("現價在成本下方約 13%", WHITE),
   ("→ 底部區磨底，不是崩盤中段", CYAN)], "water", 1, [
   ("背離二，穩定幣水位止跌。", 0.55, "tap_phone"),
   ("三十天少五十六億，但近七天回升，穩住陣腳。", 0.5, "explain_left"),
   ("有人把錢停在場邊，等。", 0.7, "palm_up"),
   ("平均成本五萬零七百，現價低一成三。", 0.5, "explain_left"),
   ("這種位置，多半是底部區磨底，不是崩盤中段。", 0.55, "palm_up")]),
 ("我的看法", [("短線偏空：同意", WHITE),
   ("一到兩週：橫盤磨底、跌勢趨緩", GREEN),
   ("再探一次低點：機率存在", WHITE),
   ("一路向下：機率較低（信心中等）", CYAN)], "trend", 1, [
   ("所以我的看法是這樣。", 0.8, "think_down"),
   ("短線偏空同意；一到兩週，橫盤磨底、跌勢趨緩。", 0.55, "explain_left"),
   ("市場從跌跌不休，變成跌跌休息。", 0.55, "palm_up"),
   ("再探低點有可能，一路向下機率較低。", 0.5, "explain_left"),
   ("這只是我的觀察，不是買賣建議。", 0.5, "palm_up")]),
 ("什麼情況，我會改變看法", [("1. 交易所儲備連續增加", RED),
   ("2. 穩定幣水位再創新低", RED),
   ("3. 長期持有者大額賣出", RED),
   ("看到這些 → 我的看法跟著調整", AMBER),
   ("長期看好是信仰，短期照數據說話", WHITE)], "check", 3, [
   ("什麼情況我會改變看法，也先講明。", 0.6, "explain_left"),
   ("儲備連續增加、穩定幣創新低、長期持有者大賣。", 0.55, "explain_left"),
   ("看到這些，我的看法就會跟著調整。", 0.6, "palm_up"),
   ("長期是信仰，短期照數據。混為一談，就變混帳。", 0.7, "open_hands"),
   ("好，今天就看到這裡。", 0.55, "settle"),
   ("我是老莫，我們下次見。", 0.9, "nod")]),
]
# 交接定版（Mo 2026-12-16 15:50）：穿插進日報時老莫段落不是片尾，
# 禁止「下次見」，改交棒句貓狗接回收束；下次見只准真正片尾。
# LAOMO_INSERT=1 時結尾換交棒句（需重新合成該句音檔，勿用舊句檔）。
if os.environ.get("LAOMO_INSERT") == "1":
    _last = SCENES[-1]
    SCENES[-1] = (_last[0], _last[1], _last[2], _last[3],
                  _last[4][:-2] + [
                      ("好，我的看法就到這。", 0.55, "settle"),
                      ("交回給你們，結尾你們來。", 0.9, "nod")])

def find_font(bold=True):
    cands = ["/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc" if bold
             else "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
             "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
             "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
    for c in cands:
        if Path(c).exists():
            return c
    raise FileNotFoundError("no CJK font; install fonts-noto-cjk")

def font(sz, bold=True):
    return ImageFont.truetype(find_font(bold), sz)

def screen_card(title, lines, kind, hi, reveal=1.0):
    img = Image.new("RGB", (SW, SH), NAVY)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, SW, 96], fill=(9, 18, 40))
    d.text((48, 24), title, font=font(46), fill=WHITE)
    d.text((SW - 300, 34), "幣圈報報整理", font=font(26, False), fill=MUTED)
    y, n = 150, len(lines)
    for i, (text, color) in enumerate(lines):
        p = min(1.0, max(0.0, reveal * n - i))
        if p > 0:
            x = 48 + int((1 - p) * 60)
            if i == hi:
                d.rounded_rectangle([36, y - 10, SW - 36, y + 72], 14, fill=CARD)
                d.rectangle([36, y - 10, 46, y + 72], fill=AMBER)
            d.text((x + 16, y), text, font=font(40), fill=color)
        y += 92
    gy = SH - 92
    if kind == "gauge":
        d.arc([60, gy - 40, 220, gy + 90], 180, 360, fill=RED, width=14)
        d.line([140, gy + 25, 86, gy - 18], fill=WHITE, width=8)
        d.text((250, gy - 6), "恐懼 5 / 100", font=font(34), fill=RED)
    elif kind == "flow":
        d.text((60, gy - 6), "交易所", font=font(34), fill=MUTED)
        d.line([230, gy + 16, 420, gy + 16], fill=GREEN, width=10)
        d.polygon([(420, gy + 2), (420, gy + 30), (452, gy + 16)], fill=GREEN)
        d.text((480, gy - 6), "冷錢包（囤幣）", font=font(34), fill=GREEN)
    elif kind == "trend":
        d.line([(60, gy + 40), (200, gy + 10), (340, gy + 34), (480, gy + 22), (620, gy + 26)],
               fill=GREEN, width=8, joint="curve")
        d.text((660, gy - 6), "磨底 → 緩步修復", font=font(34), fill=GREEN)
    elif kind == "rings":
        for r, c in [(52, CYAN), (36, AMBER), (20, GREEN)]:
            d.ellipse([140 - r, gy + 20 - r, 140 + r, gy + 20 + r], outline=c, width=7)
        d.text((230, gy - 6), "內圈 · 中圈 · 外圈", font=font(34), fill=MUTED)
    elif kind == "water":
        d.rectangle([60, gy - 30, 110, gy + 50], outline=MUTED, width=5)
        d.rectangle([64, gy + 8, 106, gy + 46], fill=CYAN)
        d.text((140, gy - 6), "穩定幣水位止跌回升", font=font(34), fill=CYAN)
    elif kind == "half":
        d.pieslice([60, gy - 44, 190, gy + 86], 90, 270, fill=AMBER)
        d.text((230, gy - 6), "主流解讀：只同意一半", font=font(34), fill=AMBER)
    elif kind == "bars":
        for i, h in enumerate([46, 70, 34]):
            d.rectangle([60 + i * 70, gy + 50 - h, 104 + i * 70, gy + 50],
                        fill=[RED, RED, AMBER][i])
        d.text((300, gy - 6), "股跌 · 恐慌升 · 殖利率高", font=font(34), fill=MUTED)
    elif kind == "check":
        d.text((60, gy - 14), "✓ 條件先講明，看到就調整", font=font(36), fill=AMBER)
    # 螢幕斜向反光（擬真細節，低透明度）
    glare = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    ImageDraw.Draw(glare).polygon([(SW*0.55, 0), (SW*0.85, 0), (SW*0.45, SH), (SW*0.2, SH)],
                                  fill=(255, 255, 255, 14))
    img.paste(Image.alpha_composite(img.convert("RGBA"), glare).convert("RGB"), (0, 0))
    return img

def find_coeffs(target, source):
    import numpy as np
    m = []
    for p1, p2 in zip(source, target):
        m.append([p1[0], p1[1], 1, 0, 0, 0, -p2[0]*p1[0], -p2[0]*p1[1]])
        m.append([0, 0, 0, p1[0], p1[1], 1, -p2[1]*p1[0], -p2[1]*p1[1]])
    return np.linalg.solve(np.array(m, float), np.array(target, float).reshape(8))

COEFFS = find_coeffs([(0, 0), (SW, 0), (SW, SH), (0, SH)], SCREEN_QUAD)
SCREEN_MASK = Image.new("L", (W, H), 0)
ImageDraw.Draw(SCREEN_MASK).polygon(SCREEN_QUAD, fill=255)

def subtitle_layer(text):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    lines = textwrap.wrap(text, width=36)[:2]
    f = font(42)
    widths = [d.textlength(l, font=f) for l in lines]
    bw, bh = max(widths) + 56, len(lines) * 56 + 26
    x0, y0 = (W - bw) // 2, H - bh - 26
    d.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], 16, fill=(0, 0, 0, 185))
    for i, l in enumerate(lines):
        d.text(((W - widths[i]) / 2, y0 + 14 + i * 56), l, font=f, fill=(255, 255, 255, 255))
    return img

def vignette_layer():
    v = Image.new("L", (W // 4, H // 4), 0)
    d = ImageDraw.Draw(v)
    for i in range(60):
        a = int(46 * (i / 60) ** 2)
        d.rectangle([i, i, W // 4 - i, H // 4 - i], outline=a)
    v = v.resize((W, H)).filter(ImageFilter.GaussianBlur(60))
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    out.putalpha(v)
    return out
VIGNETTE = vignette_layer()

def run(cmd):
    subprocess.run(cmd, check=True, capture_output=True, text=True)

def dur_of(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    return float(r.stdout.strip())

def build_audio():
    """逐句：預製句檔 → 變聲器 → 插入思考停頓 → 房間底噪 → loudnorm。
    回傳 (narration.wav, 每幕句子時間軸 [(start,end,text,gesture,pause_after)])"""
    adir = BASE / "audio"; adir.mkdir(exist_ok=True)
    parts, timeline, t, idx = [], [], 0.0, 0
    for si, scene in enumerate(SCENES):
        scene_tl = []
        for text, pause, gesture in scene[4]:
            raw = adir / f"sent-{idx:02d}.mp3"
            if not raw.exists():
                from gtts import gTTS
                gTTS(text, lang="zh-TW").save(str(raw))
            wav = adir / f"sent-{idx:02d}-vc.wav"
            run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-af", VOICE_CHAIN, str(wav)])
            d = dur_of(wav)
            scene_tl.append((t, t + d, text, gesture, pause))
            parts.append((wav, pause)); t += d + pause; idx += 1
        timeline.append(scene_tl)
    # 串接：句 + 停頓靜音
    inputs, filt = [], []
    for i, (wav, pause) in enumerate(parts):
        inputs += ["-i", str(wav)]
        filt.append(f"[{i}:a]apad=pad_dur={pause}[a{i}]")
    filt.append("".join(f"[a{i}]" for i in range(len(parts))) +
                f"concat=n={len(parts)}:v=0:a=1[voice]")
    total = t
    filt.append(f"anoisesrc=color=pink:duration={total:.2f}:amplitude=0.5,"
                f"volume={ROOM_TONE_DB}dB,aresample=48000[room]")
    filt.append("[voice][room]amix=inputs=2:duration=first:normalize=0,"
                "loudnorm=I=-14:TP=-1.5[out]")
    out = BASE / "narration-v7.wav"
    run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(filt),
         "-map", "[out]", str(out)])
    (BASE / "timing-v7.json").write_text(json.dumps(
        {"total": total, "scenes": timeline}, ensure_ascii=False, indent=1))
    print("audio total", round(total, 1), "sentences", idx)
    return out, timeline, total

def gesture_segments(timeline):
    """依句子時間軸排片段：說話用該句手勢，停頓用思考/點頭/點手機。
    回傳 [(scene_idx, gesture, start_t, dur, subtitle)]"""
    segs = []
    for si, scene_tl in enumerate(timeline):
        for j, (a, b, text, gesture, pause) in enumerate(scene_tl):
            segs.append((si, gesture, a, b - a, text))
            if pause > 0.05:
                pg = "think_down" if pause >= 0.65 else ("nod" if j % 2 else "tap_phone")
                if GESTURES[gesture][3] == "hoodie" and pg != "think_down":
                    pg = "palm_up"
                segs.append((si, pg, b, pause, text))
    return segs


def clean_chair(frame_rgb):
    """椅子無靠頭修補：片段間椅背黑塊不一致，程式把人物後方深色椅背
    區塊以牆面色擴散填補（原生 1216x672 座標），干擾越少越好。
    排除頭部橢圓與頸部帶，避免吃掉眼睛/頸影。"""
    a = np.asarray(frame_rgb).astype(np.float32)
    crop = a[80:475, 180:580].copy(); h, w, _ = crop.shape
    yy, xx = np.mgrid[80:475, 180:580]
    dark = crop.max(2) < 55
    head = ((xx-340)/205)**2 + ((yy-235)/205)**2 < 1
    neck = (yy > 290) & (yy < 450) & (xx > 220) & (xx < 520)
    mask = dark & ((xx < 272) & (yy < 365)) & ~head & ~neck
    if mask.any():
        crop[mask] = np.array([150, 140, 130], np.float32)
        for _ in range(60):
            avg = (np.roll(crop,1,0)+np.roll(crop,-1,0)+np.roll(crop,1,1)+np.roll(crop,-1,1))/4
            crop[mask] = avg[mask]
        a[80:475, 180:580] = crop
    return Image.fromarray(a.astype(np.uint8))

_SCREEN_BBOX = (1050, 40, 1900, 830)  # 螢幕區 bbox，只在此範圍算圖層
def person_over_screen(frame, original):
    """圖層：人物（含手）在電視前層。螢幕卡畫完後，把原片段中進入
    螢幕區的人物像素（非深藍電視面、非黑框）蓋回卡上，邊緣羽化 2px，
    電視內容不糊、不出現奇怪東西。"""
    x0, y0, x1, y1 = _SCREEN_BBOX
    o = np.asarray(original.crop(_SCREEN_BBOX)).astype(np.int16)
    tv = ((o[:,:,2] > o[:,:,0] + 12) & (o.max(2) < 95)) | (o.max(2) < 42)
    fg = np.asarray(SCREEN_MASK.crop(_SCREEN_BBOX)) > 0
    m = Image.fromarray(((fg & ~tv) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(2))
    frame.paste(original.crop(_SCREEN_BBOX), (x0, y0), m)
    return frame

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(BASE / "analyst-sample-v7-2026-12-16-r1.mp4"))
    ap.add_argument("--audio-only", action="store_true")
    args = ap.parse_args()
    narration, timeline, total = build_audio()
    if args.audio_only:
        return
    segs = gesture_segments(timeline)
    scene_bounds = [(tl[0][0], tl[-1][1] + tl[-1][4]) for tl in timeline]
    enc = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", str(narration),
         "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-crf", "19",
         "-c:a", "aac", "-b:a", "160k", "-shortest", args.out], stdin=subprocess.PIPE)
    card_cache, sub_cache = {}, {}
    def warped_card(si, slide_q, reveal_q):
        key = (si, slide_q, reveal_q)
        if key not in card_cache:
            title, lines, kind, hi, _ = SCENES[si]
            card = screen_card(title, lines, kind, hi, reveal_q)
            if slide_q < 1.0:
                off = int((1 - slide_q) * SW * 0.9)
                shifted = Image.new("RGB", (SW, SH), NAVY)
                shifted.paste(card, (off, 0)); card = shifted
            card_cache[key] = card.transform((W, H), Image.PERSPECTIVE, COEFFS, Image.BICUBIC)
            if len(card_cache) > 40:
                card_cache.pop(next(iter(card_cache)))
        return card_cache[key]
    frame_bytes = 1216 * 672 * 3
    clip_pos = {}
    for si, gesture, start_t, dur, text in segs:
        clip, cs, ce, _outfit = GESTURES[gesture]
        span = ce - cs
        pos = clip_pos.get(gesture, cs)
        if pos + dur > ce:
            pos = cs
        clip_pos[gesture] = pos + dur
        speed = 0.75 if gesture == "think_down" else 1.0
        vf = f"fps={FPS},scale=1216:672" + (f",setpts=PTS/{speed}" if speed != 1 else "")
        dec = subprocess.Popen(
            ["ffmpeg", "-v", "error", "-ss", str(pos), "-t", str(dur * speed + 0.2),
             "-i", str(BASE / "clips" / f"{clip}.mp4"), "-vf", vf,
             "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
        sa, sb = scene_bounds[si]
        nframes = int(round(dur * FPS))
        last = None
        for k in range(nframes):
            raw = dec.stdout.read(frame_bytes)
            if len(raw) >= frame_bytes:
                last = raw
            if last is None:
                break
            local = (start_t + k / FPS) - sa
            slide = min(1.0, max(0.0, (local - 1.1) / 0.6))
            slide = slide * slide * (3 - 2 * slide)
            reveal = min(1.0, 0.25 + local / max((sb - sa) * 0.55, 1))
            native = clean_chair(Image.frombytes("RGB", (1216, 672), last))
            original = native.resize((W, H), Image.BILINEAR)
            frame = original.copy()
            _card = warped_card(si, round(slide * 10) / 10, round(reveal * 8) / 8)
            frame.paste(_card.crop(_SCREEN_BBOX), _SCREEN_BBOX[:2],
                        SCREEN_MASK.crop(_SCREEN_BBOX))
            frame = person_over_screen(frame, original).convert("RGBA")
            frame.alpha_composite(VIGNETTE)
            if text not in sub_cache:
                sub_cache[text] = subtitle_layer(text)
            frame.alpha_composite(sub_cache[text])
            t_now = start_t + k / FPS
            if t_now > total - 1.4:  # 結尾淡出銜接貓狗結尾
                f = max(0.0, (total - t_now) / 1.4)
                frame = Image.blend(Image.new("RGBA", (W, H), (0,0,0,255)), frame, f)
            enc.stdin.write(frame.convert("RGB").tobytes())
        dec.kill(); dec.wait()
        print("seg", si, gesture, round(dur, 2), flush=True)
    enc.stdin.close(); enc.wait()
    print("done", args.out)

if __name__ == "__main__":
    main()
