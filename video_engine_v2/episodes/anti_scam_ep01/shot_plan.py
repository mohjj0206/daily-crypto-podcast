
# ======================= SHOT PLAN =======================
# Each beat -> list of shots. Shot kinds: host, broll, evidence, steps, pip.
# B-roll and screenshot sources are each used at most once in the main video.
# Host-only shots are reserved for intros, banter, chapter turns, and the close.
# Other former host beats use real B-roll plus an animated VTuber picture-in-picture.

def H(clip, kicker="", headline=""):
    return dict(kind="host", clip=clip, kicker=kicker, headline=headline)

def B(src, kicker="", headline="", ss=0.5):
    return dict(kind="broll", src=src, kicker=kicker, headline=headline, ss=ss)

def P(src, clip, kicker="", headline="", ss=0.4, side="right"):
    return dict(kind="pip", src=src, clip=clip, kicker=kicker, headline=headline, ss=ss, side=side)

def EV(bg, panels, kicker="", title="", note=None, ss=0.5):
    return dict(kind="evidence", bg=bg, panels=panels, kicker=kicker, title=title, note=note or [], ss=ss)

def ST(bg, kicker, title, steps, cols=1, ss=0.5):
    return dict(kind="steps", bg=bg, kicker=kicker, title=title, steps=steps, cols=cols, ss=ss)

