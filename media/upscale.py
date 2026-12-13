"""Static-image upscaling to 1080p (Real-ESRGAN, PIL fallback), fail-safe.

Prep-time only: call this while preparing materials, never inside the
render. Real-ESRGAN on a CPU-only runner is slow, so the module enforces a
hard per-video cap (MAX_IMAGES_PER_VIDEO) and a wall-clock timeout; on any
failure or timeout it returns the original image unchanged.

Engines, in order:
    1. Real-ESRGAN (realesrgan package, x4plus model) -- best quality.
    2. PIL Lanczos resize -- degraded fallback, clearly labelled in the
       result so nobody mistakes it for Real-ESRGAN output.
    3. Original image -- when both fail.

Toggle (default ON, one flag turns it off):
    DCP_UPSCALE_ENABLED=0 / false / no / off
or pass enabled=False to upscale_image().
"""
import os
import time
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

_ENV_FLAG = "DCP_UPSCALE_ENABLED"
MAX_IMAGES_PER_VIDEO = 3
TARGET_HEIGHT = 1080
DEFAULT_TIMEOUT_S = 240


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


class UpscaleBudget:
    """Per-video hard cap on upscaled images (Mo: at most 3 per video)."""

    def __init__(self, max_images=MAX_IMAGES_PER_VIDEO):
        self.max_images = int(max_images)
        self.used = 0

    def try_claim(self):
        """Claim one slot. Returns False when the budget is exhausted."""
        if self.used >= self.max_images:
            return False
        self.used += 1
        return True


def is_eligible_for_upscale(image_path, *, full_frame):
    """Only low-res stills that will be shown full-frame qualify.

    Returns (eligible, reason). Anything already >= 1080p, or not shown
    full-frame, is not worth the CPU time.
    """
    if not full_frame:
        return False, "not shown full-frame"
    try:
        with Image.open(image_path) as image:
            width, height = image.size
    except Exception as exc:  # noqa: BLE001 - unreadable input is not eligible
        return False, "cannot open input: %s" % exc
    if height >= TARGET_HEIGHT and width >= 1920:
        return False, "already >= 1080p (%dx%d)" % (width, height)
    return True, "ok (%dx%d -> 1080p)" % (width, height)


def _upscale_pil(image, target_height=TARGET_HEIGHT):
    """Lanczos resize to target height, preserving aspect ratio."""
    width, height = image.size
    if height >= target_height:
        return image
    scale = target_height / float(height)
    return image.resize(
        (max(1, round(width * scale)), target_height), Image.LANCZOS
    )


def _artifact_score(original, upscaled):
    """How much detail the upscaler invented, as a 0..1 informational score.

    Downscales the upscaled image back to the original size and measures the
    mean absolute difference from the original. A high score means the
    upscaler added a lot (sharpening or hallucinated texture). This never
    blocks anything -- it is reported so a human can eyeball suspicious
    outputs. Text / graphics with hard edges score higher than photos.
    """
    import numpy as np

    small = upscaled.resize(original.size, Image.LANCZOS)
    a = np.asarray(original.convert("RGB"), dtype=np.float32)
    b = np.asarray(small.convert("RGB"), dtype=np.float32)
    return float(abs(a - b).mean() / 255.0)


