#!/usr/bin/env python3
"""冷笑話/鬥嘴相關性閘門（Mo 2026-12-26 15:11）：梗必須扣當段新聞主題，
隨機塞梗不合格。判定：梗幕 text/title 與相鄰幕（前後各一）text/title
共享至少一個主題關鍵詞（中文二字詞組或英數詞，排除停用詞），
或梗幕 topic_keywords 與相鄰幕內容相交。梗庫挑選依主題關鍵詞匹配。"""
import re
STOP={"我們","你們","他們","今天","現在","這個","那個","什麼","為什麼","就是","還是","沒有","可以","不要","真的","一下","一個","因為","所以","但是","如果","已經","還有","不是","這是","那是","看來","覺得","知道","時候","大家","觀眾","訂閱","頻道","影片","冷笑話","笑話","鬥嘴"}
def tokens(text):
    text=str(text or "")
    words=set(re.findall(r"[A-Za-z][A-Za-z0-9]{1,}|\d[\d,.]*",text))
    han=re.findall(r"[\u4e00-\u9fff]+",text)
    for run in han:
        for i in range(len(run)-1):
            w=run[i:i+2]
            if w not in STOP: words.add(w)
    return words
def joke_relevant(items,idx):
    it=items[idx]
    ctx=" ".join(str(items[j].get(k,"")) for j in (idx-1,idx+1) if 0<=j<len(items) for k in ("text","title"))
    declared=[k for k in it.get("topic_keywords",[]) if k and k in ctx]
    if declared: return True,declared
    shared=sorted(tokens(it.get("text","")+" "+str(it.get("title",""))) & tokens(ctx))
    # 數字與專名優先；一般二字詞需至少兩個共享才算扣主題，避免巧合
    strong=[w for w in shared if re.search(r"[A-Za-z0-9]",w)]
    return (bool(strong) or len(shared)>=2),shared
def check_jokes(items):
    errors=[]
    for i,it in enumerate(items):
        if it.get("scene") in ("joke","banter") or it.get("joke"):
            ok,shared=joke_relevant(items,i)
            if not ok:
                errors.append(f"{it.get('id')}: joke/banter not tied to adjacent news topic (shared={shared}); 梗須扣當段主題關鍵詞，隨機塞梗不合格")
    return errors
def pick_by_topic(jokes,topic_text,used=()):
    """梗庫挑選：依主題關鍵詞匹配排序，未用優先，無匹配回傳 None（不隨機塞）。"""
    ctx=tokens(topic_text); scored=[]
    for j in jokes:
        if j.get("id") in used: continue
        kw=set(j.get("keywords",[]))|tokens(j.get("text",""))
        score=len(kw&ctx)
        if score: scored.append((score,j))
    scored.sort(key=lambda x:-x[0])
    return scored[0][1] if scored else None