PLAN = {
 "b01": [EV("mixkit_39780_messages_arrive_phone", [
          dict(img="user1", crop=(48, 300, 980, 980), bright=1.12, caption="寄件人與恐嚇期限",
               boxes=[(210, 330, 900, 455, 0.5, "陌生 Email 寄件人"), (70, 490, 860, 900, 1.3, "恐嚇期限")]),
          dict(img="user1", crop=(48, 1480, 980, 2140), bright=1.12, caption="異常高額",
               boxes=[(50, 1868, 940, 2070, 2.1, "")]),
        ], kicker="真實截圖", title="蝦皮盜刷十萬五千元？", note=["收到詐騙不用慌張", "先停下來，辨別真偽"])],
 "b02": [H([("dual_dog_warn", 9.60, 0.0), ("dual_dog_explain", None, 0.0)], "收到詐騙不用慌張", "先停下來，辨別真偽")],
 "b03": [H("duo_welcome", "防詐騙宣導")],
 "b04": [H("dual_dog_explain", "收到詐騙不用慌張", "先找到判別的方式辨別真偽")],
 "b05": [EV("mixkit_35366_closeup_person_smartphone", [
          dict(img="user2", crop=(20, 80, 1180, 1100), bright=1.12, caption="陌生寄件人",
               boxes=[(180, 230, 900, 400, 0.6, "陌生電子郵件")]),
          dict(img="user2", crop=(20, 1480, 1160, 2320), bright=1.12, caption="最後要你加 LINE",
               boxes=[(60, 1680, 900, 2060, 1.5, "LINE ID：@577rjvvx")]),
        ], kicker="真實截圖", title="自稱蝦皮購物支援中心", note=["寄件人是陌生電子郵件", "最後要你加 LINE 客服"])],
 "b06": [B("mixkit_23466_phone_with_credit_card", "同一套劇本", "換成 Apple Pay、Apple ID 高額訂閱")],
 "b07": [ST("mixkit_35427_person_mobile_closeup", "第一段", "快速分辨紅旗：先停下來，看四個地方",
          ["看寄件人|是不是陌生 Email 或境外號碼", "看期限|是不是恐嚇你今晚就要處理", "看金額|是不是異常高額的購物卡或訂閱", "看它要你做什麼|是不是要你加 LINE 客服"], cols=2)],
 "b08": [B("mixkit_35410_smartphone_on_table", "紅旗一", "看寄件人：陌生 Email、境外號碼")],
 "b09": [P("mixkit_14669_texting_night", "cat_explain", "紅旗二・看期限", "「請在 2026/12/22 23:59 前完成處理」")],
 "b10": [P("mixkit_4701_worried_man", "dual_dog_warn", "先停下來", "詐騙最怕你冷靜下來")],
 "b11": [P("mixkit_18264_man_transaction_card", "cat_shocked", "紅旗三・看金額", "NT$3,000 × 35 張＝合計 NT$105,000")],
 "b12": [B("mixkit_9070_elderly_online_shopping_card", "工商時報 2026/12/21", "假蝦皮訊息金額：九萬到十二萬元")],
 "b13": [P("mixkit_51124_womans_hands_texting", "cat_explain", "紅旗四・看它要你做什麼", "蝦皮支援官方客服 LINE ID：@577rjvvx")],
 "b14": [EV("mixkit_1814_business_person_devices", [
          dict(img="tfc_official", crop=(20, 0, 2540, 2060),
               boxes=[(40, 150, 1240, 330, 0.6, "LINE ID 為 @shopee"), (1320, 150, 2520, 330, 1.4, "認證盾牌與註明")]),
        ], kicker="台灣事實查核中心", title="官方 LINE 怎麼認", note=["LINE ID 為 @shopee", "有認證盾牌符號及註明"])],
 "b15": [ST("mixkit_46632_hacker_mask_hood", "先停下來，不要慌", "四個紅旗，中一個就先停",
          ["陌生寄件人", "恐嚇期限", "異常高額", "要你加 LINE 客服"], cols=2)],
 "b16": [H("dog_deadpan")],
 "b17": [H("dual_cat_roast")],
 "b18": [H("dual_dog_excited", "訂閱幣圈報報", "新的詐騙手法，第一時間提醒你")],
 "b19": [ST("mixkit_50740_hacker_laptop_side", "第二段", "真實截圖解析：詐騙鏈條五步",
          ["收到訊息", "恐慌", "加入假客服", "話術誘導", "錢被轉走"])],
 "b20": [P("mixkit_22873_woman_checking_texts", "dog_analyze", "第一步・收到訊息", "「其可能為垃圾訊息」")],
 "b21": [P("mixkit_27810_checking_texts_bar", "cat_explain", "第一步・收到訊息", "本人消費：無需操作／非本人授權：申請止付")],
 "b22": [B("mixkit_22970_hacker_dark_room", "第二步・恐慌", "先停下來，不要照著訊息做任何動作")],
 "b23": [P("mixkit_51123_woman_whatsapp", "dual_cat_serious", "第三步・加入假客服", "照著訊息裡的 LINE ID 加入，就是中招的開始")],
 "b24": [EV("mixkit_12823_atm_touchscreen", [
          dict(img="mygopen_shopee", crop=(0, 0, 1999, 1444),
               boxes=[(700, 40, 1320, 200, 0.7, "境外號碼"), (1360, 980, 1960, 1160, 1.6, "LINE ID 每次不同")]),
        ], kicker="MyGoPen 2026/12", title="同一套模板，不同 LINE ID", note=["台灣 Pay 與蝦皮支援中心", "一樣的截止時間", "一樣要你加 LINE"])],
 "b25": [EV("mixkit_21911_atm_machine", [
          dict(img="tfc_shopee", crop=(28, 230, 800, 860), bright=1.05, caption="上半段：異常交易恐嚇",
               boxes=[(40, 250, 760, 360, 0.6, "【蝦皮通知中心】")]),
          dict(img="tfc_shopee", crop=(28, 840, 800, 1455), bright=1.05, caption="下半段：金額與假客服",
               boxes=[(40, 860, 620, 930, 1.3, "總計 NT$90,000"), (40, 1360, 760, 1445, 2.1, "假客服 LINE")]),
        ], kicker="台灣事實查核中心 2026/12/17", title="查證結果：錯誤", note=["蝦皮主要客服管道是 App 內的蝦事通", "不是透過 LINE"])],
 "b26": [EV("mixkit_11549_woman_credit_card_payment", [
          dict(img="cib_apple", crop=(10, 20, 1000, 1120), bright=1.04, caption="陌生信箱寄件人",
               boxes=[(300, 180, 900, 340, 0.5, "陌生 Email")]),
          dict(img="cib_apple", crop=(10, 1050, 1000, 2290), bright=1.04, caption="帳單內容與假 LINE",
               boxes=[(40, 1080, 820, 1220, 1.2, "應付金額 NT$60,000"), (40, 1960, 860, 2260, 2.0, "Apple 支援客服 LINE")]),
        ], kicker="刑事警察局公布", title="Apple 版本", note=["天堂 M 藍鑽", "付款方式授權失敗"])],
 "b27": [EV("mixkit_18297_searching_wallet", [
          dict(img="mygopen_apple", crop=(0, 0, 1254, 663),
               boxes=[(10, 250, 300, 470, 0.8, "禮物卡 NT$90,000")]),
        ], kicker="MyGoPen 2026/12/8", title="冒充 Apple、和欣客運、國泰航空", note=["Apple 版本：禮物卡 3000 元（30 張）", "總計金額：NT$ 90,000"])],
 "b28": [P("mixkit_34241_suit_copying_card", "dual_dog_warn", "第四步・話術誘導", "假客服把你轉給假冒的金融專員")],
 "b29": [ST("mixkit_18304_flipping_dollars", "第四步・話術誘導", "「止付」其實是轉帳",
          ["止付編號｜其實是要你轉入的帳號", "止付密碼｜其實是轉帳金額", "你以為在阻止扣款｜其實正在把錢轉出去"])],
 "b30": [B("mixkit_46994_calculating", "第四步・話術誘導", "要求開啟 LINE 螢幕分享")],
 "b31": [ST("mixkit_49328_police_car_lights", "第五步・錢被轉走", "刑事局案例：短短三天損失五十萬餘元",
          ["假 Apple 帳單異常訊息｜聲稱購買天堂 M，金額六萬元", "加入假 Apple 客服 LINE｜被轉給假冒金融專員", "信用卡預借現金｜向三家銀行辦理，共四十四萬元", "三天損失｜五十萬餘元，還背負債務"], cols=2)],
 "b32": [ST("mixkit_11587_woman_calling_friend", "刑事局提醒", "三句話記住",
          ["交易止付不用轉帳", "帳戶驗證不需要借錢", "金融卡加密更不需要寄卡"])],
 "b33": [B("mixkit_47212_crypto_chart", "同一套劇本", "加密貨幣交易所假客服")],
 "b34": [P("mixkit_47320_password_screen", "dual_dog_warn", "同一個陷阱", "陌生訊息 → LINE → 轉帳或驗證碼")],
 "b35": [H("cat_curious")],
 "b36": [H("duo_roast")],
 "b37": [H("cat_emphasize", "第三段", "不用慌張，自己辨別真偽")],
 "b38": [B("mixkit_21262_person_using_smartphone", "第一招", "自己打開蝦皮 App 查訂單")],
 "b39": [P("mixkit_41638_programmer_phone_desk", "cat_explain", "第一招", "設定 → 自己的名字 → 訂閱項目與購買紀錄")],
 "b40": [EV("mixkit_10444_woman_video_call_phone", [
          dict(img="cathay_compare", crop=(40, 250, 940, 700), caption="官方帳號：已認證",
               boxes=[(250, 330, 760, 540, 0.6, "已認證")]),
          dict(img="cathay_compare", crop=(990, 740, 1900, 1160), caption="假客服：未認證",
               boxes=[(1180, 820, 1520, 1060, 1.4, "未認證")]),
        ], kicker="第二招", title="真的有認證，假的沒有", note=["官方帳號：已認證", "假客服：未認證、好友人數很少"])],
 "b41": [EV("mixkit_35423_phone_drinking_tea", [
          dict(img="shopee_official_contact", bright=1.02),
        ], kicker="蝦皮官方說明中心", title="官方客服管道在這裡", note=["App 內聊聊客服", "自助服務中心", "官方電話真人客服"])],
 "b42": [ST("mixkit_4827_hands_typing_laptop", "第三招", "從源頭減少這類訊息",
          ["打開 iPhone「設定」", "進入「App」→「訊息」", "在「未知的寄件人」開啟「過濾未知的寄件人」"])],
 "b43": [P("mixkit_4915_hands_typing_cell", "cat_explain", "第三招", "不回覆、封鎖、回報垃圾訊息")],
 "b44": [B("scene_phone_trading_btc", "第四招", "有疑問就撥 165")],
 "b45": [EV("mixkit_47413_laptop_online_payment", [
          dict(img="apple_support_contact", bright=1.02),
        ], kicker="Apple 官方支援頁面", title="Apple 沒有 LINE 客服", note=["官方管道：網頁和電話", "還有 Apple 支援 App", "叫你加 LINE 的一定是假的"])],
 "b46": [H("dual_dog_explain", "分享給家人", "多一個人知道，就少一個人受騙")],
 "b47": [H("dual_cat_serious", "第四段", "已經誤踩，也先別慌")],
 "b48": [B("mixkit_18263_counting_coins", "情況一", "已經匯款或轉帳：時間非常關鍵")],
 "b49": [ST("mixkit_23524_separating_money", "情況一・已匯款", "立刻止血",
          ["立刻撥打 165｜說明被騙經過和轉帳時間", "馬上報警｜請警方協助通報銀行圈存止付"])],
 "b50": [P("mixkit_47412_woman_online_payment", "dual_dog_warn", "情況一・已匯款", "用卡片背面或官方 App 裡的銀行電話")],
 "b51": [B("scene_server_room", "保存證據", "詐騙訊息、LINE 對話、轉帳紀錄")],
 "b52": [ST("mixkit_4208_elevator_floors", "情況二", "已提供帳密、驗證碼或卡號",
          ["立刻聯絡銀行掛失停卡", "更改相關帳號的密碼"])],
 "b53": [P("mixkit_32136_woman_purchase_online", "cat_explain", "情況二", "登出所有裝置、開啟兩步驟驗證、移除遠端控制 App")],
 "b54": [P("mixkit_4727_police_talking_woman", "dual_dog_warn", "小心二次詐騙", "只找 165、警察與卡片背面的銀行電話")],
 "b55": [ST("scene_trading_screens_heatmap", "止血四步驟", "照順序做",
          ["停止繼續操作", "撥 165 並報警", "聯絡自己的銀行", "保存證據並檢查手機"], cols=2)],
 "b56": [ST("scene_ticker_board", "收到詐騙不用慌張", "先停下來，辨別真偽",
          ["看寄件人", "看期限", "看金額", "看它要你加誰"], cols=2)],
 "b57": [H("duo_welcome", "訂閱並分享", "防詐騙宣導會持續更新")],
 "b58": [H("dual_dog_excited")],
 "b59": [H([("duo_welcome", 6.90, 0.0), ("duo_wave", None, 2.20)], "收到詐騙不用慌張", "先停下來，辨別真偽")],
}
