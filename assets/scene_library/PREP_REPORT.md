# PREP_REPORT — scene_library 素材 prep 報告（2026-12-14）

事前備好、render 只組裝。全部素材抽幀（影片 15/50/85% 三幀）目視確認：主題相關、無浮水印、無黑畫面、亮度正常。
影片已裁切到可用區間重編碼（libx264 crf 22、無音軌、1080p，曼哈頓空拍保留來源 720p）；照片最長邊 ≤1920px。
keywords/entities 依 planner 實測門檻（實體 +10、關鍵字 +3~6、門檻 6）補滿旁白常用詞與同義詞，只掛與主題真的相關的詞。

## 影片（14 段）

| id | 主題 | 授權 | 署名 | 時長/尺寸 | 大小 |
|---|---|---|---|---|---|
| manhattan_aerial | 曼哈頓金融區晨間空拍（自由塔） | CC BY 3.0 | 需要 | 20.0s | 4.1MB |
| trading_screens_heatmap | 交易螢幕牆：美股熱力圖與漲跌數據 | Pexels License | 免 | 20.0s | 5.1MB |
| ticker_board | 行情看板特寫：跳動的價格數字 | Pexels License | 免 | 16.0s | 3.0MB |
| us_capitol_dome | 美國國會大廈穹頂（冬日） | Pexels License | 免 | 18.0s | 15.5MB |
| federal_reserve_dallas | 聯準會達拉斯分行徽章牆面推鏡 | Pexels License | 免 | 8.7s | 6.8MB |
| asic_miner | ASIC 比特幣礦機運轉（風扇特寫） | CC BY-SA 4.0 | 需要 | 16.0s | 19.0MB |
| phone_trading_btc | 手機交易 App：手指滑動比特幣 K 線 | Pexels License | 免 | 15.0s | 4.0MB |
| wall_street_sign | 華爾街路牌特寫（WALL ST） | Coverr License | 免 | 12.0s | 3.9MB |
| wall_street_nyse_street | 華爾街街景：紐約證交所前人潮 | Pexels License | 免 | 20.0s | 7.7MB |
| nyse_columns | 紐約證交所石柱立面仰拍 | Pexels License | 免 | 9.5s | 4.6MB |
| white_house | 白宮南草坪（晴天） | Pexels License | 免 | 18.0s | 31.9MB |
| washington_dc_timelapse | 華府黃昏延時：華盛頓紀念碑與潮汐湖 | Coverr License | 免 | 11.0s | 5.3MB |
| server_room | 伺服器機房機櫃走道 | Pexels License | 免 | 18.0s | 6.6MB |
| gold_bars_animation | 金條特寫（3D 動畫，非實拍） | Pexels License | 免 | 11.0s | 42.7MB |

## 照片（14 張）

| id | 主題 | 授權 | 署名 | 時長/尺寸 | 大小 |
|---|---|---|---|---|---|
| michael_saylor_keynote | 麥可·塞勒演講（MicroStrategy World 2013） | CC BY 2.0 | 需要 | 1920x1280 | 0.3MB |
| us_capitol_building | 美國國會大廈全景 | Public domain | 免 | 1920x823 | 0.4MB |
| federal_reserve_eccles_building | 聯準會埃克爾斯大樓 | CC BY-SA 3.0 | 需要 | 1920x1065 | 0.6MB |
| goldman_sachs_200_west_street | 高盛總部大樓（200 West Street） | CC BY 4.0 | 需要 | 1920x863 | 0.5MB |
| charging_bull | 華爾街銅牛與金融區街道 | CC BY-SA 4.0 | 需要 | 1920x1280 | 0.7MB |
| nyse_building | 華爾街路牌與紐約證交所 | CC BY-SA 3.0 | 需要 | 1920x1440 | 0.7MB |
| physical_bitcoin | 手持實體比特幣幣（筆電前） | CC BY 2.0 | 需要 | 1920x1282 | 0.2MB |
| mining_facility | 比特幣礦場內部：整排礦機 | CC BY-SA 4.0 | 需要 | 1920x1440 | 1.1MB |
| cold_wallet_trezor | 冷錢包 Trezor 與實體比特幣幣 | CC BY-SA 3.0 | 需要 | 1920x1198 | 0.5MB |
| sec_headquarters | 美國證券交易委員會（SEC）總部外觀 | CC BY 2.0 | 需要 | 1920x1584 | 1.0MB |
| ethereum_coin | 實體以太幣特寫（歐元硬幣上） | CC BY 2.0 | 需要 | 1920x1277 | 0.5MB |
| gold_vault_nara | 銀行金庫內堆疊的金條（歷史照片） | Public domain | 免 | 1920x1495 | 0.7MB |
| jerome_powell | 聯準會主席鮑爾記者會 | Public domain | 免 | 1920x1280 | 0.3MB |
| vitalik_buterin | 以太坊創辦人 Vitalik Buterin | CC BY 2.0 | 需要 | 1920x1280 | 0.3MB |

