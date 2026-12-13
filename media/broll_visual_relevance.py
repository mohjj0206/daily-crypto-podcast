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
# This is the ONLY relevance threshold in the pipeline (0.22 mean / 0.20 per
# frame). Older persisted screenings were stored with threshold 0.205 /
# frame 0.18, so every consumer must re-judge stored evidence through
# normalise_visual_evidence() instead of trusting its "accepted" flag —
# that is how 0.2061 passed while 0.214 was rejected in run 49108840641.
MIN_MEAN_SIMILARITY = 0.22
MIN_FRAME_SIMILARITY = 0.20
# Prescreen safety margin (round 7, run 49162120923): prescreen scores the
# raw asset, finished-film QA scores the composited frame (title panel,
# avatars, subtitles, dark mask, layout crop). Round 6 prescreen accepted
# 37/37 (min 0.2215) yet finished sampling rejected 3 scenes at
# 0.215 / 0.2178 / 0.2175 — every rejection sat within 0.005 under the
# 0.22 finished gate, and the weakest finished pass was 0.2235. The two
# rulers are aligned by judging selection (prescreen) at 0.235 mean /
# 0.21 per frame: a borderline asset in the 0.215–0.235 band can no
# longer pass prescreen and then fail the finished film. The finished
# gate itself stays exactly 0.22 / 0.20 — the margin lives only on the
# prescreen side. Cost, measured on round 6's 23 selected videos: 5 sat
# in 0.2215–0.2349 and would now be replaced by the next candidate or a
# native slide instead of risking a QA hard failure.
PRESCREEN_MEAN_SIMILARITY = 0.235
PRESCREEN_FRAME_SIMILARITY = 0.21
# One prompt for both rulers: prescreen used "A video frame showing …"
# while finished QA (score_image_relevance) used "An editorial image
# illustrating …", so identical frames scored against different text
# embeddings. Both now use the finished-QA prompt.
PROMPT_PREFIX = "An editorial image illustrating"


