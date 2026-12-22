"""Azure TTS synth for ETH upgrade trial Shorts 2026-12-15 (9 lines, HsiaoChen).
Per-line SSML prosody + graded breaks. Run in GitHub Actions where
AZURE_SPEECH_KEY / AZURE_SPEECH_REGION secrets exist. No key in code.
Lines mirror azure_tts_ep02/lines.json.
"""
import glob, json, os, urllib.request, xml.sax.saxutils as xu

LINES = [
    ('+0%', '+12%', '兩天兩座跨鏈橋被攻，近一千萬美元就這樣沒了？'),
    ('+0%', '+12%', '十二月二十到二十一日，狗狗幣跨鏈橋損失約四百九十萬美元，TON到TAC的橋約五百萬美元。'),
    ('+0%', '+12%', '最誇張的是，攻擊者鑄出天文數字、完全沒有儲備的假狗狗幣。'),
    ('+0%', '+12%', '他們把假幣賣掉，還從橋的儲備領走約四千萬顆真的狗狗幣，剩下的人能不能贖回，變成問號。'),
    ('+0%', '+12%', '另一邊，TAC十二月二十一日暫停跨鏈橋，叫用戶先不要轉，根源還在查。'),
    ('+0%', '+12%', '他們開出約六十九點八顆以太幣賞金，要求十二月二十三日晚上八點前，至少還回六百二十八點三顆以太幣。'),
    ('+0%', '+12%', '重點不是狗狗幣本身被攻，而是跨鏈橋的包裝幣，背後儲備一出事，假幣也能換真幣。'),
    ('+0%', '+12%', '喵的立場不變：長期持有、現貨分批、不開槓桿。跨鏈前先查橋，別把身家押在包裝幣上。'),
    ('+0%', '+12%', '你跨鏈時最怕哪一步出事？留言點題想看哪件事。每天兩則避坑拆解，訂閱跟上，明天中午見！'),
]

# Graded breaks (mid-line only; trailing break would just pad the mp3):
# comma 180ms, period/exclamation 340ms, question 400ms, colon 250ms.
BREAK_AFTER = {"，": 180, "、": 180, "：": 250, "。": 340, "！": 340, "？": 400}

def ssml_inner(text):
    parts = []
    for pos, ch in enumerate(text):
        parts.append(xu.escape(ch))
        if ch in BREAK_AFTER and pos < len(text) - 1:
            parts.append(f'<break time="{BREAK_AFTER[ch]}ms"/>')
    return "".join(parts)

def main():
    key = os.environ["AZURE_SPEECH_KEY"]
    region = os.environ.get("AZURE_SPEECH_REGION", "eastasia")
    os.makedirs("azure_tts_ep02/out", exist_ok=True)
    for old in glob.glob("azure_tts_ep02/out/*.mp3"):
        os.remove(old)
    total = 0
    for i, (pitch, rate, text) in enumerate(LINES):
        ssml = (
            "<speak version='1.0' xml:lang='zh-TW'>"
            "<voice name='zh-TW-HsiaoChenNeural'>"
            f"<prosody pitch='{pitch}' rate='{rate}'>{ssml_inner(text)}</prosody>"
            "</voice></speak>"
        )
        req = urllib.request.Request(
            f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
            data=ssml.encode("utf-8"),
            headers={
                "Ocp-Apim-Subscription-Key": key,
                "Content-Type": "application/ssml+xml",
                "X-Microsoft-OutputFormat": "audio-48khz-192kbitrate-mono-mp3",
                "User-Agent": "bridge-hack-short-azure",
            },
        )
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read()
        if len(data) < 1000:
            raise RuntimeError(f"L{i} suspiciously small: {len(data)} bytes")
        with open(f"azure_tts_ep02/out/L{i}.mp3", "wb") as f:
            f.write(data)
        total += len(text)
        print(f"L{i} chars={len(text)} pitch={pitch} rate={rate} bytes={len(data)}", flush=True)
    print(f"TOTAL_CHARS={total}")

if __name__ == "__main__":
    main()
