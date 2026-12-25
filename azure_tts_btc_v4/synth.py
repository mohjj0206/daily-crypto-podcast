"""Azure TTS synth, BTC rebound Shorts v4 redo 2026-12-25 noon (HsiaoChen)."""
import glob, os, urllib.request, xml.sax.saxutils as xu

LINES = [
    "平安夜，比特幣衝到四萬九千七百五十六美元，單日漲百分之五點九，離五萬只差兩百四十四！",
    "這一衝，空單先爆：十二月二十四日空單清算約一億九千八百萬美元，佔全市場七成。",
    "全市場清算約二億八千三百萬美元，多單也約八千五百一十萬被掃，假期流動性薄，兩邊都痛。",
    "消息面確實減壓：中美貿易休戰延長到二零二七年七月十日，伊朗緊張也降溫。",
    "但機構的錢還沒跟上：美國比特幣現貨ETF十二月二十三日，只淨流入一千九百八十萬美元。",
    "拉長看更反差：ETF二零二六年到十二月二十三日，累計淨流出約七十七點三億美元，是首個淨流出年。",
    "喵判斷：消息減壓加空單回補，不等於趨勢反轉。五萬是真突破還是假動作？留言點題，訂閱跟上，晚上見！",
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
    os.makedirs("azure_tts_btc_v4/out", exist_ok=True)
    for old in glob.glob("azure_tts_btc_v4/out/*.mp3"):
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
                     "User-Agent": "btc-rebound-v4-azure"})
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read()
        if len(data) < 1000:
            raise RuntimeError(f"L{i} suspiciously small: {len(data)}")
        open(f"azure_tts_btc_v4/out/L{i}.mp3", "wb").write(data)
        total += len(text)
        print(f"L{i} chars={len(text)} bytes={len(data)}", flush=True)
    print(f"TOTAL_CHARS={total}")

if __name__ == "__main__":
    main()