def _upscale_realesrgan(image, timeout_s):
    """Run Real-ESRGAN (x4plus) on a PIL image, bounded by timeout_s.

    Returns (image_or_None, error_or_None). The inference runs in a worker
    thread so a slow CPU cannot hang the caller past timeout_s; if it times
    out the caller falls back and the thread is left to finish harmlessly.
    """
    try:
        import torch
        from basicsr.archs.rrdbnet_arch import RRDBNet
        from realesrgan import RealESRGANer
    except Exception as exc:  # noqa: BLE001 - missing optional dependency
        return None, "realesrgan not installed: %s" % exc

    def _run():
        model = RRDBNet(
            num_in_ch=3, num_out_ch=3, num_feat=64,
            num_block=23, num_grow_ch=32, scale=4,
        )
        upsampler = RealESRGANer(
            scale=4,
            model_path=(
                "https://github.com/xinntao/Real-ESRGAN/releases/download/"
                "v0.1.0/RealESRGAN_x4plus.pth"
            ),
            model=model,
            tile=400,
            tile_pad=10,
            pre_pad=0,
            half=False,
            device="cpu",
        )
        import numpy as np

        out, _ = upsampler.enhance(np.asarray(image.convert("RGB")))
        return Image.fromarray(out)

    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(_run)
            return future.result(timeout=timeout_s), None
    except Exception as exc:  # noqa: BLE001 - timeout or inference failure
        return None, "realesrgan failed: %s" % exc


def upscale_image(input_path, output_path=None, *, enabled=None,
                  budget=None, full_frame=True,
                  timeout_s=DEFAULT_TIMEOUT_S):
    """Upscale a static image to 1080p height.

    Returns a dict:
        {"ok": bool, "changed": bool, "output": str, "reason": str,
         "engine": "realesrgan" | "pil_lanczos" | "none",
         "artifact_score": float | None, "elapsed_s": float}
    On any failure ok is False, changed is False and output is the input
    path, so the caller keeps the original file. Never raises for missing
    dependency / timeout / bad input.
    """
    started = time.time()
    result = {
        "ok": False,
        "changed": False,
        "output": str(input_path),
        "reason": "",
        "engine": "none",
        "artifact_score": None,
        "elapsed_s": 0.0,
    }
    if not is_enabled(enabled):
        result["reason"] = "disabled"
        result["elapsed_s"] = time.time() - started
        return result
    if budget is not None and not budget.try_claim():
        result["reason"] = "per-video budget exhausted (max %d)" % budget.max_images
        result["elapsed_s"] = time.time() - started
        return result
    eligible, reason = is_eligible_for_upscale(input_path, full_frame=full_frame)
    if not eligible:
        result["reason"] = "not eligible: %s" % reason
        result["elapsed_s"] = time.time() - started
        return result
    try:
        image = Image.open(input_path)
        image.load()
    except Exception as exc:  # noqa: BLE001 - unreadable input is a fallback
        result["reason"] = "cannot open input: %s" % exc
        result["elapsed_s"] = time.time() - started
        return result
    if image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGB")

    upscaled, error = _upscale_realesrgan(image, timeout_s)
    engine = "realesrgan"
    if upscaled is None:
        print("[upscale] %s; falling back to PIL Lanczos for %s" % (error, input_path))
        upscaled = _upscale_pil(image)
        engine = "pil_lanczos"
    if upscaled.height != TARGET_HEIGHT:
        # Real-ESRGAN x4 on a small still can still land below 1080p
        # (e.g. 320x180 -> 1280x720); finish with Lanczos so the output is
        # always exactly 1080p high, whatever the engine did.
        upscaled = upscaled.resize(
            (round(upscaled.width * TARGET_HEIGHT / upscaled.height), TARGET_HEIGHT),
            Image.LANCZOS,
        )
    try:
        result["artifact_score"] = _artifact_score(image, upscaled)
    except Exception:  # noqa: BLE001 - score is informational only
        result["artifact_score"] = None
    if result["artifact_score"] is not None and result["artifact_score"] > 0.08:
        print(
            "[upscale] high invented-detail score %.3f for %s "
            "(%s); eyeball the output before using it"
            % (result["artifact_score"], input_path, engine)
        )

    target = output_path or input_path
    try:
        upscaled.save(target)
    except Exception as exc:  # noqa: BLE001 - unwritable output is a fallback
        result["reason"] = "cannot write output: %s" % exc
        result["elapsed_s"] = time.time() - started
        return result
    result.update({"ok": True, "changed": True, "output": str(target),
                   "engine": engine, "reason": "ok",
                   "elapsed_s": time.time() - started})
    return result
