"""82-87 gate: performance vs reality evidence."""
def check(ev):
    errs=[]
    if not ev.get("performance_source"): errs.append("missing performance_source")
    if not ev.get("reality_source"): errs.append("missing reality_source")
    q=ev.get("absurd_quantified") or {}
    if q and not q.get("source"): errs.append("quantified claim missing source")
    for c in ev.get("comments",[]):
        if not c.get("masked"): errs.append("comment not masked")
        if not c.get("source"): errs.append("comment missing source")
    return errs
