"""Azure TTS synth for ETH upgrade trial Shorts 2026-12-15 (9 lines, HsiaoChen).
Per-line SSML prosody + graded breaks. Run in GitHub Actions where
AZURE_SPEECH_KEY / AZURE_SPEECH_REGION secrets exist. No key in code.
Lines mirror azure_tts_ep02/lines.json.
"""
import glob, json, os, urllib.request, xml.sax.saxutils as xu

LINES = [
    ('+0%', '+12%', '聖誕節當天，一百二十億美元比特幣選擇權到期，最大痛點卻在六萬二？'),
    ('+0%', '+12%', '十二月二十五日台灣時間下午四點，Deribit、幣安、OKX三家合計約一百二十億美元名目價值的合約到期結算。'),
    ('+0%', '+12%', '光Deribit就約一百億美元、二十萬九千五百八十八顆比特幣，佔它全部未平倉約四成三。'),
    ('+0%', '+12%', '但名目價值不是要賠付的現金，只是合約參照的比特幣曝險，別被大數字嚇到。'),
    ('+0%', '+12%', '最大痛點六萬二千美元，比現價約四萬五千九百高出約三成五，那是買方虧最多的位置，不是價格預測。'),
    ('+0%', '+12%', '結算也不看最後一筆價，而是到期前三十分鐘指數的加權平均，單一瞬間拉盤沒用。'),
    ('+0%', '+12%', '真正要注意的是時間：十二月二十三日美國PCE通膨數據，聖誕假期流動性又薄，波動容易放大。'),
    ('+0%', '+12%', '喵的立場不變：長期持有、現貨分批、不開槓桿。到期日是日曆事件，不是買賣訊號。'),
    ('+0%', '+12%', '你覺得聖誕節到期會放大波動，還是平靜結算？留言點題想看哪件事。每天兩則時事拆解，訂閱跟上，明天中午見！'),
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
                "User-Agent": "christmas-options-short-azure",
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
