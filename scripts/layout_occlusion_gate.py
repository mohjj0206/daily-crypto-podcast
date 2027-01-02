"""版面遮擋閘門（Mo 2027-01-02，Hub §34）。

根因：小樣本地全幅素材、正式片 builder 簡報卡蓋住背後 B-roll，
素材放了等於沒放。規則寫死幾何，不靠感覺：
- B-roll/素材幕必須全幅 (0,0,W,H)，不得縮成背景裝飾被卡蓋住。
- 簡報/資訊卡覆蓋面積 <=25% 畫面，且不得覆蓋中央主體區
  (x 25%-75%, y 20%-75%) 的中心點，不得進字幕保留區(底部18%)。
- 主播窗面積 <=20%，只准角落。
- 證據幕(kind=evidence)可全幅截圖，卡覆蓋規則同上。
證據格式 layout_evidence={width,height,scenes:[{scene,kind,
material_rect:[x,y,w,h],card_rect:[x,y,w,h]|None,
host_rect:[x,y,w,h]|None}]}，座標像素。
"""
MAX_CARD_COVER = 0.25
MAX_HOST_COVER = 0.20
SUBTITLE_ZONE_RATIO = 0.18

def _rect(r):
    try:
        x, y, w, h = [float(v) for v in r]
    except Exception:
        return None
    return (x, y, w, h) if w > 0 and h > 0 else None

def layout_occlusion_reasons(evidence, line=""):
    reasons = []
    if not isinstance(evidence, dict):
        return ["layout_evidence 不是物件（§34）"]
    W, H = evidence.get("width"), evidence.get("height")
    scenes = evidence.get("scenes")
    if not W or not H or not isinstance(scenes, list) or not scenes:
        return ["layout_evidence 缺 width/height/scenes（§34）"]
    W, H = float(W), float(H)
    for s in scenes:
        name = s.get("scene", "?") if isinstance(s, dict) else "?"
        if not isinstance(s, dict):
            reasons.append(f"幕{name} layout 不是物件（§34）"); continue
        m = _rect(s.get("material_rect"))
        if m is None:
            reasons.append(f"幕{name} 缺 material_rect（§34）"); continue
        if m != (0.0, 0.0, W, H):
            reasons.append(f"幕{name} 素材非全幅 {m} != (0,0,{W:.0f},{H:.0f})，簡報蓋素材不合格（§34）")
        card = _rect(s.get("card_rect")) if s.get("card_rect") else None
        if card:
            cx, cy, cw, ch = card
            if cw * ch / (W * H) > MAX_CARD_COVER:
                reasons.append(f"幕{name} 簡報卡覆蓋 {cw*ch/(W*H):.0%} >25%，蓋住 B-roll（§34）")
            if cx < W/2 < cx+cw and cy < H*0.475 < cy+ch:
                reasons.append(f"幕{name} 簡報卡覆蓋中央主體區（§34）")
            if cy + ch > H * (1 - SUBTITLE_ZONE_RATIO):
                reasons.append(f"幕{name} 簡報卡侵入字幕保留區（§34）")
        host = _rect(s.get("host_rect")) if s.get("host_rect") else None
        if host and host[2]*host[3]/(W*H) > MAX_HOST_COVER:
            reasons.append(f"幕{name} 主播窗覆蓋 >20%（§34）")
    return reasons

def declare_layout(evidence, line=""):
    reasons = layout_occlusion_reasons(evidence, line=line)
    if reasons:
        raise ValueError("版面遮擋閘門擋下（§34）：" + "；".join(reasons))
    return {"checks": {"layout_occlusion": True}, "layout_evidence": evidence}
