"""Narrative gate Hub §32 techniques 116-123 (learned brain-hole style, own scripts).
Evidence: {format: long|shorts, opening:{gap_a,gap_b,seconds}, paradox_question,
layers:[{question,case,number,source,mechanism,verdict}], verdict_line,
takeaway, closing_question}"""
BANNED_OPEN=("歡迎收看","今天要聊","今天來聊","大家好")
def narrative_reasons(ev,line=""):
    r=[]
    if not isinstance(ev,dict): return ["narrative_evidence須為物件（§32）"]
    fmt=ev.get("format","long"); op=ev.get("opening") or {}
    a,b=str(op.get("gap_a","")).strip(),str(op.get("gap_b","")).strip()
    if not a or not b or a==b: r.append("落差開場須兩端對照gap_a/gap_b且不同（116）")
    sec=op.get("seconds",999)
    if not isinstance(sec,(int,float)) or sec>(15 if fmt=="shorts" else 60):
        r.append("落差開場超時：Shorts≤15秒/長片≤60秒（116）")
    if any(x in a+b for x in BANNED_OPEN): r.append("開場禁歡迎/今天要聊前言（116）")
    q=str(ev.get("paradox_question","")).strip()
    if "?" not in q and "？" not in q: r.append("缺悖論問句撐全片（117）")
    layers=ev.get("layers") or []
    need=2 if fmt=="shorts" else 4
    if len(layers)<need: r.append(f"逐層剝層數不足：須≥{need}層（118）")
    seen=set()
    for i,l in enumerate(layers,1):
        if not isinstance(l,dict): r.append(f"第{i}層格式錯誤"); continue
        for k in ("question","case","mechanism","verdict"):
            if not str(l.get(k,"")).strip(): r.append(f"第{i}層缺{k}（118/119）")
        if l.get("number") and not str(l.get("source","")).strip():
            r.append(f"第{i}層有數字缺來源先行（120）")
        v=str(l.get("verdict","")).strip()
        if v in seen: r.append(f"第{i}層判決句重複（119）")
        seen.add(v)
    if not str(ev.get("verdict_line","")).strip(): r.append("缺全片判決句（119）")
    if not str(ev.get("takeaway","")).strip(): r.append("缺可帶走判別原則（121）")
    cq=str(ev.get("closing_question","")).strip()
    if "?" not in cq and "？" not in cq: r.append("缺結尾留言問句（122）")
    return r
