import os, json, html, urllib.request
lines=json.loads(os.environ["TTS_LINES_JSON"])
# 內部標記硬擋（2027-01-02 KN77kHsVOvo：[[笑話梗]] 被唸出）：
# TTS 入口逐句掃，命中直接擋、不合成、不靜默剝除掩蓋問題。
import sys as _sys
_sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.narration_rules import find_internal_terms as _fit
_bad=[(i,_fit(t)) for i,t in enumerate(lines) if _fit(t)]
if _bad: raise SystemExit(f"內部標記外露硬擋 TTS：{_bad}")
key=os.environ["AZURE_SPEECH_KEY"]; region=os.environ.get("AZURE_SPEECH_REGION","eastasia")
os.makedirs("qishan_tts_out",exist_ok=True)
for i,text in enumerate(lines):
    ssml=f"<speak version='1.0' xml:lang='zh-TW'><voice name='zh-TW-HsiaoChenNeural'><prosody rate='+10%'>{html.escape(text)}</prosody></voice></speak>"
    req=urllib.request.Request(f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",data=ssml.encode(),headers={"Ocp-Apim-Subscription-Key":key,"Content-Type":"application/ssml+xml","X-Microsoft-OutputFormat":"audio-24khz-96kbitrate-mono-mp3","User-Agent":"daily-crypto-podcast"})
    audio=urllib.request.urlopen(req,timeout=60).read()
    open(f"qishan_tts_out/v{i}.mp3","wb").write(audio)
    print(i,len(text),len(audio))
