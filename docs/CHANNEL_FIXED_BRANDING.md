# 固定片頭／片尾品牌規範（2026-12-22 頻道主要求）

- 之後每一支**新的長片**都要保留頻道固定片頭（`info.mp4` 品牌動畫＋`info.mp3` 招牌片頭音樂）與固定片尾音樂（`outro.mp3`）。已上線的影片不動。
- 片頭位置：開頭先放 5～12 秒冷開場鉤子（完整句子，不切半句），接著插入 10 秒品牌片頭，再接回正文。Shorts 不加片頭。
- 共用模組：`video_engine_v2/channel_branding.py`
  - 在長片 builder 內，主音軌 wav 與各 beat 片段都完成後、串接之前呼叫：
    `seg_paths, master_wav, chapters, audit = apply_brand_intro_to_master(seg_paths, beats, beat_frames, master_wav, work_dir, chapters=chapters, outro_frames=...)`
  - `seg_paths` 可以尾端帶片尾片段；品牌片頭會插在鉤子之後，片尾仍保留在最後。章節時間會自動往後平移 10 秒。
  - 成品 QA 用 `verify_brand_presence(final_mp4, audit["brand_intro_start"])` 確認品牌片頭音樂真的在該時間窗出現。
- 品牌片頭以動作補幀轉成 30fps，並用正放＋倒放延伸到 10 秒，避免循環跳接；`info.mp3` 開頭約 0.59 秒靜音會自動裁掉。
