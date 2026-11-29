"""主題圖示生成：Gemini 圖像優先，CoinGecko 圖示與本地徽章備援。"""


def generate_topic_icon(topic_summary, coin_code, script_writer, get_system_font_path):
    import base64
    import io
    import json
    import os
    import urllib.request
    from PIL import Image, ImageDraw, ImageFont
    icon_path = "topic_icon.png"
    coin_ids = {
        "BTC": "bitcoin", "ETH": "ethereum", "SOL": "solana",
        "XRP": "ripple", "ADA": "cardano", "ZEC": "zcash",
    }
    coin_code = str(coin_code or "BTC").upper()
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
        return icon_path
    except Exception as e:
        print(f"Topic image generation failed; trying the official coin icon: {e}")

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
    return icon_path
