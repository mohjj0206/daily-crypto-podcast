"""Azure HsiaoChen synth for EP02 full + EP03 couplet-frame (2026-12-18).
Uniform rate +10% (slightly fast, natural), no per-sentence rate changes,
graded punctuation breaks, per-item cache by text hash. Key from Actions
secrets only, never printed."""
import hashlib, json, os, time, urllib.request, urllib.error, xml.sax.saxutils as xu
BREAK_AFTER={"，":160,"、":160,"：":220,"；":220,"。":300,"！":300,"？":350}
def inner(text):
    parts=[]
    for pos,ch in enumerate(text):
        parts.append(xu.escape(ch))
        if ch in BREAK_AFTER and pos<len(text)-1:
            parts.append(f'<break time="{BREAK_AFTER[ch]}ms"/>')
    return "".join(parts)
def main():
    key=os.environ["AZURE_SPEECH_KEY"]; region=os.environ.get("AZURE_SPEECH_REGION","eastasia")
    cfg=json.load(open("azure_tts_miaodong/lines.json"))
    os.makedirs("azure_tts_miaodong/out",exist_ok=True)
    manifest=[]; total=0; synth_chars=0
    for it in cfg["items"]:
        h=hashlib.sha256((cfg["voice"]+cfg["rate"]+it["text"]).encode()).hexdigest()[:16]
        path=f"azure_tts_miaodong/out/{it['id']}.mp3"
        meta=f"azure_tts_miaodong/out/{it['id']}.hash"
        cached=os.path.exists(path) and os.path.exists(meta) and open(meta).read().strip()==h and os.path.getsize(path)>1000
        if not cached:
            ssml=("<speak version='1.0' xml:lang='zh-TW'>"
                  f"<voice name='{cfg['voice']}'><prosody rate='{cfg['rate']}'>{inner(it['text'])}</prosody></voice></speak>")
            for attempt in range(5):
                req=urllib.request.Request(f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
                    data=ssml.encode(),headers={"Ocp-Apim-Subscription-Key":key,
                    "Content-Type":"application/ssml+xml",
                    "X-Microsoft-OutputFormat":"audio-48khz-192kbitrate-mono-mp3",
                    "User-Agent":"miaodong-azure-tts"})
                try:
                    with urllib.request.urlopen(req,timeout=60) as r: data=r.read()
                    break
                except urllib.error.HTTPError as e:
                    if e.code==429 and attempt<4: time.sleep(10*(attempt+1)); continue
                    raise
            if len(data)<1000: raise RuntimeError(f"{it['id']} small {len(data)}")
            open(path,"wb").write(data); open(meta,"w").write(h)
            synth_chars+=len(it["text"]); time.sleep(0.4)
        total+=len(it["text"])
        manifest.append({"id":it["id"],"chars":len(it["text"]),"hash":h,"cached":cached,"bytes":os.path.getsize(path)})
        print(it["id"],"chars",len(it["text"]),"cached",cached,flush=True)
    json.dump({"voice":cfg["voice"],"rate":cfg["rate"],"total_chars":total,"synth_chars":synth_chars,"items":manifest},
              open("azure_tts_miaodong/out/manifest.json","w"),ensure_ascii=False,indent=1)
    print(f"TOTAL_CHARS={total} SYNTH_CHARS={synth_chars}")
if __name__=="__main__": main()
