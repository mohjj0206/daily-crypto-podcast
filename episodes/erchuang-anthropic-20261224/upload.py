"""Unlisted upload main+shorts (hardcoded unlisted, never public)."""
import json, os, sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
import youtube_uploader

os.chdir(os.path.dirname(os.path.abspath(__file__)))
# 字幕閘門（Mo 2026-12-25）：不再繞 bundle/閘門；公開必過
# subtitle_evidence.json 複核，不公開警告放行補證據。
from media.subtitle_evidence import enforce_subtitle_gate
enforce_subtitle_gate(
    os.environ.get("SUBTITLE_EVIDENCE_PATH")
    or os.path.join(os.path.dirname(os.path.abspath(__file__)),
                    "subtitle_evidence.json"),
    os.environ.get("YT_PRIVACY_STATUS", "unlisted"), "erchuang")
meta = json.load(open("meta-azure.json"))
chapters, seen = [], set()
for m in meta:
    if m["chapter"] not in seen:
        seen.add(m["chapter"]); s = int(m["start"])
        chapters.append(f"{s//60}:{s%60:02d} {m['chapter']}")
desc = ("Anthropic 用 AI 寫了 541 頁格密碼論文，格密碼攻擊成本高到「2^1000 次量子運算還不夠」——但那筆帳不是比特幣的，比特幣被攻破了嗎？"
        "三週後 222 篇未打磨的密碼學粗略筆記（rough notes、as-is、無保證，非正式論文、未背書比特幣安全）又幫比特幣抗量子設計挑出三處邊界問題。幣圈報報拿兩份原文逐句查核：好消息是真的，但存量舊幣那個洞還沒補。\n\n"
        "章節：\n" + "\n".join(chapters) + "\n\n來源：\n"
        "- 鉅亨號／ChainCatcher《Claude 撰寫540頁格密碼論文：比特幣並未遭攻破，但安全預期已被重新評估》https://hao.cnyes.com/post/281128\n"
        "- 原片訪談 Dario Amodei × Cleo Abram（2026-12-17）節錄 35:46、41:14、42:54、44:26、46:37、47:31 https://www.youtube.com/watch?v=GZ5yON9Bhpk\n"
        "- 鉅亨網《Claude凌晨開源222篇密碼學筆記，比特幣、ZEC暴力拉升，市場哪些傳言是錯的？》https://news.cnyes.com/news/id/6702304\n\n"
        "畫面證據卡為自製引文卡（非截圖），原文與頻道立場分開標示。本片為資訊整理與評論，非投資建議。\n\n"
        "#比特幣 #Anthropic #量子計算 #密碼學 #後量子密碼")
yt = youtube_uploader.build_youtube_client()
main_id = youtube_uploader._insert_video(
    yt, "long-azure.mp4",
    "Anthropic 541頁論文：2^1000是格密碼的帳，比特幣為什麼沒被攻破？",
    desc, ["比特幣", "BTC", "Anthropic", "量子計算", "密碼學", "後量子密碼"],
    "二創主片", privacy_status="unlisted")
print("MAIN", main_id)
youtube_uploader.upload_thumbnail(yt, main_id, "thumbnail.jpg")
shorts_desc = f"完整拆解在主片：https://www.youtube.com/watch?v={main_id}\n#比特幣 #Anthropic #量子計算 #密碼學"
shorts_id = youtube_uploader._insert_video(
    yt, "shorts-azure.mp4", "2^1000是格密碼的帳，不是比特幣的 #shorts",
    shorts_desc, ["Shorts", "比特幣", "BTC", "Anthropic", "加密貨幣"],
    "引流 Shorts", privacy_status="unlisted")
print("SHORTS", shorts_id)
json.dump({"main_id": main_id, "shorts_id": shorts_id, "privacy": "unlisted",
           "main_url": f"https://www.youtube.com/watch?v={main_id}",
           "shorts_url": f"https://youtube.com/shorts/{shorts_id}"},
          open("evidence/upload_result.json", "w"), ensure_ascii=False)
