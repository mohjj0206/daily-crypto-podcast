"""影片 ID 系統 + 素材使用帳本（Mo 2026-12-18）。

每支影片獨立 ID：VID-YYYYMMDD-<型態碼>-<序號3碼>
型態：daily 日報 / shorts 短影音 / book 好書深潛 / meow 喵懂幣圈 /
tutorial 教學 / laomo 老莫 / story 專題。
登錄檔 assets/video_registry.json；使用帳本
assets/asset_usage_ledger.json 記錄 影片ID <-> 素材ID 對應，
可分析常命中/未使用/跨片共用素材。寫入失敗不擋片（best-effort）。
"""
from __future__ import annotations
import collections, json, os
from datetime import datetime, timezone

VIDEO_TYPES={"daily":"日報","shorts":"短影音","book":"好書深潛","meow":"喵懂幣圈",
 "tutorial":"教學","laomo":"老莫","story":"專題"}
TYPE_CODES={"daily":"DAILY","shorts":"SHORT","book":"BOOK","meow":"MEOW",
 "tutorial":"TUT","laomo":"LAOMO","story":"STORY"}
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGISTRY=os.path.join(ROOT,"assets","video_registry.json")
LEDGER=os.path.join(ROOT,"assets","asset_usage_ledger.json")

def _load(path,default):
    try:
        with open(path,encoding="utf-8") as f: return json.load(f)
    except (OSError,ValueError): return default
def _save(path,data):
    os.makedirs(os.path.dirname(path),exist_ok=True)
    tmp=path+".tmp"
    with open(tmp,"w",encoding="utf-8") as f: json.dump(data,f,ensure_ascii=False,indent=2)
    os.replace(tmp,path)
def _now(): return datetime.now(timezone.utc).isoformat(timespec="seconds")

def register_video(video_type,title="",youtube_id="",date=None,registry_path=None):
    """登記影片並回傳 video_id；同 youtube_id 重複登記回既有 ID。"""
    vt=video_type if video_type in VIDEO_TYPES else "story"
    path=registry_path or REGISTRY
    reg=_load(path,{"schema_version":1,"videos":[]})
    videos=reg.setdefault("videos",[])
    if youtube_id:
        for v in videos:
            if v.get("youtube_id")==youtube_id: return v["video_id"]
    day=(date or datetime.now().strftime("%Y%m%d")).replace("-","")
    code=TYPE_CODES[vt]
    seq=sum(1 for v in videos if str(v.get("video_id","")).startswith(f"VID-{day}-{code}-"))+1
    vid=f"VID-{day}-{code}-{seq:03d}"
    videos.append({"video_id":vid,"type":vt,"type_zh":VIDEO_TYPES[vt],
      "title":title,"youtube_id":youtube_id,"registered_at":_now()})
    _save(path,reg)
    return vid

def current_video_id():
    """製片流程以環境變數帶入；未設時回空字串（不擋片）。"""
    return os.environ.get("VIDEO_ID","").strip()

def record_asset_usage(asset_id,video_id=None,video_type="",ledger_path=None):
    if not asset_id: return False
    vid=video_id or current_video_id()
    if not vid: return False
    path=ledger_path or LEDGER
    try:
        led=_load(path,{"schema_version":1,"usage":[]})
        led.setdefault("usage",[]).append({"video_id":vid,
          "video_type":video_type or os.environ.get("VIDEO_TYPE",""),
          "asset_id":asset_id,"used_at":_now()})
        _save(path,led); return True
    except OSError:
        return False

def analyze(ledger_path=None,all_asset_ids=None):
    led=_load(ledger_path or LEDGER,{"usage":[]})
    usage=led.get("usage") or []
    per_asset=collections.Counter(u["asset_id"] for u in usage)
    per_video=collections.defaultdict(set)
    asset_videos=collections.defaultdict(set)
    for u in usage:
        per_video[u["video_id"]].add(u["asset_id"])
        asset_videos[u["asset_id"]].add(u["video_id"])
    return {
      "total_uses":len(usage),
      "videos_tracked":len(per_video),
      "most_used":per_asset.most_common(20),
      "shared_assets":{a:sorted(v) for a,v in asset_videos.items() if len(v)>1},
      "unused_assets":sorted(set(all_asset_ids or [])-set(per_asset)),
      "per_video_asset_count":{v:len(a) for v,a in sorted(per_video.items())},
    }
