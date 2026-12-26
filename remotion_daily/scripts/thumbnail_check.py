#!/usr/bin/env python3
"""Thumbnail gate: size, dimensions, and title-number truthfulness.

Checks (any failure -> exit 1):
  * file exists, non-empty, <= 2 MB (YouTube thumbnail limit);
  * image is JPEG/PNG/GIF and exactly 1280x720 (parsed from the file
    header with the standard library only -- no Pillow dependency);
  * every number in the metadata JSON title actually appears in the
    timeline narration ``text`` fields. A thumbnail number that the
    script never says is packaging mislabelling (2026-12-26 Daily lesson:
    thumbnail claimed BTC $806, narration said 49,400) and must not ship.

Number matching is format-insensitive: "50,705" in the title matches
"50705" or "50,705" in the text; "2.817" matches "2.8170". Only the
``text`` fields count -- titles/cards inside the timeline do not excuse a
thumbnail number the narration never states.
"""
import argparse, json, re, struct, sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAX_BYTES = 2_000_000  # YouTube thumbnail upload limit (2 MB)
NUMBER_RE = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")


def image_size(path: Path):
    """(format, width, height) from JPEG/PNG/GIF headers, else (None, 0, 0)."""
    data = path.read_bytes()[:262144]
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        w, h = struct.unpack(">II", data[16:24])
        return "png", w, h
    if data[:6] in (b"GIF87a", b"GIF89a") and len(data) >= 10:
        w, h = struct.unpack("<HH", data[6:10])
        return "gif", w, h
    if data[:2] == b"\xff\xd8":  # JPEG: walk segments to a Start-Of-Frame
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            length = struct.unpack(">H", data[i + 2:i + 4])[0]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                          0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                return "jpeg", w, h
            i += 2 + length
    return None, 0, 0


def norm_number(raw: str) -> str:
    try:
        return format(Decimal(raw.replace(",", "")).normalize(), "f")
    except InvalidOperation:
        return raw.replace(",", "")


def numbers_in(text: str) -> list:
    return [norm_number(m) for m in NUMBER_RE.findall(text)]


def metadata_title(meta: dict) -> str:
    if isinstance(meta.get("title"), str):
        return meta["title"]
    snippet = meta.get("snippet")
    if isinstance(snippet, dict) and isinstance(snippet.get("title"), str):
        return snippet["title"]
    return ""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("thumbnail")
    ap.add_argument("--metadata", required=True,
                    help='JSON with {"title": ...} (or {"snippet": {"title": ...}})')
    ap.add_argument("--timeline", default=str(ROOT / "src" / "timeline.json"))
    ap.add_argument("--max-bytes", type=int, default=MAX_BYTES)
    args = ap.parse_args()

    errors = []
    thumb = Path(args.thumbnail)
    if not thumb.is_file():
        print(f"GATE FAIL thumbnail not found: {thumb}", file=sys.stderr)
        return 1
    size = thumb.stat().st_size
    if size == 0:
        errors.append("thumbnail file is empty")
    if size > args.max_bytes:
        errors.append(f"thumbnail {size} bytes > limit {args.max_bytes} bytes")
    fmt, width, height = image_size(thumb)
    if fmt is None:
        errors.append("thumbnail is not a readable JPEG/PNG/GIF")
    elif (width, height) != (1280, 720):
        errors.append(f"thumbnail is {width}x{height}, must be exactly 1280x720")

    meta = json.loads(Path(args.metadata).read_text(encoding="utf-8"))
    title = metadata_title(meta).strip()
    if not title:
        errors.append("metadata JSON has no title")
    items = json.loads(Path(args.timeline).read_text(encoding="utf-8"))
    spoken = set()
    for it in items if isinstance(items, list) else []:
        spoken.update(numbers_in(str(it.get("text", ""))))
    title_numbers = numbers_in(title)
    missing = [n for n in title_numbers if n not in spoken]
    if missing:
        errors.append(
            f"title number(s) {missing} not found in any timeline text "
            f"(title: {title!r}) -- thumbnail must not claim numbers "
            "the narration never says")
    if title and not title_numbers:
        print("WARN title contains no numbers; nothing to cross-check")

    if errors:
        for e in errors:
            print(f"GATE FAIL {e}", file=sys.stderr)
        return 1
    print(f"OK {thumb.name}: {fmt} {width}x{height}, {size} bytes, "
          f"title numbers {title_numbers} all present in timeline text")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
