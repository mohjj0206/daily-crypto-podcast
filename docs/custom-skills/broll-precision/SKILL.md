# B-roll Precision Skill
輸入一句旁白，輸出精確相關 B-roll。程式：repo `scripts/broll_skill.py`（Hub §30 技巧96-107）。
流程：decompose_keywords 拆四維+否定 → 素材池 pick_broll_candidates（>=3分）→ 池內無才 build_multilingual_queries 中/英/日分層外找 → rank_external_hits 精確排序（>=3）→ accumulate_pool 入池累積去重 → declare_broll builder宣告即時複驗 → quality_gate 複驗。
鐵則：主體0命中封頂2擋湊幕、泛用標籤不計分、同義詞多語正規化、B-roll永不當證據、標示§29四分法、同素材一次、動態>=70%。
