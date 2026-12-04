"""主題圖示生成：Gemini 圖像優先，CoinGecko 圖示與本地徽章備援。"""


def generate_topic_icon(topic_summary, coin_code, script_writer, get_system_font_path):
    import base64
    import io
    import json
    import os
    import urllib.request
    from PIL import Image, ImageDraw, ImageFont
    import media_asset_library
    icon_path = "topic_icon.png"
    coin_ids = {
        "BTC": "bitcoin", "ETH": "ethereum", "SOL": "solana",
        "XRP": "ripple", "ADA": "cardano", "ZEC": "zcash",
    }
    coin_code = str(coin_code or "BTC").upper()

    def record_icon(provider, license_status, license_name, auto_reuse, source_url="", source_id="", creator=""):
        license_url = (
            "https://www.coingecko.com/en/terms" if provider == "CoinGecko"
            else "https://pixabay.com/service/license/" if provider == "Pixabay"
            else ""
        )
        attribution_required = False if provider == "Pixabay" else (None if provider == "Original generated emblem" else True)
        media_asset_library.register_asset_file(
            icon_path,
            media_type="image",
            provider=provider,
            source_id=source_id,
            title=f"{coin_code} topic illustration",
            creator=creator or ("Daily Crypto Podcast" if provider == "Original generated emblem" else provider),
            source_url=source_url,
            search_query=f"{coin_code} {topic_summary}",
            tags=f"{coin_code} {coin_ids.get(coin_code, 'bitcoin')} cryptocurrency topic illustration",
            orientation="square",
            license_name=license_name,
            license_url=license_url,
            license_status=license_status,
            attribution_required=attribution_required,
            auto_reuse=auto_reuse,
        )

    image_prompt = (
        f"Create a polished, cinematic 3D finance illustration inspired by {coin_code} "
        f"and this daily market topic: {topic_summary}. No letters, no words, no logos, "
        "square composition, luminous metallic gold and deep midnight blue, premium "
        "financial editorial art."
    )

    try:
        if script_writer.reuse_script_enabled():
            raise RuntimeError("REUSE_SCRIPT skips Gemini image generation.")
        image_prompt = script_writer.call_gemini(
            "Rewrite this description as one concise English image-generation prompt. "
            "Require a square 3D financial editorial illustration with no text, letters, "
            "or logos. Return only the prompt:\n" + image_prompt
        ).strip()
        request = urllib.request.Request(
            "https://generativelanguage.googleapis.com/v1beta/interactions",
            data=json.dumps({
                "model": "gemini-nano-banana-2.1",
                "input": image_prompt,
            }).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": os.environ["GEMINI_API_KEY"].strip(),
                "Api-Revision": "2026-05-20",
            },
            method="POST",
        )
        response = json.loads(
            urllib.request.urlopen(request, timeout=180).read().decode("utf-8")
        )
        image_bytes = base64.b64decode(response["output_image"]["data"])
        with Image.open(io.BytesIO(image_bytes)) as generated:
            generated.convert("RGB").resize((512, 512), Image.LANCZOS).save(icon_path)
        print("Generated daily topic icon with Gemini image generation.")
        record_icon("Gemini image generation", "review_required", "Generated image; verify applicable model terms", False)
        return icon_path
    except Exception as e:
        print(f"Topic image generation failed; trying the official coin icon: {e}")

    try:
        pixabay_path = media_asset_library.fetch_pixabay_image(
            [f"{coin_ids.get(coin_code, 'bitcoin')} cryptocurrency trading",
             f"{coin_ids.get(coin_code, 'bitcoin')} blockchain"],
            orientation="horizontal",
        )
        if pixabay_path:
            from PIL import ImageOps
            with Image.open(pixabay_path) as source:
                ImageOps.fit(source.convert("RGB"), (512, 512), method=Image.Resampling.LANCZOS).save(icon_path)
            records = media_asset_library.find_assets(
                f"{coin_ids.get(coin_code, 'bitcoin')} cryptocurrency trading",
                media_type="image", orientation="horizontal",
            )
            source_record = next((item for item in records if item.get("path") == pixabay_path), {})
            derived_record = media_asset_library.register_asset_file(
                icon_path, media_type="image", provider="Pixabay",
                source_id=f"pixabay-topic:{source_record.get('source_id', coin_code)}:square",
                title=f"{coin_code} topic illustration",
                creator=source_record.get("creator", ""),
                source_url=source_record.get("source_url", ""),
                search_query=f"{coin_code} {topic_summary}",
                tags=source_record.get("tags", ""),
                orientation="square",
                license_name="Pixabay Content License",
                license_url="https://pixabay.com/service/license/",
                license_status="commercial_allowed_with_restrictions",
                attribution_required=False, auto_reuse=True,
            )
            media_asset_library.mark_asset_used(derived_record)
            print("Using a license-tracked Pixabay image for the daily topic visual.")
            return icon_path
    except Exception as error:
        print(f"Pixabay topic image unavailable; continuing with coin icon fallback: {type(error).__name__}")

    try:
        coin_id = coin_ids.get(coin_code, "bitcoin")
        coin_data = json.loads(urllib.request.urlopen(
            f"https://api.coingecko.com/api/v3/coins/{coin_id}"
            "?localization=false&tickers=false&market_data=false&community_data=false"
            "&developer_data=false&sparkline=false",
            timeout=20,
        ).read().decode("utf-8"))
        image_url = coin_data["image"]["large"]
        image_request = urllib.request.Request(
            image_url, headers={"User-Agent": "Mozilla/5.0"}
        )
        with urllib.request.urlopen(image_request, timeout=20) as response:
            with Image.open(io.BytesIO(response.read())) as coin_image:
                coin_image.convert("RGBA").resize(
                    (512, 512), Image.LANCZOS
                ).save(icon_path)
        print(f"Using the official CoinGecko {coin_code} icon.")
        record_icon(
            "CoinGecko", "review_required", "Third-party logo; review applicable rights",
            False, f"https://www.coingecko.com/en/coins/{coin_ids.get(coin_code, 'bitcoin')}",
        )
        return icon_path
    except Exception as e:
        print(f"CoinGecko icon unavailable; drawing a local coin emblem: {e}")

    fp = get_system_font_path()
    emblem = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    draw = ImageDraw.Draw(emblem)
    for radius, alpha in ((224, 18), (204, 32), (182, 52)):
        draw.ellipse(
            (256 - radius, 256 - radius, 256 + radius, 256 + radius),
            fill=(251, 191, 36, alpha),
        )
    draw.ellipse((70, 70, 442, 442), fill="#102238", outline="#fbbf24", width=16)
    draw.ellipse((92, 92, 420, 420), outline="#fde68a", width=5)
    emblem_font = ImageFont.truetype(fp, 158)
    emblem_draw = ImageDraw.Draw(emblem)
    symbol = coin_code[:4]
    bounds = emblem_draw.textbbox((0, 0), symbol, font=emblem_font)
    emblem_draw.text(
        ((512 - (bounds[2] - bounds[0])) // 2, (512 - (bounds[3] - bounds[1])) // 2 - bounds[1]),
        symbol,
        fill="#fbbf24",
        font=emblem_font,
    )
    emblem.save(icon_path)
    print("Using a locally rendered metallic topic emblem.")
    record_icon("Original generated emblem", "original", "Original generated artwork", True)
    return icon_path
