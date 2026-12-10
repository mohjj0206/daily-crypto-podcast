"""Build the reusable Book Deep Dive intro/outro MP4 assets without rendering an episode."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from media.book_deep_dive_branding import render_brand_assets


def main() -> int:
    result = render_brand_assets(ROOT)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
