"""Static-image background removal (rembg), fail-safe.

Opt-in post-processing for thumbnails / host cutouts. The caller keeps the
original image whenever anything goes wrong: rembg missing, model download
failed, bad edge quality, or any exception. This module never raises for
those cases and never touches the thumbnail layout code itself -- it is a
post step the caller applies to an already-rendered image.

Toggle (default ON, one flag turns it off):
    DCP_REMBG_ENABLED=0 / false / no / off
or pass enabled=False to remove_background().
"""
import os

from PIL import Image

_ENV_FLAG = "DCP_REMBG_ENABLED"
# Pinned to u2net on purpose: rembg >= 2.0 defaults to the bria-rmbg model,
# a ~1 GB download that also needs ~1 GB RAM at inference time (this VM
# OOM-killed it). u2net is ~170 MB and runs on CPU here.
_DEFAULT_MODEL = "u2net"
# A mask that is mostly semi-transparent is garbage (no clean subject edge);
# treat it as a failure and keep the original.
_MAX_SEMI_TRANSPARENT_RATIO = 0.5


def is_enabled(explicit=None):
    """Return True unless explicitly disabled by parameter or env flag."""
    if explicit is not None:
        return bool(explicit)
    return str(os.environ.get(_ENV_FLAG, "true")).strip().lower() not in {
        "0",
        "false",
        "no",
        "off",
    }


def _load_session(model=_DEFAULT_MODEL):
    """Lazily import rembg and build a session.

    Returns (session, error). error is None on success. Importing rembg here
    (not at module import) keeps the whole pipeline working on machines
    without rembg installed.
    """
    try:
        from rembg import new_session
    except Exception as exc:  # noqa: BLE001 - any import failure is a fallback
        return None, "rembg not installed: %s" % exc
    try:
        return new_session(model), None
    except Exception as exc:  # noqa: BLE001 - model download / init failure
        return None, "rembg session init failed (%s): %s" % (model, exc)


def alpha_stats(image):
    """Summarise an RGBA image's alpha channel.

    Returns {"opaque": n, "transparent": n, "semi": n,
             "semi_ratio": float}. semi_ratio is the share of pixels that are
    neither fully opaque nor fully transparent -- high values mean a noisy
    mask (typical failure mode on fur / hair edges).
    """
    if image.mode != "RGBA":
        image = image.convert("RGBA")
    alpha = image.getchannel("A")
    hist = alpha.histogram()
    total = max(1, sum(hist))
    opaque = sum(hist[255:])
    transparent = sum(hist[:1])
    semi = total - opaque - transparent
    return {
        "opaque": opaque,
        "transparent": transparent,
        "semi": semi,
        "semi_ratio": semi / total,
    }


def remove_background(input_path, output_path=None, *, enabled=None,
                      model=_DEFAULT_MODEL, session=None):
    """Remove the background of a static image.

    Returns a dict:
        {"ok": bool, "changed": bool, "output": str, "reason": str,
         "engine": "rembg" | "none", "alpha": {...} | None}
    On any failure ok is False, changed is False and output is the input
    path, so the caller simply keeps the original file. Never raises for
    missing dependency / model / bad image content.
    """
    result = {
        "ok": False,
        "changed": False,
        "output": str(input_path),
        "reason": "",
        "engine": "none",
        "alpha": None,
    }
    if not is_enabled(enabled):
        result["reason"] = "disabled"
        return result
    try:
        image = Image.open(input_path)
        image.load()
    except Exception as exc:  # noqa: BLE001 - unreadable input is a fallback
        result["reason"] = "cannot open input: %s" % exc
        return result
    if image.mode == "P":
        image = image.convert("RGBA")
    elif image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGB")

    own_session = session is None
    if own_session:
        session, error = _load_session(model)
        if session is None:
            result["reason"] = error
            print("[background_removal] %s; keeping original %s" % (error, input_path))
            return result
    try:
        from rembg import remove as rembg_remove

        out = rembg_remove(image, session=session)
    except Exception as exc:  # noqa: BLE001 - any inference failure is a fallback
        result["reason"] = "rembg inference failed: %s" % exc
        print("[background_removal] %s; keeping original %s" % (result["reason"], input_path))
        return result
    if out.mode != "RGBA":
        out = out.convert("RGBA")
    stats = alpha_stats(out)
    result["alpha"] = stats
    if stats["semi_ratio"] > _MAX_SEMI_TRANSPARENT_RATIO:
        result["reason"] = (
            "mask too noisy (semi-transparent ratio %.2f)" % stats["semi_ratio"]
        )
        print("[background_removal] %s; keeping original %s" % (result["reason"], input_path))
        return result
    if stats["transparent"] == 0:
        result["reason"] = "no background detected (nothing removed)"
        print("[background_removal] %s; keeping original %s" % (result["reason"], input_path))
        return result

    target = output_path or input_path
    try:
        out.save(target)
    except Exception as exc:  # noqa: BLE001 - unwritable output is a fallback
        result["reason"] = "cannot write output: %s" % exc
        return result
    result.update({"ok": True, "changed": True, "output": str(target),
                   "engine": "rembg", "reason": "ok"})
    return result


def process_thumbnail_cutout(image_path, output_path=None, **kwargs):
    """Opt-in post step for a rendered thumbnail / host cutout.

    Call this AFTER the thumbnail layout is rendered, before upload.
    Same fail-safe contract as remove_background: on failure the original
    file is kept and the returned dict explains why.
    """
    return remove_background(image_path, output_path, **kwargs)
