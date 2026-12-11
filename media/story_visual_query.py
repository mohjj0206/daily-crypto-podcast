"""Scene-aware Mini Story B-roll query validation."""
import re


def story_visual_query_is_specific(value):
    """Reject generic crypto/finance searches that do not describe a scene."""
    generic = {"bitcoin", "btc", "crypto", "cryptocurrency", "blockchain", "finance", "financial", "research", "documentary", "data", "chart", "market", "trading", "coin", "network", "digital", "technology", "token", "price", "investment", "asset", "assets"}
    words = set(re.findall(r"[a-z0-9]+", str(value or "").lower()))
    return len(words - generic) >= 2


def story_query_tokens(value):
    """Return meaningful English scene terms, excluding coin names and labels."""
    generic = {"bitcoin", "btc", "ethereum", "eth", "xrp", "cardano", "solana", "crypto", "cryptocurrency", "blockchain", "finance", "financial", "research", "documentary", "data", "chart", "market", "trading", "coin", "network", "digital", "technology", "token", "price", "investment", "asset", "assets", "photo", "video", "footage", "realistic", "illustrating", "showing"}
    return {word for word in re.findall(r"[a-z0-9]+", str(value or "").lower()) if len(word) > 2 and word not in generic and not word.isdigit()}


def resolve_story_broll_query(page, assign_broll_query):
    """Resolve a scene query; authored alternatives need two meaningful matches."""
    if not callable(assign_broll_query):
        raise TypeError("assign_broll_query must be callable")
    page = page if isinstance(page, dict) else {}
    title = str(page.get("big") or page.get("title") or "").strip()
    lines = [str(value) for value in (page.get("lines") or []) if str(value).strip()]
    dialogue = []
    for group in (page.get("dialogue") or []):
        if isinstance(group, dict):
            value = group.get("text") or ""
        elif isinstance(group, (tuple, list)) and len(group) > 1:
            value = group[1]
        else:
            value = ""
        if str(value).strip():
            dialogue.append(str(value).strip())
    body = " ".join(lines + dialogue)
    title_query = assign_broll_query({"title": title, "body": "", "layout": "minimal_story"})
    narration_query = assign_broll_query({"title": title, "body": body, "layout": "minimal_story"})
    authored_query = str(page.get("visual_query") or page.get("broll_query") or "").strip()

    def scene_candidates(value):
        return [candidate.strip() for candidate in re.split(r"[,，;；\n]+", str(value or "")) if candidate.strip() and story_visual_query_is_specific(candidate)]

    title_candidates = scene_candidates(title_query)
    narration_candidates = scene_candidates(narration_query)
    mapped_queries = title_candidates + narration_candidates
    if story_visual_query_is_specific(authored_query):
        reference_queries = title_candidates or narration_candidates
        if not reference_queries:
            return authored_query
        authored_terms = story_query_tokens(authored_query)
        if any(len(authored_terms & story_query_tokens(mapped)) >= 2 for mapped in reference_queries):
            return authored_query
    for candidate in mapped_queries:
        if candidate:
            return candidate
    if story_visual_query_is_specific(authored_query):
        return authored_query
    # 最後備援：標題／口播沒有任何主題規則可對應時，用編輯器同一套建議詞
    # 從標題衍生查詢，確保每幕都有可搜尋的查詢、不會整幕 0 秒 B-roll。
    # 只取第一個非 generic 建議詞；generic 詞由評分器排除，不參與計分。
    try:
        from media.broll_query import EDITOR_GENERIC_TERMS, suggested_editor_keywords
    except Exception:
        return ""
    for term in suggested_editor_keywords(" ".join([title, body])):
        if term and term not in EDITOR_GENERIC_TERMS:
            return term
    return ""