**總大小：168.0 MB**（素材檔合計；含 manifest/README/腳本約 168MB，低於 250MB 上限）

## 驗證

`python3 validate_manifest.py` → ALL CHECKS PASSED（28 筆：檔案存在、sha256 相符、ffprobe 可讀、尺寸/時長一致、keywords 非空、subject_box 合法、總大小 <250MB）。
編碼後另抽每段影片中點幀拼圖目視複查，14 段畫面皆正常。

## 淘汰紀錄（抽幀目視後淘汰，未入庫）

| 候選 | 來源 | 淘汰原因 |
|---|---|---|
| Secure Safe Locking（保險箱上鎖） | Pexels 39060937 | 後段是空保險箱內部、畫面暗且空洞，與金庫/金條主題弱 |
| Crypto wallet（EUR 錢包手機鍵盤） | Coverr coverr-crypto-wallet-5213 | 是歐元錢包 App 輸入金額，不是硬體/冷錢包，畫面模糊 |
| New York Stock Exchange 山牆 | Coverr coverr-new-york-stock-exchange-5368 | 與已入庫 NYSE 石柱/街景重複且較暗 |
| Sunrise over US Capitol | Pexels 6133588 | 與已入庫國會穹頂重複，黎明畫面偏暗 |
| 桌面美元鈔票＋單枚比特幣幣 | Pexels 8370141 | 僅 7.6 秒（低於 8 秒下限），且不是 Ledger 硬體錢包 |
| Capitol Rotunda timelapse / Money Museum Chicago | Wikimedia Commons | 前次 prototype 已淘汰：圓頂維修鷹架與旁白不符；聯準會芝加哥外觀僅約 3 秒 |
| 華爾街銅牛（警察前景版） | Wikimedia Commons | 銅牛被警察與路障擋住，主體是警察 |
| 華爾街銅牛（遊客背影版） | Wikimedia Commons | 人群背影佔滿畫面，只看得到牛背 |
| 英格蘭銀行金條（人物手持） | Wikimedia Commons | 人物另一手拿著封面寫 NAZI 的書，不可用 |
| 金條堆（CC0） | Wikimedia Commons | 疑似 3D 渲染圖，改用 NARA 歷史金庫實拍照片 |
| Occupy Wall Street 抗議影片 | Wikimedia Commons | 抗議畫面與一般市場旁白不符 |
| Coverr premium / AI 徽章片段 | Coverr | premium 可能帶浮水印、AI 生成冒充實拍，一律不用 |

## 已知缺口

- **硬體錢包影片**：免費來源找不到合格實拍（Pexels/Coverr 皆無；Ledger 官方影片非免費授權）。冷錢包主題目前由照片 `cold_wallet_trezor` 覆蓋。
- **金條影片**：`gold_bars_animation` 是 Pexels 標示的寫實 3D 動畫、非實拍，title_zh 與 verified_frames 已標明；金庫實拍由照片 `gold_vault_nara`（歷史照片）覆蓋。若不接受動畫 B-roll，planner 可排除此 id。
- **礦場規模影片**：`asic_miner` 是單台礦機特寫，非礦場全景；礦場全景由照片 `mining_facility` 覆蓋。
- **Coverr 作者**：Coverr 搜尋頁不揭露個別作者，creator 記為 Coverr contributor，source_url 為搜尋頁、credit_line 含 slug 可追溯；授權免署名。
- **SEC 照片**無招牌入鏡（玻璃帷幕外觀），靠 entities/keywords 匹配。
- 人物照片僅塞勒、鮑爾、Vitalik；川普、貝萊德 Larry Fink 等未入庫，需要時再 prep。

## Coordinator 整合修正（2026-12-14）
- gold_bars_animation 為 3D 動畫非真實影片，違反真實素材主體原則，已自 manifest 與素材庫移除；黃金主題由金庫實拍照片覆蓋。
