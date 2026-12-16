"""Azure TTS synth for ETH upgrade trial Shorts 2026-12-15 (9 lines, HsiaoChen).
Per-line SSML prosody + graded breaks. Run in GitHub Actions where
AZURE_SPEECH_KEY / AZURE_SPEECH_REGION secrets exist. No key in code.
Lines mirror azure_tts_ep02/lines.json.
"""
import glob, json, os, urllib.request, xml.sax.saxutils as xu

LINES = [
    ('+0%', '+12%', '三天買進八億美元，四天跑掉七點八億！機構這是在翻臉嗎？'),
    ('+0%', '+12%', '十二月十日到十五日，美國比特幣 ETF 連續四個交易日流出，合計七億七千七百八十萬美元。'),
    ('+0%', '+12%', '前三個交易日才剛流入八億零九百三十萬，結果百分之九十六，全吐回去了。'),
    ('+0%', '+12%', '十二月十四日單日流出兩億八千九百萬，十五日再流出兩億五千零八十萬。'),
    ('+0%', '+12%', '黑石和富達兩家，四天合計就佔了七億一千九百萬，約百分之九十二。'),
    ('+0%', '+12%', '十二月以來，ETF 累計流出約十三億四千萬美元，比特幣也回到四萬五千美元附近。'),
    ('+0%', '+12%', '這是機構真的看壞，還是年底調倉、把風險先降下來？數字只說錢走了，沒說為什麼。'),
    ('+0%', '+12%', '喵的判斷：資金還沒回頭，就別急著喊底部。長期持有、現貨分批、不開槓桿。'),
    ('+0%', '+12%', '你覺得機構這波是逃跑，還是年底調倉？留言選邊，也點題想看哪件事。每天兩則時事拆解，訂閱跟上，明天中午見！'),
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
                "User-Agent": "eth-exit-short-azure",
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
