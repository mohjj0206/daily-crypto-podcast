"""Azure TTS synth for ETH upgrade trial Shorts 2026-12-15 (9 lines, HsiaoChen).
Per-line SSML prosody + graded breaks. Run in GitHub Actions where
AZURE_SPEECH_KEY / AZURE_SPEECH_REGION secrets exist. No key in code.
Lines mirror azure_tts_ep02/lines.json.
"""
import glob, json, os, urllib.request, xml.sax.saxutils as xu

LINES = [
    ('+0%', '+12%', '賽勒又買了五百顆比特幣！但募來的錢，八成四根本沒買幣？'),
    ('+0%', '+12%', '十二月十四日申報，Strategy 一週買進五百顆，均價四萬七千五百九十美元，總持倉八十五萬三千五百顆。'),
    ('+0%', '+12%', '同一週，它賣普通股募到三億六千四百九十萬美元。喵來查帳，錢到底花去哪？'),
    ('+0%', '+12%', '答案是，三億零七百二十萬美元回購優先股，佔八成四。真正買比特幣的，只佔百分之六點五。'),
    ('+0%', '+12%', '為什麼？優先股要付股息，十二月年率百分之十二。買回越多，未來要付股息的股數越少。'),
    ('+0%', '+12%', '它的平均成本是七萬五千三百九十二美元。用十二月十五日約四萬四千五百估算，帳面差距約兩百六十四億。'),
    ('+0%', '+12%', '賽勒十二月十三日只寫一句，圓點不會慌。買幣沒停，但資金先守住資產負債表。'),
    ('+0%', '+12%', '所以這不是全力掃貨，是邊買邊修財務。喵的立場一樣，長期持有、現貨分批、不開槓桿。'),
    ('+0%', '+12%', '你覺得這是聰明守家，還是買幣力道變弱？留言選邊。每天兩則時事拆解，訂閱跟上，明天中午見！'),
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
                "User-Agent": "strategy-short-azure",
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
