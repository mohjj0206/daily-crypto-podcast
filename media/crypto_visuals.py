"""Coin logo badges for Mini Story video overlays.

Downloads public CoinGecko coin icons when available and keeps a local cache.
A branded ticker badge is generated as a graceful offline/rate-limit fallback.
"""
import base64
import html
import io
import json
import os
import re
import urllib.request

from PIL import Image, ImageDraw, ImageFont

from data.special_topic import SUPPORTED_COINS
import media_asset_library


def _coin_codes(text):
    source = str(text or "")
    found = []
    for code, metadata in SUPPORTED_COINS.items():
        for alias in metadata.get("aliases", (code,)):
            if alias.isascii() and alias.isupper():
                matched = re.search(rf"(?<![A-Z0-9]){re.escape(alias)}(?![A-Z0-9])", source, re.I)
            else:
                matched = alias.casefold() in source.casefold()
            if matched:
                found.append(code)
                break
    return found


def _fallback_icon(code):
    metadata = SUPPORTED_COINS[code]
    image = Image.new("RGBA", (256, 256), (8, 15, 30, 0))
    draw = ImageDraw.Draw(image)
    color = metadata.get("color", "#fbbf24")
    draw.ellipse((8, 8, 248, 248), fill="#111827", outline=color, width=12)
    draw.ellipse((24, 24, 232, 232), outline="#e5e7eb", width=3)
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 66)
    except OSError:
        font = ImageFont.load_default()
    box = draw.textbbox((0, 0), code, font=font)
    draw.text(((256 - (box[2] - box[0])) / 2, (256 - (box[3] - box[1])) / 2 - box[1]),
              code, font=font, fill="#ffffff")
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def _load_icon(code):
    path = os.path.join("assets", "coin_icons", f"{code.lower()}.png")
    if os.path.isfile(path) and os.path.getsize(path) > 128:
        source = "CoinGecko"
        try:
            with open(path + ".source", "r", encoding="utf-8") as handle:
                source = handle.read().strip() or source
        except OSError:
            pass
        with open(path, "rb") as handle:
            return handle.read(), source
    metadata = SUPPORTED_COINS[code]
    try:
        endpoint = (
            "https://api.coingecko.com/api/v3/coins/"
            + metadata["coingecko_id"]
            + "?localization=false&tickers=false&market_data=false&community_data=false&developer_data=false"
        )
        request = urllib.request.Request(endpoint, headers={"User-Agent": "DailyCryptoPodcast/1.0"})
        with urllib.request.urlopen(request, timeout=8) as response:
            details = json.loads(response.read().decode("utf-8"))
        icon_url = details.get("image", {}).get("large") or details.get("image", {}).get("small")
        if not icon_url:
            raise ValueError("CoinGecko icon URL missing")
        icon_request = urllib.request.Request(icon_url, headers={"User-Agent": "DailyCryptoPodcast/1.0"})
        with urllib.request.urlopen(icon_request, timeout=8) as response:
            raw = response.read()
        with Image.open(io.BytesIO(raw)) as source:
            icon = source.convert("RGBA")
            icon.thumbnail((256, 256), Image.Resampling.LANCZOS)
            canvas = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
            canvas.alpha_composite(icon, ((256 - icon.width) // 2, (256 - icon.height) // 2))
            output = io.BytesIO()
            canvas.save(output, format="PNG")
            raw = output.getvalue()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(raw)
        with open(path + ".source", "w", encoding="utf-8") as handle:
            handle.write("CoinGecko")
        return raw, "CoinGecko"
    except Exception as error:
        print(f"[Coin Visual] {code} 官方圖示取得失敗，使用識別徽章備援：{type(error).__name__}")
        fallback = _fallback_icon(code)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(fallback)
        with open(path + ".source", "w", encoding="utf-8") as handle:
            handle.write("generated")
        return fallback, "generated"


def build_coin_badges_html(text, fallback_text="", max_items=4):
    """Return compact HTML badges for coins actually mentioned in the current scene."""
    codes = _coin_codes(text)
    if not codes:
        codes = _coin_codes(fallback_text)
    if not codes:
        return ""
    badges = []
    for code in codes[:max_items]:
        raw, _source = _load_icon(code)
        coin = SUPPORTED_COINS[code]
        generated = _source == "generated"
        media_asset_library.register_asset_bytes(
            raw,
            extension=".png",
            provider="Original generated badge" if generated else "CoinGecko",
            source_id=f"coin-logo:{code}:{_source}",
            title=f"{coin['name']} ({code})",
            creator="Daily Crypto Podcast" if generated else "CoinGecko / original icon contributor",
            source_url=f"https://www.coingecko.com/en/coins/{coin['coingecko_id']}",
            search_query=f"{coin['english']} {code} logo icon",
            tags=" ".join([code, coin["english"], coin["name"], "logo icon cryptocurrency"]),
            orientation="",
            duration_seconds=None,
            license_name="Original generated artwork" if generated else "Third-party logo; review applicable rights",
            license_url="" if generated else "https://www.coingecko.com/en/terms",
            license_status="original" if generated else "review_required",
            attribution_required=None if generated else True,
            auto_reuse=generated,
        )
        encoded = base64.b64encode(raw).decode("ascii")
        label = html.escape(SUPPORTED_COINS[code]["name"])
        badges.append(
            f'<div class="coin-badge" title="{label}">'
            f'<img src="data:image/png;base64,{encoded}" alt="{code}">'
            f'<span>{code}</span></div>'
        )
    return '<div class="coin-dock" aria-label="本段提及的加密貨幣">' + "".join(badges) + "</div>"


def coin_icon_credit():
    return "幣種標誌圖示：CoinGecko 公開圖示（僅作資產識別用途；無法取得時使用自製代碼徽章）。"
