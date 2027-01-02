"""Story gate Hub §33 techniques 124-131 (X調查-style storytelling, own scripts).
Evidence: {format:long|shorts, mystery_question, normal_baseline, rupture,
timestamps:[...], characters:[{name,role}], spatial_explainer, dual_track:{inside,outside},
aftermath, callback}"""
def story_reasons(ev,line=""):
    r=[]
    if not isinstance(ev,dict): return ["story_evidence須為物件（§33）"]
    fmt=ev.get("format","long")
    q=str(ev.get("mystery_question","")).strip()
    if "?" not in q and "？" not in q: r.append("缺結果先行謎團問句（124）")
    if not str(ev.get("normal_baseline","")).strip(): r.append("缺日常平靜鋪陳（125）")
    if not str(ev.get("rupture","")).strip(): r.append("缺打破日常的轉折事件（125）")
    ts=ev.get("timestamps") or []
    need=2 if fmt=="shorts" else 4
    if len([t for t in ts if str(t).strip()])<need: r.append(f"時間戳推進不足須>={need}個（126）")
    chars=ev.get("characters") or []
    if len(chars)<2: r.append("人物名牌登場須>=2人（128）")
    for i,c in enumerate(chars,1):
        if not isinstance(c,dict) or not str(c.get("name","")).strip() or not str(c.get("role","")).strip():
            r.append(f"第{i}位人物缺name/role名牌（128）")
    if fmt!="shorts" and not str(ev.get("spatial_explainer","")).strip():
        r.append("缺空間剖面/地圖定位解說（127/129）")
    dt=ev.get("dual_track") or {}
    if not str(dt.get("inside","")).strip() or not str(dt.get("outside","")).strip():
        r.append("缺雙線敘事inside/outside資訊差（130）")
    if not str(ev.get("aftermath","")).strip(): r.append("缺多年後餘波收尾（131）")
    if not str(ev.get("callback","")).strip(): r.append("缺結尾回扣開場物件/地點（131）")
    return r
