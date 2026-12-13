"""Openverse CC image search (no API key), fail-safe.

Prep-time only: call this while preparing materials, never inside the
render. Any failure -- network error, bad response, empty result -- returns
an empty list so the caller falls back to the existing Pixabay / Wikimedia
path. No exception ever escapes search_images().

Toggle (default ON, one flag turns it off):
    DCP_OPENVERSE_ENABLED=0 / false / no / off
or pass enabled=False to search_images().
"""
import os

import requests

API_BASE = "https://api.openverse.org/v1/images/"
_ENV_FLAG = "DCP_OPENVERSE_ENABLED"
_DEFAULT_TIMEOUT_S = 15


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


def search_images(query, *, page_size=10, license_type=None, timeout=_DEFAULT_TIMEOUT_S,
                  base_url=API_BASE, enabled=None):
    """Search Openverse for CC-licensed images.

    Returns a list of dicts with keys: id, url, title, creator,
    creator_url, license, license_url, license_version,
    foreign_landing_url, width, height. Returns [] on any failure.
    """
    if not is_enabled(enabled):
        return []
    query = (query or "").strip()
    if not query:
        return []
    params = {"q": query, "page_size": max(1, min(50, int(page_size)))}
    if license_type:
        params["license_type"] = license_type
    try:
        response = requests.get(base_url, params=params, timeout=timeout)
        response.raise_for_status()
        payload = response.json()
    except Exception as exc:  # noqa: BLE001 - any transport/API failure is []
        print("[openverse] search failed for %r: %s" % (query, exc))
        return []
    results = []
    for item in payload.get("results", []) or []:
        url = item.get("url") or ""
        if not url:
            continue
        results.append({
            "id": item.get("id", ""),
            "url": url,
            "title": item.get("title", ""),
            "creator": item.get("creator", ""),
            "creator_url": item.get("creator_url", ""),
            "license": item.get("license", ""),
            "license_url": item.get("license_url", ""),
            "license_version": item.get("license_version", ""),
            "foreign_landing_url": item.get("foreign_landing_url", ""),
            "width": item.get("width"),
            "height": item.get("height"),
        })
    return results


def to_manifest_entry(result, query):
    """Build a material-manifest entry recording source + license.

    The manifest is the paper trail that proves a prepared image is a real
    CC image with a verifiable source, not a generated or unlicensed one.
    """
    return {
        "source": "openverse",
        "query": query,
        "url": result.get("url", ""),
        "title": result.get("title", ""),
        "creator": result.get("creator", ""),
        "creator_url": result.get("creator_url", ""),
        "license": result.get("license", ""),
        "license_url": result.get("license_url", ""),
        "landing_url": result.get("foreign_landing_url", ""),
        "width": result.get("width"),
        "height": result.get("height"),
    }
