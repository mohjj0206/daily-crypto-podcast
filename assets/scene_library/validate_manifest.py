#!/usr/bin/env python3
"""Validate assets/scene_library/manifest.json against the files on disk.

Checks: every asset file exists, sha256 matches, videos are ffprobe-readable
with matching dimensions/duration, photos open with matching dimensions,
keywords non-empty, subject_box well-formed. Exit 1 on any failure.
"""
import hashlib
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    with open(os.path.join(HERE, "manifest.json"), encoding="utf-8") as f:
        manifest = json.load(f)
    assert manifest.get("schema_version") == 1, "schema_version must be 1"
    assets = manifest["assets"]
    errors, total = [], 0
    ids = set()
    for a in assets:
        aid = a.get("id", "?")
        if aid in ids:
            errors.append(f"{aid}: duplicate id")
        ids.add(aid)
        path = os.path.join(HERE, a["file"])
        if not os.path.isfile(path):
            errors.append(f"{aid}: missing file {a['file']}")
            continue
        total += os.path.getsize(path)
        if sha256(path) != a["sha256"]:
            errors.append(f"{aid}: sha256 mismatch")
        if not a.get("keywords"):
            errors.append(f"{aid}: keywords empty")
        if not isinstance(a.get("entities"), list):
            errors.append(f"{aid}: entities must be a list")
        box = a.get("subject_box")
        if box is not None and not (
            len(box) == 4 and all(0 <= v <= 1 for v in box)
            and box[0] < box[2] and box[1] < box[3]
        ):
            errors.append(f"{aid}: bad subject_box {box}")
        if a.get("text_safe_side") not in ("left", "right", "top", "bottom"):
            errors.append(f"{aid}: bad text_safe_side")
        for field in ("title_zh", "source_url", "creator", "license",
                      "license_url", "credit_line", "verified_frames"):
            if not a.get(field):
                errors.append(f"{aid}: missing {field}")
        if a["type"] == "video":
            try:
                out = subprocess.check_output(
                    ["ffprobe", "-v", "error", "-select_streams", "v:0",
                     "-show_entries", "stream=width,height,codec_name",
                     "-show_entries", "format=duration", "-of", "json", path],
                    stderr=subprocess.STDOUT)
                d = json.loads(out)
                s = d["streams"][0]
                if (s["width"], s["height"]) != (a["width"], a["height"]):
                    errors.append(f"{aid}: size {s['width']}x{s['height']} != manifest")
                if abs(float(d["format"]["duration"]) - a["duration_sec"]) > 0.6:
                    errors.append(f"{aid}: duration mismatch")
                rng = a.get("usable_range_sec") or []
                if len(rng) != 2 or rng[1] - rng[0] < 8:
                    errors.append(f"{aid}: usable range < 8s: {rng}")
            except Exception as e:  # noqa: BLE001
                errors.append(f"{aid}: ffprobe failed: {e}")
        elif a["type"] == "photo":
            try:
                from PIL import Image
                im = Image.open(path)
                im.verify()
                im = Image.open(path)
                if (im.width, im.height) != (a["width"], a["height"]):
                    errors.append(f"{aid}: photo size mismatch")
                if max(im.size) > 1920:
                    errors.append(f"{aid}: photo longest side > 1920")
            except Exception as e:  # noqa: BLE001
                errors.append(f"{aid}: photo unreadable: {e}")
        else:
            errors.append(f"{aid}: unknown type {a['type']}")

    videos = sum(1 for a in assets if a["type"] == "video")
    photos = sum(1 for a in assets if a["type"] == "photo")
    print(f"assets: {len(assets)} ({videos} videos, {photos} photos)")
    print(f"total size: {total / 1e6:.1f} MB")
    if total > 250e6:
        errors.append(f"total size {total / 1e6:.1f} MB exceeds 250 MB budget")
    if errors:
        print("FAILED:")
        for e in errors:
            print(" -", e)
        return 1
    print("ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
