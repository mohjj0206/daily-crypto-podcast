#!/usr/bin/env python3
"""Create a safe, draft-only YouTube Community post from a public article."""
import hashlib, html, ipaddress, json, os, re, socket, sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.request import Request, build_opener, HTTPRedirectHandler
from scripts.ai_provider import call_gemini

MAX_BYTES = 2 * 1024 * 1024
OUTPUT = Path(os.getenv("COMMUNITY_POST_OUTPUT", "community_post_draft.json"))
HISTORY = Path(os.getenv("COMMUNITY_POST_HISTORY", "community_post_history.json"))

class Parser(HTMLParser):
    def __init__(self):
        super().__init__(); self.title=[]; self.parts=[]; self.in_title=False; self.skip=0; self.buf=[]
    def handle_starttag(self, tag, attrs):
        if tag == "title": self.in_title=True
        if tag in ("script","style","nav","footer","header","aside","form"): self.skip+=1
        if tag in ("p","h1","h2","h3","blockquote","li") and not self.skip: self.buf=[]
    def handle_endtag(self, tag):
        if tag == "title": self.in_title=False
        if tag in ("script","style","nav","footer","header","aside","form") and self.skip: self.skip-=1
        if tag in ("p","h1","h2","h3","blockquote","li") and self.buf:
            s=re.sub(r"\s+"," "," ".join(self.buf)).strip()
            if len(s)>25: self.parts.append(s)
            self.buf=[]
    def handle_data(self, data):
        if self.in_title: self.title.append(data.strip())
        if data.strip() and not self.skip: self.buf.append(data.strip())

def validate_url(url):
    p=urlparse(url)
    if p.scheme!="https" or not p.hostname or p.username or p.password: raise ValueError("只接受公開 HTTPS 網址")
    host=p.hostname.rstrip(".").lower()
    if host=="localhost" or host.endswith((".localhost",".local")): raise ValueError("拒絕本機或內部網域")
    try: infos=socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
    except OSError as e: raise ValueError("網址網域無法解析") from e
    if any(not ipaddress.ip_address(x[4][0]).is_global for x in infos): raise ValueError("拒絕私人或非公開 IP")
    return url

class Redirect(HTTPRedirectHandler):
    def __init__(self): super().__init__(); self.n=0
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        self.n+=1
        if self.n>4: raise ValueError("重新導向次數過多")
        return super().redirect_request(req,fp,code,msg,headers,validate_url(urljoin(req.full_url,newurl)))

def fetch_article(url):
    opener=build_opener(Redirect())
    req=Request(validate_url(url),headers={"User-Agent":"Mozilla/5.0 (compatible; DailyCryptoPodcast/1.0)","Accept":"text/html"})
    with opener.open(req,timeout=20) as r:
        final=validate_url(r.geturl()); raw=r.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES: raise ValueError("網頁超過 2 MB")
        charset=r.headers.get_content_charset() or "utf-8"
    source=raw.decode(charset,errors="replace"); p=Parser(); p.feed(source)
    title=html.unescape(" ".join(p.title)).strip()
    body="\n".join(p.parts)
    if len(body)<300:
        body=re.sub(r"\s+"," ",html.unescape(re.sub(r"<[^>]+>"," ",source)))
    if not title or len(body)<300: raise ValueError("無法擷取足夠的文章標題與正文")
    return title[:240],body[:18000],final

def make_draft(title,article,url):
    prompt=f"""你是台灣專業加密貨幣媒體編輯。根據文章撰寫 YouTube 社群貼文。
只輸出 JSON：{{"summary":"繁體中文摘要，3至5句，盡量提供背景、事件經過、技術解釋與影響","keywords":["3至5個搜尋關鍵字"]}}
不得捏造事實、價格或推論；明確區分已證實事實與傳聞。
標題：{title}
網址：{url}
正文：
{article}"""
    data=json.loads(call_gemini(prompt,max_output_tokens=3600,timeout=120,json_mode=True))
    summary=re.sub(r"\s+"," ",str(data.get("summary",""))).strip()
    keys=list(dict.fromkeys(re.sub(r"\s+"," ",str(x)).strip().lstrip("#") for x in data.get("keywords",[]) if str(x).strip()))[:5]
    if not summary or not 3<=len(keys)<=5: raise ValueError("AI 摘要或關鍵字格式不合格")
    text=f"{summary}\n來源：{title}\n搜尋關鍵字：{'、'.join(keys)}\n文章連結：{url}"
    count=len(summary + "來源：" + title + "搜尋關鍵字：" + "、".join(keys) + "文章連結：")
    if count>500: raise ValueError(f"貼文超過 500 字：{count} 字，拒絕自動截斷")
    return {"summary":summary,"source_title":title,"source_url":url,"keywords":keys,"text":text,
            "character_count":count,"limit":500,"published":False,"mode":"DRAFT_ONLY"}

def main():
    url=os.getenv("ARTICLE_URL","").strip()
    if not url: raise ValueError("缺少 ARTICLE_URL")
    title,article,final=fetch_article(url)
    digest=hashlib.sha256(final.encode()).hexdigest()
    history=json.loads(HISTORY.read_text(encoding="utf-8")) if HISTORY.exists() else []
    if not isinstance(history, list):
        raise ValueError("社群貼文歷史檔格式錯誤，必須是 JSON array")
    if digest in history: raise ValueError("此文章已處理過，為避免重複而停止")
    draft=make_draft(title,article,final); draft["source_hash"]=digest
    OUTPUT.write_text(json.dumps(draft,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    record_history=os.getenv("COMMUNITY_POST_RECORD_HISTORY","true").strip().lower() not in ("0","false","no")
    if record_history:
        HISTORY.write_text(json.dumps((history+[digest])[-500:],indent=2)+"\n",encoding="utf-8")
    else:
        print("[社群貼文] 暫不寫入歷史；發布成功後才會登記，避免草稿或失敗發布污染去重紀錄。")
    print("=== 社群貼文草稿（不會發布）==="); print(draft["text"])
    print(f"字數：{draft['character_count']}/500；狀態：DRAFT_ONLY")
    with open(os.getenv("GITHUB_STEP_SUMMARY","/dev/null"),"a",encoding="utf-8") as f:
        f.write("# YouTube 社群貼文草稿\n\n"+draft["text"]+"\n\n")
        f.write(f"**字數：{draft['character_count']}/500**\n\n**狀態：草稿，未發布**\n")
if __name__=="__main__":
    try: main()
    except Exception as e:
        print(f"ERROR: {type(e).__name__}: {e}",file=sys.stderr); sys.exit(1)
