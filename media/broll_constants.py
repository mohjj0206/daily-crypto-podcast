"""Shared constants for B-roll provenance and visual relevance reports."""

import json
import os

METADATA_RELEVANCE_METHOD = "Narration scene-concept relevance v2; OpenCLIP visual gate"
VISUAL_SCORE_METHOD = "OpenCLIP ViT-B-32 laion2b_s34b_b79k; 3 sampled frames; expanded scene prompts"
VISUAL_ACCEPTANCE_THRESHOLD = 0.22
PIXABAY_LICENSE_URL = "https://pixabay.com/service/license/"

# ── 被拒素材黑名單種子（2026-12-13 第五輪，run 49108840641／49093969374）──
# 驗收已拒絕、不得再選用的素材。種子寫進程式碼、隨 repo 走，是黑名單的
# 底線；執行期 record_broll_rejected() 寫入的 assets/broll_history.json
# 只是執行期累積（Actions cache 回存，test-mode 不回存），不能只靠它。
#
# 收錄原則：只收「已上片、驗收判無關」的資產——亦即 manifest 中
# visual_relevance.accepted=false 的已選資產，加上舊門檻 0.205 下被接受、
# 統一門檻 0.22 下應被拒、且同樣已上片的資產。僅被篩過、從未上片的候選
# 不收：它們可能換個查詢就合用（例如主機板／CPU／鍵盤片段是合法的電腦
# 硬體素材，只是被「hardware wallet close up」誤配），統一門檻本身就
# 會在選材時擋下它們；全域黑名單收了反而誤殺合法用途。
# 同一支影片會以兩種身分出現（新搜到的 Pixabay ID、已收錄的
# library:<asset_key>），兩種身分都要列，只列一種下輪又會被選上。
BROLL_REJECTED_SEEDS = (
    # Ledger 段喝咖啡片段（run 49065438435 第 8 頁，B 輪已拒又重選）。
    "1797135822607",
    "reel_horizontal_1797135822607_5",
    # run 49093969374 驗收拒絕（VERDICT 項目 4／11）。
    # slide 12 控制室綠幕佔位框（未去背 chroma-key，513–546s 循環兩次）。
    "99048",
    "db39a36d46e622e0bb54fb35cffe444b",
    # slide 13 手寫「ADVERTISING MARKET SALES PROMOTION」黑板。
    "22134",
    "d9f2b7d46d6ee0cf4233bf98c74df1f9",
    # slide 13／14 手寫「PLAN／PLA」黑板。
    "22130",
    "e81826e87256db2792fe5e0a5f86f89d",
    # slide 11 園藝 staking 照片（紅繩綁木頭）：園藝的 staking，不是加密質押。
    "2448146",
    "pixabay-image:photo:2448146",
    # run 49093969374＋49108840641 兩輪 manifest 皆 visual_relevance
    # accepted=false（已上片 28s／輪），且第二輪原分數重選：
    # 黑背心女子交易桌肩頸特寫（F&G 段 105／117／120s；ipad／imac／
    # tablet／monitor，Pixabay 2988）。
    "2988",
    "pixabay:2988:horizontal",
    "14747d8f2a7127d13daaadc22e65cd53",
    # 558s 柏油／水泥地面（DeFi 段；銀色 3D 幣堆＋concrete 特寫），
    # 口播講 Coinbase 執行長 Armstrong——完全無關。
    "4cc5edaf03a0cddbe1f6fe41a40c1e86",
    # 伺服器線材／網路交換器（Ledger 段誤配）。
    "eb5c20d2b27469e3458731eb9a4fbe12",
    # run 49108840641 manifest accepted=false（單輪新增）：
    # 1225e0af 財經通用畫面（Pixabay 349086；0.214，bitcoin bond market）。
    "349086",
    "pixabay:349086:horizontal",
    "1225e0afb8766c3b3ad5941c2719c280",
    # 0192c999 交易員男子（0.2135，financial market chart）。
    "0192c9997e1a44488aba9bf10f842e7f",
    # e3b806d2 辦公室／電腦桌（0.1933；舊門檻 0.205 留下的分數）。
    "e3b806d237d1b4fc337b619d93a658ae",
    # 7dd81112 打字／鍵盤（0.2045，quantum computing cybersecurity）。
    "7dd81112c9fa7e05e79811e5ad7e837a",
    # run 49093969374 manifest accepted=false（該輪新增，第五輪未再出現）：
    # 0d4a74c3 學術／腦力激盪（0.2171）。
    "0d4a74c329669433d8ae35de0ab0dc23",
    # cb00164e satoshi nakamoto（0.1872，blockchain finance）。
    "cb00164e7e50297dad0dd067f4ef556a",
    # 舊門檻 0.205 下被接受、統一門檻 0.22 下應被拒、且已上片的資產
    # （0.214 被拒、0.2061 卻通過的矛盾來源；persisted screening 沿用
    # 舊 threshold 0.205／frame 0.18）：
    # e70c77d0／47fedb0a／eea0d3df 辦公室交易桌（0.2061／0.2085／0.21）。
    "e70c77d03f74cf4956285afe0934985e",
    "47fedb0a06c53d37f41897c4b4338fa1",
    "eea0d3df860c73df4a72a2e39f203b90",
    # c0c5e20d 女子臉部大特寫「stress, woman, face, depression…」
    # （0.2147，trader emotion；ETH ETF 段 210／222／234s）。
    "c0c5e20d255dadeedf2149d1db745cfa",
)


