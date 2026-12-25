"""Azure TTS synth, BTC rebound Shorts redo 2026-12-25 noon (HsiaoChen).
Run in GitHub Actions where AZURE_SPEECH_KEY/REGION secrets exist."""
import glob, os, urllib.request, xml.sax.saxutils as xu

LINES = [
    "平安夜比特幣衝到四萬九千七百五十六，空單一天被清算約一億九千八百萬美元？",
    "十二月二十四日比特幣單日漲百分之五點九，離五萬美元只差兩百四十四美元。",
    "消息面先減壓：中美貿易休戰延長到二零二七年七月十日，伊朗緊張也降溫。",
    "但推升的燃料是空單回補：十二月二十四日全市場清算約二億八千三百萬，空單佔七成。",
    "多單也沒全身而退，約八千五百一十萬美元被平倉，假期流動性薄，兩邊都掃。",
    "機構買盤卻很冷靜：美國比特幣現貨ETF十二月二十三日只淨流入一千九百八十萬美元。",
    "拉長看更反差：二零二六年到十二月二十三日，ETF累計淨流出約七十七點三億美元。",
    "喵的判斷：這是消息減壓加空單回補，不等於趨勢反轉。長期持有、現貨分批、不開槓桿。",
    "你覺得五萬會真突破，還是假期假動作？留言點題。每天兩則價格資金拆解，訂閱跟上，晚上見！",
]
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
    for i, text in enumerate(LINES):
        ssml = ("<speak version='1.0' xml:lang='zh-TW'>"
                "<voice name='zh-TW-HsiaoChenNeural'>"
                f"<prosody pitch='+0%' rate='+12%'>{ssml_inner(text)}</prosody>"
                "</voice></speak>")
        req = urllib.request.Request(
            f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
            data=ssml.encode("utf-8"),
            headers={"Ocp-Apim-Subscription-Key": key,
                     "Content-Type": "application/ssml+xml",
                     "X-Microsoft-OutputFormat": "audio-48khz-192kbitrate-mono-mp3",
                     "User-Agent": "btc-rebound-redo-azure"})
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read()
        if len(data) < 1000:
            raise RuntimeError(f"L{i} suspiciously small: {len(data)}")
        open(f"azure_tts_ep02/out/L{i}.mp3", "wb").write(data)
        total += len(text)
        print(f"L{i} chars={len(text)} bytes={len(data)}", flush=True)
    print(f"TOTAL_CHARS={total}")

if __name__ == "__main__":
    main()
