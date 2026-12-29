"""素材庫盤點（Mo 2026-12-28）：採集 run 結束與手動執行，
輸出 assets/library_stats.json（總支數/分類/本週新增/帳本）。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from media.material_ledger import write_library_stats

if __name__ == "__main__":
    write_library_stats(Path(__file__).resolve().parents[1])
