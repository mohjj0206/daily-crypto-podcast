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


MODEL_NAME = "ViT-B-32"
PRETRAINED = "laion2b_s34b_b79k"
MODEL_ID = f"open_clip:{MODEL_NAME}:{PRETRAINED}"
_CACHE_LIMIT = 512
_image_score_keys = OrderedDict()
_video_score_keys = OrderedDict()
# Stricter bar (raised from 0.205/0.18): a prior production sample at 0.2182
# is now rejected. Prefer a chart close-up or native fallback over admitting
# a weakly related clip; keep a two-frame floor to avoid one-frame false matches.
MIN_MEAN_SIMILARITY = 0.22
MIN_FRAME_SIMILARITY = 0.20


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
    """Decode all CLIP sample frames in one FFmpeg process instead of one process per frame."""
    from PIL import Image

    fractions = (0.2, 0.5, 0.8)[:max(2, min(3, int(count)))]
    timestamps = [
        min(max(0.05, duration * fraction), max(0.05, duration - 0.05))
        for fraction in fractions
    ]
    command = ["ffmpeg", "-v", "error"]
    for timestamp in timestamps:
        command.extend(["-ss", f"{timestamp:.3f}", "-i", path])
    filters = []
    labels = []
    for index in range(len(timestamps)):
        label = f"frame{index}"
        filters.append(
            f"[{index}:v]scale=224:224:force_original_aspect_ratio=increase,"
            f"crop=224:224,setsar=1[{label}]"
        )
        labels.append(f"[{label}]")
    filters.append("".join(labels) + f"hstack=inputs={len(labels)}[contact]")
    command.extend([
        "-filter_complex", ";".join(filters), "-map", "[contact]",
        "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "pipe:1",
    ])
    result = subprocess.run(command, check=True, capture_output=True, timeout=30)
    if not result.stdout:
        raise ValueError("no_decodable_video_frames")
    with Image.open(io.BytesIO(result.stdout)) as contact:
        contact = contact.convert("RGB")
        width, height = contact.size
        if height < 1 or width < len(timestamps) * 224:
            raise ValueError("invalid_contact_sheet_dimensions")
        return [
            contact.crop((index * 224, 0, (index + 1) * 224, 224)).copy()
            for index in range(len(timestamps))
        ]


@functools.lru_cache(maxsize=256)
def _cached_text_features(phrases, prompt_prefix):
    """Encode each query's text embeddings once and reuse them across candidate assets."""
    torch, model, _, tokenizer = _load_model()
    prompts = [f"{prompt_prefix} {phrase}." for phrase in phrases]
    text_batch = tokenizer(prompts)
    with torch.inference_mode():
        features = model.encode_text(text_batch)
        return features / features.norm(dim=-1, keepdim=True)


def _query_phrases(query):
    """J-R6: return short scoring phrases (at most 2 words) for a visual query.

    A whitespace-separated composite query ("thermometer gauge temperature
    measurement") scores only 0.116-0.148 on CLIP as one phrase, even for
    good material, so the whole-phrase score cannot gate anything. Split
    each comma-separated clause into single words (reusing
    single_word_fallback_queries, which already drops the poison word
    "gauge") and adjacent bigrams, and score each frame against each
    short phrase, taking the max. The full composite phrase is NOT
    returned: it states the intent, it is not a scoring phrase.
    Bigrams containing "gauge" are skipped for the same poison reason.
    """
    clauses = []
    raw_values = query if isinstance(query, (list, tuple, set)) else [query]
    for raw in raw_values:
        for item in re.split(r"[,，;；|]+", str(raw or "")):
            phrase = re.sub(r"\s+", " ", item).strip()
            if phrase and phrase.lower() not in {p.lower() for p in clauses}:
                clauses.append(phrase)
    phrases = []

    def _add(phrase):
        phrase = re.sub(r"\s+", " ", str(phrase or "")).strip()
        if (
            phrase
            and len(phrase.split()) <= 2
            and phrase.lower() not in {p.lower() for p in phrases}
        ):
            phrases.append(phrase)

    for clause in clauses:
        words = clause.split()
        if len(words) <= 2:
            _add(clause)
            continue
        # Composite clause: single words first (most topical first),
        # then adjacent bigrams. "gauge" never appears alone or in a bigram.
        try:
            from media.broll_query import single_word_fallback_queries as _short_queries
            short_words = _short_queries([clause], limit=6)
        except Exception:
            short_words = [word for word in words if len(word) >= 4 and word.lower() != "gauge"]
        for word in short_words:
            _add(word)
        for first, second in zip(words, words[1:]):
            if first.lower() == "gauge" or second.lower() == "gauge":
                continue
            _add(f"{first} {second}")
    return phrases[:8]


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
        with torch.inference_mode():
            image_features = model.encode_image(image_batch)
            image_features = image_features / image_features.norm(dim=-1, keepdim=True)
            text_features = _cached_text_features(tuple(phrases), "An editorial image illustrating")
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
        with torch.inference_mode():
            image_features = model.encode_image(image_batch)
            image_features = image_features / image_features.norm(dim=-1, keepdim=True)
            text_features = _cached_text_features(tuple(phrases), "A video frame showing")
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
    _cached_text_features.cache_clear()
    _image_score_keys.clear()
    _video_score_keys.clear()