def normalise_visual_evidence(evidence, *, prescreen=False):
    """Re-judge one CLIP evidence dict against the relevance gate.

    prescreen=False judges the finished-film gate (0.22 mean / 0.20 per
    frame, >=2 matching frames). prescreen=True judges the selection
    gate with its safety margin (0.235 / 0.21) — every code path that
    decides whether an asset may enter the film must use prescreen=True,
    so an asset that only clears 0.22 on the raw frame is never selected
    and then rejected on the composited frame.

    Stored evidence may carry a stale threshold (0.205/0.18) and a stale
    "accepted" flag from before the bar was raised; the raw frame scores
    are model output and stay valid, so acceptance is recomputed from
    them here. Evidence without a score (e.g. an image row that only
    records a method) is returned unchanged — the caller must not treat
    "no score" as a pass. Unavailable evidence (model missing, budget
    exhausted, analysis error) keeps accepted=False: fail closed.
    """
    mean_gate = PRESCREEN_MEAN_SIMILARITY if prescreen else MIN_MEAN_SIMILARITY
    frame_gate = PRESCREEN_FRAME_SIMILARITY if prescreen else MIN_FRAME_SIMILARITY
    if not isinstance(evidence, dict):
        # No evidence at all: fail closed, never treat as a pass.
        return {"available": False, "accepted": False, "score": 0.0,
                "reason": "visual_evidence_missing", "model": MODEL_ID}
    if not evidence.get("available"):
        result = dict(evidence)
        result["accepted"] = False
        return result
    try:
        score = float(evidence.get("score") or 0.0)
    except (TypeError, ValueError):
        result = dict(evidence)
        result["accepted"] = False
        result["reason"] = "visual_score_unreadable"
        return result
    frame_scores = evidence.get("frame_scores")
    if isinstance(frame_scores, (list, tuple)) and frame_scores:
        try:
            frames = [float(value) for value in frame_scores]
        except (TypeError, ValueError):
            frames = []
        matching = sum(value >= frame_gate for value in frames)
        accepted = (
            score >= mean_gate
            and frames
            and matching >= 2
        )
        # The stored matching_frames count may have been computed under an
        # older frame floor; recompute it under the gate being applied so
        # the record stays coherent.
        result_matching = matching
        finished_matching = sum(
            value >= MIN_FRAME_SIMILARITY for value in frames
        )
        finished_accepted = (
            score >= MIN_MEAN_SIMILARITY and bool(frames)
            and finished_matching >= 2
        )
    else:
        result_matching = None
        # Single-image evidence has no frame list: mean score alone decides.
        accepted = score >= mean_gate
        finished_accepted = score >= MIN_MEAN_SIMILARITY
    result = dict(evidence)
    result["accepted"] = bool(accepted)
    if result_matching is not None:
        result["matching_frames"] = result_matching
    result["threshold"] = MIN_MEAN_SIMILARITY
    result["frame_threshold"] = MIN_FRAME_SIMILARITY
    result["prescreen_threshold"] = PRESCREEN_MEAN_SIMILARITY
    result["prescreen_frame_threshold"] = PRESCREEN_FRAME_SIMILARITY
    result["finished_accepted"] = bool(finished_accepted)
    if prescreen:
        result["prescreen_accepted"] = bool(accepted)
    if accepted:
        result["reason"] = "visual_match"
    elif prescreen and finished_accepted:
        # Clears the finished gate on the raw asset but sits inside the
        # safety margin: exactly the round-6 borderline band that passed
        # prescreen and failed the composited frame.
        result["reason"] = "visual_similarity_below_prescreen_margin"
    else:
        result["reason"] = "visual_similarity_below_threshold"
    return result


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
    """Use the original visual intent plus concise stock-footage alternatives."""
    phrases = []
    raw_values = query if isinstance(query, (list, tuple, set)) else [query]
    for raw in raw_values:
        for item in re.split(r"[,，;；|]+", str(raw or "")):
            phrase = re.sub(r"\s+", " ", item).strip()
            if phrase and phrase.lower() not in {p.lower() for p in phrases}:
                phrases.append(phrase)
    # Validate against the exact editorial intent used for the provider search.
    # Broad taxonomy alternatives can make an unrelated frame pass CLIP merely
    # because it resembles "server room", "trading floor", and similar stock scenes.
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
        with torch.inference_mode():
            image_features = model.encode_image(image_batch)
            image_features = image_features / image_features.norm(dim=-1, keepdim=True)
            text_features = _cached_text_features(tuple(phrases), PROMPT_PREFIX)
            score = float((image_features @ text_features.T).max().item())
        # Selection gate: prescreen margin, not the finished 0.22 gate.
        accepted = score >= PRESCREEN_MEAN_SIMILARITY
        finished_accepted = score >= MIN_MEAN_SIMILARITY
        return {"available": True, "accepted": accepted,
                "prescreen_accepted": accepted,
                "finished_accepted": finished_accepted,
                "score": round(score, 4),
                "threshold": MIN_MEAN_SIMILARITY,
                "prescreen_threshold": PRESCREEN_MEAN_SIMILARITY,
                "reason": ("visual_match" if accepted else
                           "visual_similarity_below_prescreen_margin"
                           if finished_accepted else
                           "visual_similarity_below_threshold"),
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
            text_features = _cached_text_features(tuple(phrases), PROMPT_PREFIX)
            similarities = (image_features @ text_features.T).max(dim=1).values
        frame_scores = [round(float(value), 4) for value in similarities.tolist()]
        mean_score = sum(frame_scores) / len(frame_scores)
        matching_frames = sum(
            score >= PRESCREEN_FRAME_SIMILARITY for score in frame_scores
        )
        # Selection gate: prescreen margin, not the finished 0.22 gate.
        accepted = (
            mean_score >= PRESCREEN_MEAN_SIMILARITY
            and matching_frames >= 2
        )
        finished_accepted = (
            mean_score >= MIN_MEAN_SIMILARITY
            and sum(score >= MIN_FRAME_SIMILARITY for score in frame_scores) >= 2
        )
        return {
            "available": True,
            "accepted": accepted,
            "prescreen_accepted": accepted,
            "finished_accepted": finished_accepted,
            "score": round(mean_score, 4),
            "frame_scores": frame_scores,
            "matching_frames": matching_frames,
            "sampled_frames": len(frame_scores),
            "threshold": MIN_MEAN_SIMILARITY,
            "frame_threshold": MIN_FRAME_SIMILARITY,
            "prescreen_threshold": PRESCREEN_MEAN_SIMILARITY,
            "prescreen_frame_threshold": PRESCREEN_FRAME_SIMILARITY,
            "reason": ("visual_match" if accepted else
                       "visual_similarity_below_prescreen_margin"
                       if finished_accepted else
                       "visual_similarity_below_threshold"),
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

