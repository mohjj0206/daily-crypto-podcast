import glob,os,urllib.request,xml.sax.saxutils as xu
LINES=[("+0%","+12%",t) for t in ['比特幣漲五點九趴逼近五萬，空單一天爆掉約一億九千八百萬美元？', '十二月二十四日平安夜，比特幣漲到四萬九千七百五十六美元，離五萬只差兩百多。', '推手是中美貿易休戰延長到二零二七年七月十日，伊朗緊張也降溫。', '但清算更兇：十二月二十四日全市場約二億八千三百萬美元被強制平倉，空單佔七成。', '多單也爆約八千五百萬美元；假期流動性薄，槓桿兩邊都被掃。', '機構錢卻沒跟上：美國比特幣ETF十二月二十三日只流入一千九百八十萬美元。', '全年到十二月二十三日，ETF反而淨流出約七十七億美元，是上線以來首個淨流出年。', '喵看法：這波是空單回補加消息減壓，不等於趨勢反轉。長期持有、現貨分批、不開槓桿。', '你覺得五萬是真突破，還是假期假動作？留言點題下一顆幣。每天兩則價格與資金拆解，訂閱跟上，晚上見！']]
BREAK_AFTER={"，":180,"、":180,"：":250,"。":340,"！":340,"？":400}
def ssml_inner(text):
    parts=[]
    for pos,ch in enumerate(text):
        parts.append(xu.escape(ch))
        if ch in BREAK_AFTER and pos<len(text)-1: parts.append(f'<break time="{BREAK_AFTER[ch]}ms"/>')
    return "".join(parts)
def main():
    key=os.environ["AZURE_SPEECH_KEY"]; region=os.environ.get("AZURE_SPEECH_REGION","eastasia")
    os.makedirs("azure_tts_ep02/out",exist_ok=True)
    for old in glob.glob("azure_tts_ep02/out/*.mp3"): os.remove(old)
    total=0
    for i,(pitch,rate,text) in enumerate(LINES):
        ssml=("<speak version='1.0' xml:lang='zh-TW'><voice name='zh-TW-HsiaoChenNeural'>"
              f"<prosody pitch='{pitch}' rate='{rate}'>{ssml_inner(text)}</prosody></voice></speak>")
        req=urllib.request.Request(f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
            data=ssml.encode(),headers={"Ocp-Apim-Subscription-Key":key,"Content-Type":"application/ssml+xml",
            "X-Microsoft-OutputFormat":"audio-48khz-192kbitrate-mono-mp3","User-Agent":"btc-rebound-short-azure"})
        with urllib.request.urlopen(req,timeout=60) as r: data=r.read()
        assert len(data)>1000,(i,len(data))
        open(f"azure_tts_ep02/out/L{i}.mp3","wb").write(data); total+=len(text)
        print(f"L{i} chars={len(text)} bytes={len(data)}",flush=True)
    print(f"TOTAL_CHARS={total}")
if __name__=="__main__": main()
