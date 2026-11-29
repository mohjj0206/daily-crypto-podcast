# 專案規範

1. 所有回覆、文件與程式註解使用台灣繁體中文。
2. 先確認目前分支、工作目錄與遠端差異，再開始修改。
3. 修改只在使用者指定的工作分支進行；禁止自動推送 main、禁止未授權 merge。
4. 禁止使用可能清除未提交資料的廣泛指令，例如 `git clean -fd`、`git reset --hard`、`git checkout -- .`。
5. 修改後執行 py_compile、單元測試與 import smoke test；沒有實際執行的檢查不得標示為通過。
6. 不得清空、重置或覆寫 `CHATGPT.TXT`、研究原稿、DCA 帳本、課程進度、history_db 或使用者素材。
7. 一般整理不得觸發正式製片、TTS、FFmpeg、Playwright 錄製或 YouTube 上傳。
8. 刪除檔案前先搜尋程式、Workflow、設定與動態路徑引用；不確定的人工素材先保留並記錄。
9. Git commit/push 只限使用者明確授權的工作分支；合併 main 需另外取得明確授權。
