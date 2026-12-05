"""Shared layout constants for YouTube Shorts' mobile UI-safe composition."""

SHORTS_SUBTITLE_BASELINE_RATIO = 0.78


def shorts_subtitle_baseline_y(frame_height):
    """Place captions above the lower platform-control overlay area."""
    height = int(frame_height)
    if height <= 0:
        raise ValueError("Shorts frame height must be positive.")
    return int(round(height * SHORTS_SUBTITLE_BASELINE_RATIO))
