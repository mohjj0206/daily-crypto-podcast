"""Azure TTS synth for ETH upgrade trial Shorts 2026-12-15 (9 lines, HsiaoChen).
Per-line SSML prosody + graded breaks. Run in GitHub Actions where
AZURE_SPEECH_KEY / AZURE_SPEECH_REGION secrets exist. No key in code.
Lines mirror azure_tts_ep02/lines.json.
"""
import glob, json, os, urllib.request, xml.sax.saxutils as xu

LINES = [
    ('+0%', '+12%', '礦工賣掉七千四百四十二顆比特幣，剩下的還買了四萬五千美元的保護？'),
    ('+0%', '+12%', 'CleanSpark十二月十七日公告，九月三十日以來賣出約七千四百四十二顆比特幣，總收入約三億七千二百萬美元。'),
    ('+0%', '+12%', '賣掉的跟剩下的差不多一樣多：十二月十五日，它還持有約七千五百四十三顆比特幣。'),
    ('+0%', '+12%', '錢拿去蓋資料中心：德州兩個園區合計五百八十五百萬瓦，拿到ERCOT最終電力分類。'),
    ('+0%', '+12%', 'Sealy預計二零二七年中供電，Brazoria預計二零二七年底，挖礦公司正在轉型賣電力與機房空間。'),
    ('+0%', '+12%', '更關鍵的是，剩下的比特幣幾乎全部都有約四萬五千美元的賣權保護，跌破也有緩衝。'),
    ('+0%', '+12%', '這不代表它看空比特幣，而是蓋資料中心很燒錢，先把幣換成現金，保住流動性。'),
    ('+0%', '+12%', '喵的立場不變：長期持有、現貨分批、不開槓桿。礦工賣幣是公司財務，不是買賣訊號。'),
    ('+0%', '+12%', '你覺得礦工轉型資料中心，是聰明分散還是放棄比特幣？留言點題想看哪件事。每天兩則時事拆解，訂閱跟上，晚上還有一則！'),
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
                "User-Agent": "cleanspark-short-azure",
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
