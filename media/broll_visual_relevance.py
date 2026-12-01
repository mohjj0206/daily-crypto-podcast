"""Local, open-source CLIP screening for stock-video relevance.

The score is computed from sampled video frames, not from Pixabay metadata.
If the model is unavailable, external stock footage fails closed and the caller
falls back to native topic graphics rather than using an unverified clip.
"""
from __future__ import annotations

import copy
import functools
import io
import os
import re
from collections import OrderedDict
import subprocess

from media.broll_query import build_search_queries

MODEL_NAME = "ViT-B-32"
PRETRAINED = "laion2b_s34b_b79k"
MODEL_ID = f"open_clip:{MODEL_NAME}:{PRETRAINED}"
_CACHE_LIMIT = 512
_image_score_keys = OrderedDict()
_video_score_keys = OrderedDict()
# Small calibration adjustment: a prior production sample at 0.2182 narrowly
# missed 0.22. Keep a two-frame floor to avoid admitting one-frame false matches.
MIN_MEAN_SIMILARITY = 0.205
MIN_FRAME_SIMILARITY = 0.18


@functools.lru_cache(maxsize=1)
def _load_model():
    import open_clip
    import torch

    torch.set_num_threads(max(1, min(2, os.cpu_count() or 1)))
    model, _, preprocess = open_clip.create_model_and_transforms(
        MODEL_NAME, pretrained=PRETRAINED, device="cpu"
    )
    model.eval()
    tokenizer = open_clip.get_tokenizer(MODEL_NAME)
    return torch, model, preprocess, tokenizer


def _video_duration(path):
    result = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", path,
        ],
        check=True, capture_output=True, text=True, timeout=20,
    )
    duration = float((result.stdout or "").strip())
    if duration <= 0:
        raise ValueError("video_duration_not_positive")
    return duration


def _sample_frames(path, duration, count=3):
    from PIL import Image

    frames = []
    for fraction in (0.2, 0.5, 0.8)[:count]:
        timestamp = min(max(0.05, duration * fraction), max(0.05, duration - 0.05))
        result = subprocess.run(
            [
                "ffmpeg", "-v", "error", "-ss", f"{timestamp:.3f}", "-i", path,
                "-frames:v", "1", "-vf",
                "scale=256:256:force_original_aspect_ratio=increase,crop=224:224",
                "-f", "image2pipe", "-vcodec", "png", "pipe:1",
            ],
            check=True, capture_output=True, timeout=25,
        )
        if result.stdout:
            frames.append(Image.open(io.BytesIO(result.stdout)).convert("RGB"))
    if len(frames) < 2:
        raise ValueError("fewer_than_two_decodable_frames")
    return frames


def _query_phrases(query):
    """Use the original visual intent plus concise stock-footage alternatives."""
    phrases = []
    raw_values = query if isinstance(query, (list, tuple, set)) else [query]
    for raw in raw_values:
        for item in re.split(r"[,，;；|]+", str(raw or "")):
            phrase = re.sub(r"\s+", " ", item).strip()
            if phrase and phrase.lower() not in {p.lower() for p in phrases}:
                phrases.append(phrase)
    # Editorial storyboard phrases can be accurate but too abstract for CLIP.
    # Add short concrete alternatives while retaining the original query first.
    for phrase in build_search_queries(list(phrases), max_queries=6):
        if phrase.lower() not in {p.lower() for p in phrases}:
            phrases.append(phrase)
    return phrases[:6]


def _score_image_relevance_uncached(image_path, query):
    """用影片相同的 OpenCLIP 模型檢查單張圖片與旁白主題的語意相似度。"""
    phrases = _query_phrases(query)
    if not phrases:
        return {"available": False, "accepted": False, "score": 0.0,
                "reason": "empty_visual_query", "model": MODEL_ID}
    try:
        from PIL import Image
        torch, model, preprocess, tokenizer = _load_model()
        with Image.open(image_path) as source:
            image_batch = torch.stack([preprocess(source.convert("RGB"))])
        prompts = [f"An editorial image illustrating {phrase}." for phrase in phrases]
        text_batch = tokenizer(prompts)
        with torch.inference_mode():
            image_features = model.encode_image(image_batch)
            text_features = model.encode_text(text_batch)
            image_features = image_features / image_features.norm(dim=-1, keepdim=True)
            text_features = text_features / text_features.norm(dim=-1, keepdim=True)
            score = float((image_features @ text_features.T).max().item())
        accepted = score >= MIN_MEAN_SIMILARITY
        return {"available": True, "accepted": accepted, "score": round(score, 4),
                "threshold": MIN_MEAN_SIMILARITY,
                "reason": "visual_match" if accepted else "visual_similarity_below_threshold",
                "model": MODEL_ID, "query_phrases": phrases}
    except ImportError as error:
        return {"available": False, "accepted": False, "score": 0.0,
                "reason": "visual_model_dependency_missing", "detail": str(error), "model": MODEL_ID}
    except Exception as error:
        return {"available": False, "accepted": False, "score": 0.0,
                "reason": "visual_analysis_error",
                "detail": f"{error.__class__.__name__}: {error}"[:500], "model": MODEL_ID}


