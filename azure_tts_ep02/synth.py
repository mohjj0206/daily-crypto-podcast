"""Azure TTS synth for ETH upgrade trial Shorts 2026-12-15 (9 lines, HsiaoChen).
Per-line SSML prosody + graded breaks. Run in GitHub Actions where
AZURE_SPEECH_KEY / AZURE_SPEECH_REGION secrets exist. No key in code.
Lines mirror azure_tts_ep02/lines.json.
"""
import glob, json, os, urllib.request, xml.sax.saxutils as xu

LINES = [
    ('+6%', '+18%', '以太坊升級啟動，價格卻跌破一千四？機構還連續十一週在賣！'),
    ('+0%', '+14%', '先說升級。十二月十五日，Glamsterdam 升級在 Hoodi 測試網啟動，台灣時間十六日明晨三點十二分。'),
    ('+2%', '+14%', '這次升級主打區塊建構和網路擴容，是以太坊主網升級前的關鍵測試。'),
    ('-5%', '+10%', '但價格不買單。十二月十五日早上，以太幣約一千三百八十四美元，單日跌約百分之六點五。'),
    ('+0%', '+12%', '機構更冷。美國以太幣現貨 ETF 連續十一週淨流出，累計約三十四億美元。'),
    ('-2%', '+12%', '對照比特幣 ETF，上週還淨流入五億七千一百萬美元，資金明顯只抱比特幣。'),
    ('-2%', '+8%', '所以升級是長期利多，短期資金卻還沒回來。這是推估，不是投資建議。'),
    ('+2%', '+12%', '喵的結論：不開槓桿追升級行情，長期持有、現貨分批，等資金真的回流。'),
    ('+7%', '+20%', '你覺得以太幣會跟上嗎？留言告訴喵，記得訂閱，我們下集見！'),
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
                "User-Agent": "eth-short-trial-azure",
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
