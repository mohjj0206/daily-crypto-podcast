"""Azure TTS synth for Miaodong EP02 sample v3 (11 lines, HsiaoChen).
Per-line SSML prosody + graded breaks. Run in GitHub Actions where
AZURE_SPEECH_KEY / AZURE_SPEECH_REGION secrets exist. No key in code.
"""
import json, os, urllib.request, xml.sax.saxutils as xu

LINES = [
    # (pitch, rate, text)
    ("+6%", "+18%", "你手上的 USDT，背後真的有一美元嗎？先別急著點頭，喵陪你把帳查清楚。"),
    ("-5%", "+8%",  "說它是幣圈的血液，一點都不誇張。沒它，市場很多交易根本轉不動。"),
    ("+3%", "+20%", "一顆泰達一美元，聽起來很穩。穩到喵的罐罐錢，都想放進去睡覺。"),
    ("+0%", "+14%", "可是血液也要驗血型。儲備放什麼、誰來查、能不能贖回，三件事都要看。"),
    ("-2%", "+16%", "喵查帳不看廣告，看證據。報告寫得再漂亮，也要分清楚它到底證明了什麼。"),
    ("-6%", "+6%",  "二零二二年，Terra 的穩定幣幾天內脫鉤歸零。名字叫穩定，不代表真的穩定。"),
    ("+2%", "+14%", "所以結論不是叫你逃跑，是別把全部身家，壓在同一家發行商身上。"),
    ("+0%", "+14%", "還有一件事：儲備裡如果放很多短期美債，聽起來很安全，但也要看比例和到期日。"),
    ("-2%", "+16%", "查帳的順序很簡單：先看發行商自己說什麼，再看第三方證明了什麼，最後看你贖不贖得回來。"),
    ("+3%", "+16%", "記住，穩定幣是工具，不是信仰。工具要用得順手，也要知道它什麼時候會壞。"),
    ("+7%", "+22%", "跟著喵查帳，幣圈就不怕霧裡看花。完整版，我們正式集見！"),
]

# Sentence-final punctuation already pauses ~0.7s naturally in Azure;
# adding a break stacks to >1.1s, so only comma-class breaks are explicit.
BREAK_AFTER = {"，": 180, "、": 180, "：": 250}

def ssml_inner(text, idx):
    parts = []
    for pos, ch in enumerate(text):
        # joke beat: pause before 罐罐錢 on line 2
        if idx == 2 and text.startswith("罐罐錢", len("".join(p for p in parts if not p.startswith("<")))):
            parts.append('<break time="450ms"/>')
        parts.append(xu.escape(ch))
        if ch in BREAK_AFTER and pos < len(text) - 1:
            parts.append(f'<break time="{BREAK_AFTER[ch]}ms"/>')
    return "".join(parts)

def main():
    key = os.environ["AZURE_SPEECH_KEY"]
    region = os.environ.get("AZURE_SPEECH_REGION", "eastasia")
    os.makedirs("azure_tts_ep02/out", exist_ok=True)
    total = 0
    for i, (pitch, rate, text) in enumerate(LINES):
        ssml = (
            "<speak version='1.0' xml:lang='zh-TW'>"
            "<voice name='zh-TW-HsiaoChenNeural'>"
            f"<prosody pitch='{pitch}' rate='{rate}'>{ssml_inner(text, i)}</prosody>"
            "</voice></speak>"
        )
        req = urllib.request.Request(
            f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
            data=ssml.encode("utf-8"),
            headers={
                "Ocp-Apim-Subscription-Key": key,
                "Content-Type": "application/ssml+xml",
                "X-Microsoft-OutputFormat": "audio-48khz-192kbitrate-mono-mp3",
                "User-Agent": "miaodong-ep02-sample-v3",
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
