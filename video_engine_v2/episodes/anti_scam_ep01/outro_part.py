# ---------- outro (native 16:9) ----------
def render_outro(outp, dur):
    W, H = 1920, 1080
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    # darken lower band for text, keep hosts visible
    for y in range(560, H):
        a = int(215 * min(1.0, (y - 560) / 260))
        d.line([(0, y), (W, y)], fill=(5, 11, 22, a))
    d.rectangle([24, 24, W - 25, H - 25], outline=(251, 191, 36, 255), width=6)
    f = font(64)
    t1 = "收到詐騙不用慌張，先停下來辨別真偽"
    d.text(((W - text_w(d, t1, f)) / 2, 640), t1, font=f, fill=(255, 255, 255, 255), stroke_width=3, stroke_fill=(0, 0, 0, 220))
    f2 = font(46)
    t2 = "訂閱幣圈報報｜防詐騙宣導　分享給家人，一起防詐"
    d.text(((W - text_w(d, t2, f2)) / 2, 740), t2, font=f2, fill=(250, 204, 21, 255), stroke_width=3, stroke_fill=(0, 0, 0, 220))
    f3 = font(38)
    t3 = "有疑問撥 165 反詐騙諮詢專線"
    d.text(((W - text_w(d, t3, f3)) / 2, 820), t3, font=f3, fill=(186, 230, 253, 255), stroke_width=2, stroke_fill=(0, 0, 0, 220))
    ovp = WORK / "outro_ov.png"
    ov.save(ovp)
    # Seamless ping-pong of duo_wave (both hosts waving goodbye warmly — no random clip cycling)
    track = WORK / "outro_host.mp4"
    render_host_track("duo_wave", track, dur)
    run(["ffmpeg", "-y", "-v", "error", "-i", str(track), "-loop", "1", "-i", str(ovp), "-filter_complex",
         f"[0:v]setsar=1[b];[1:v]format=rgba[ov];[b][ov]overlay=0:0:shortest=1,fade=t=in:st=0:d=0.6,fade=t=out:st={dur-1.2:.2f}:d=1.2,format=yuv420p[v]",
         "-map", "[v]", "-t", f"{dur:.3f}", "-r", str(FPS), "-fps_mode", "cfr", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", str(outp)])
    return outp