def _score_video_relevance_uncached(video_path, query):
    """Return CLIP cosine-similarity evidence for 3 sampled frames."""
    phrases = _query_phrases(query)
    if not phrases:
        return {
            "available": False, "accepted": False, "score": 0.0,
            "reason": "empty_visual_query", "model": MODEL_ID,
        }
    try:
        torch, model, preprocess, tokenizer = _load_model()
        duration = _video_duration(video_path)
        frames = _sample_frames(video_path, duration)
        image_batch = torch.stack([preprocess(frame) for frame in frames])
        prompts = [f"A video frame showing {phrase}." for phrase in phrases]
        text_batch = tokenizer(prompts)
        with torch.inference_mode():
            image_features = model.encode_image(image_batch)
            text_features = model.encode_text(text_batch)
            image_features = image_features / image_features.norm(dim=-1, keepdim=True)
            text_features = text_features / text_features.norm(dim=-1, keepdim=True)
            similarities = (image_features @ text_features.T).max(dim=1).values
        frame_scores = [round(float(value), 4) for value in similarities.tolist()]
        mean_score = sum(frame_scores) / len(frame_scores)
        matching_frames = sum(score >= MIN_FRAME_SIMILARITY for score in frame_scores)
        accepted = (
            mean_score >= MIN_MEAN_SIMILARITY
            and matching_frames >= 2
        )
        return {
            "available": True,
            "accepted": accepted,
            "score": round(mean_score, 4),
            "frame_scores": frame_scores,
            "matching_frames": matching_frames,
            "sampled_frames": len(frame_scores),
            "threshold": MIN_MEAN_SIMILARITY,
            "frame_threshold": MIN_FRAME_SIMILARITY,
            "reason": "visual_match" if accepted else "visual_similarity_below_threshold",
            "model": MODEL_ID,
            "query_phrases": phrases,
        }
    except ImportError as error:
        return {
            "available": False, "accepted": False, "score": 0.0,
            "reason": "visual_model_dependency_missing",
            "detail": str(error), "model": MODEL_ID,
        }
    except Exception as error:  # fail closed: never silently trust metadata alone
        return {
            "available": False, "accepted": False, "score": 0.0,
            "reason": "visual_analysis_error",
            "detail": f"{error.__class__.__name__}: {error}"[:500],
            "model": MODEL_ID,
        }

@functools.lru_cache(maxsize=512)
def _cached_image_score(path, mtime_ns, size_bytes, query_key):
    return _score_image_relevance_uncached(path, query_key)


@functools.lru_cache(maxsize=512)
def _cached_video_score(path, mtime_ns, size_bytes, query_key):
    return _score_video_relevance_uncached(path, query_key)


def _cache_identity(path, query):
    absolute = os.path.abspath(path)
    stat = os.stat(absolute)
    query_key = " ; ".join(_query_phrases(query))
    return absolute, int(getattr(stat, "st_mtime_ns", stat.st_mtime * 1000000000)), int(stat.st_size), query_key


def _remember_cache_key(store, key):
    store[key] = None
    store.move_to_end(key)
    while len(store) > _CACHE_LIMIT:
        store.popitem(last=False)


def is_image_score_cached(image_path, query):
    try:
        return _cache_identity(image_path, query) in _image_score_keys
    except OSError:
        return False


def is_video_score_cached(video_path, query):
    try:
        return _cache_identity(video_path, query) in _video_score_keys
    except OSError:
        return False


def score_image_relevance(image_path, query):
    """Cache identical image/query checks; file stat changes invalidate the entry."""
    try:
        key = _cache_identity(image_path, query)
        result = _cached_image_score(*key)
        _remember_cache_key(_image_score_keys, key)
        return copy.deepcopy(result)
    except OSError:
        return _score_image_relevance_uncached(image_path, query)


def score_video_relevance(video_path, query):
    """Cache identical video/query checks; file stat changes invalidate the entry."""
    try:
        key = _cache_identity(video_path, query)
        result = _cached_video_score(*key)
        _remember_cache_key(_video_score_keys, key)
        return copy.deepcopy(result)
    except OSError:
        return _score_video_relevance_uncached(video_path, query)


def clear_visual_relevance_cache():
    """Clear process-local visual-score caches, primarily for isolated tests."""
    _cached_image_score.cache_clear()
    _cached_video_score.cache_clear()
    _image_score_keys.clear()
    _video_score_keys.clear()

