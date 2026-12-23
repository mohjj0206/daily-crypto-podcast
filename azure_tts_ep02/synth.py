"""Azure TTS synth for ETH upgrade trial Shorts 2026-12-15 (9 lines, HsiaoChen).
Per-line SSML prosody + graded breaks. Run in GitHub Actions where
AZURE_SPEECH_KEY / AZURE_SPEECH_REGION secrets exist. No key in code.
Lines mirror azure_tts_ep02/lines.json.
"""
import glob, json, os, urllib.request, xml.sax.saxutils as xu

LINES = [
    ('+0%', '+12%', '賣光五百五十一點五顆比特幣，虧掉一半，股價卻漲停？'),
    ('+0%', '+12%', '韓國上市持有比特幣最多的Bitmax，十二月二十一日申報，月底前分批賣光全部持倉，換成USDT。'),
    ('+0%', '+12%', '預估拿回約二千五百七十七萬顆USDT；當初花約七百零三億韓元買，現在只值約三百四十九點六億。'),
    ('+0%', '+12%', '等於帳面少了約五成。財庫模式最怕的，不是跌一天，是公司撐不到反彈那天。'),
    ('+0%', '+12%', '股價十二月二十二日漲百分之二十九點九八到漲停，但同日還宣布增資收購能源公司，不能只算賣幣的功勞。'),
    ('+0%', '+12%', '同一天，美國Strategy卻公布又買一千五百顆，總持倉八十五萬五千顆。兩家財庫公司，方向完全相反。'),
    ('+0%', '+12%', '差別在資金耐力：一個要把幣換回穩定幣，一個還能一直募資買。學財庫模式，先看它撐不撐得住。'),
    ('+0%', '+12%', '喵的立場不變：長期持有、現貨分批、不開槓桿。買之前先問，跌一半你還抱得住嗎？'),
    ('+0%', '+12%', '你覺得Bitmax是停損太晚，還是終於想通？留言點題下一家公司。每天兩則財庫攻防拆解，訂閱跟上，晚上見！'),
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
                "User-Agent": "bitmax-short-azure",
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
