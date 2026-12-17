import os, sys
sys.path.insert(0, os.getcwd())
from youtube_uploader import build_youtube_client, upload_episode_outputs, upload_short_video
yt = build_youtube_client()
if os.environ.get("MAIN_VIDEO_ID"):
    sid = upload_short_video(yt, os.environ["SHORTS_MP4"], os.environ["MAIN_VIDEO_ID"], 43800, 6, "2026-12-16",
        short_title=os.environ["SHORTS_TITLE"],
        description="{main_video_url}\n六成比特幣在虧損，ETF連四天流出，底部到了嗎？完整分析在正片。\n本內容為公開資訊整理，不構成投資建議。\n#Shorts #比特幣 #BTC #幣圈報報",
        tags=["比特幣","BTC","Shorts","幣圈報報"], privacy_status=os.environ.get("YT_PRIVACY_STATUS","public"))
    print(f"::notice title=shorts::{sid}")
    raise SystemExit(0)
skip_shorts = os.environ.get("SKIP_SHORTS") == "true"
res = upload_episode_outputs(
    yt,
    main_video_path=os.environ["MAIN_MP4"],
    thumb_path=os.environ["THUMB_PATH"],
    main_title=os.environ["MAIN_TITLE"],
    main_description=os.environ["MAIN_DESCRIPTION"],
    tags=["比特幣","BTC","加密貨幣","ETF","老莫分析","幣圈報報"],
    show_dca=False, cur_p=43800, btc_pct=-2.7, fng_num=6,
    is_test=False, privacy_status=os.environ.get("YT_PRIVACY_STATUS","public"),
    publish_engagement=True,
    engagement_comment="六成比特幣在虧損，你覺得這是底部，還是還沒跌完？留言講你的看法。",
    short_video_path=None if skip_shorts else os.environ["SHORTS_MP4"],
    short_title=os.environ["SHORTS_TITLE"],
    short_description="{main_video_url}\n六成比特幣在虧損，ETF連四天流出，底部到了嗎？完整分析在正片。\n本內容為公開資訊整理，不構成投資建議。\n#Shorts #比特幣 #BTC #幣圈報報",
    short_tags=["比特幣","BTC","Shorts","幣圈報報"],
)
print("RESULT", res)
unlist_id = os.environ.get("UNLIST_VIDEO_ID", "")
if unlist_id and res.get("main_video_id") and unlist_id != res["main_video_id"]:
    yt.videos().update(part="status", body={"id": unlist_id, "status": {"privacyStatus": "unlisted", "selfDeclaredMadeForKids": False}}).execute()
    print(f"::notice title=unlisted_old::{unlist_id}")
with open(os.environ.get("GITHUB_STEP_SUMMARY","/dev/null"),"a") as f:
    f.write(f"主片 https://www.youtube.com/watch?v={res['main_video_id']}\nShorts https://youtube.com/shorts/{res.get('short_video_id')}\n")
