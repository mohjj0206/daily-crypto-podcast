"""Azure TTS synth for ETH upgrade trial Shorts 2026-12-15 (9 lines, HsiaoChen).
Per-line SSML prosody + graded breaks. Run in GitHub Actions where
AZURE_SPEECH_KEY / AZURE_SPEECH_REGION secrets exist. No key in code.
Lines mirror azure_tts_ep02/lines.json.
"""
import glob, json, os, urllib.request, xml.sax.saxutils as xu

LINES = [
    ('+0%', '+12%', '比特幣ETF一週跑掉九億美元，以太幣卻終結十一週流出？'),
    ('+0%', '+12%', '十二月十四到十八日，美國比特幣現貨ETF淨流出九點零二億美元，連四天流出，週五才小幅回流一千二百六十萬。'),
    ('+0%', '+12%', '其中貝萊德和富達兩檔就流出八點二八億美元，佔全週約九成，賣壓很集中。'),
    ('+0%', '+12%', '反過來，以太幣ETF一週淨流入四千七百七十萬美元，終結連續十一週淨流出。'),
    ('+0%', '+12%', '光週四週五兩天，就流入九千二百二十萬美元，把前三天的流出全補回來，還倒賺。'),
    ('+0%', '+12%', '價格也分歧：比特幣一週跌百分之三點一，以太幣逆勢漲百分之三點五。'),
    ('+0%', '+12%', '但恐懼貪婪指數只有十四，還是極度恐懼，一週資金流不等於趨勢反轉。'),
    ('+0%', '+12%', '喵的立場不變：長期持有、現貨分批、不開槓桿。別把一週分歧，當成換邊訊號。'),
    ('+0%', '+12%', '你覺得這是資金換邊去以太幣，還是只是短線避險？留言點題想看哪件事。每天兩則時事拆解，訂閱跟上，晚上還有一則！'),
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
                "User-Agent": "etf-divergence-short-azure",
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