def _broll_history_path():
    return os.path.join("assets", "broll_history.json")


_rejected_ids_cache = {"signature": None, "ids": frozenset(BROLL_REJECTED_SEEDS)}


def load_rejected_asset_ids():
    """黑名單全集：code 種子 ＋ 執行期 broll_history.json 的累積。

    以 history 檔的 (絕對路徑, mtime, size) 做快取失效：執行期新拒絕
    寫檔後，下一次讀取自動重載；檔不存在時只有種子。路徑進簽名是為
    了測試：不同 tmp 目錄的 history 檔可能有相同的 mtime／size。
    """
    path = _broll_history_path()
    try:
        stat = os.stat(path)
        signature = (os.path.abspath(path), stat.st_mtime_ns, stat.st_size)
    except OSError:
        signature = None
    cached = _rejected_ids_cache
    if cached["signature"] == signature and signature is not None:
        return cached["ids"]
    ids = {str(value) for value in BROLL_REJECTED_SEEDS}
    if signature is not None:
        try:
            with open(path, "r", encoding="utf-8") as handle:
                payload = json.load(handle)
            rejected = payload.get("rejected_asset_ids", []) if isinstance(payload, dict) else []
            ids.update(str(value) for value in rejected if str(value).strip())
        except (OSError, ValueError, TypeError):
            pass
    result = frozenset(ids)
    cached["signature"] = signature
    cached["ids"] = result
    return result


def is_rejected_asset(asset_id=None, source_url=None, local_file=None):
    """任一識別（Pixabay ID、來源 URL、本地檔名）命中黑名單即視為已拒絕。

    比對時同時認完整字串與檔名／去副檔名；種子裡的短 ID（如 "2988"）
    以子字串比對，覆蓋 "pixabay:2988:horizontal" 這類來源 ID 寫法。
    """
    rejected = load_rejected_asset_ids()
    candidates = []
    for value in (asset_id, source_url, local_file):
        text = str(value or "").strip()
        if text:
            candidates.append(text)
            candidates.append(os.path.basename(text))
            candidates.append(os.path.splitext(os.path.basename(text))[0])
    for candidate in candidates:
        if candidate in rejected:
            return True
        for entry in rejected:
            if entry and entry in candidate:
                return True
    return False
