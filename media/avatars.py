"""雙主持人靜態頭像與說話／聆聽狀態素材產生。"""

import io
import os
import subprocess


def create_speaker_avatars(talk_videos):
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

        def square_crop(image, top_bias=0.5):
            width, height = image.size
            crop_size = min(width, height)
            left = (width - crop_size) // 2
            top = int((height - crop_size) * top_bias)
            return image.crop((left, top, left + crop_size, top + crop_size))
    
        def load_portrait(speaker):
            single_image_paths = (
                (f"{speaker}_single.png", f"{speaker}_single.png.png")
            )
            for image_path in single_image_paths:
                if os.path.exists(image_path):
                    with Image.open(image_path) as source:
                        return square_crop(source.convert("RGB")).copy()
    
            video_path = talk_videos.get(speaker)
            if video_path:
                try:
                    frame_bytes = subprocess.check_output(
                        [
                            "ffmpeg", "-v", "error", "-i", video_path,
                            "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-",
                        ],
                        stderr=subprocess.PIPE,
                    )
                    with Image.open(io.BytesIO(frame_bytes)) as source:
                        source.load()
                        return square_crop(source.convert("RGB")).copy()
                except (subprocess.CalledProcessError, OSError) as error:
                    details = getattr(error, "stderr", None)
                    if isinstance(details, bytes):
                        details = details.decode("utf-8", errors="replace")
                    print(
                        f"Could not capture the first frame from {video_path}; "
                        f"trying avatar.png instead. {details or error}"
                    )
    
            if os.path.exists("avatar.png"):
                with Image.open("avatar.png") as source:
                    avatar = source.convert("RGB")
                    midpoint = avatar.width // 2
                    bounds = (
                        (0, 0, midpoint, avatar.height)
                        if speaker == "cat"
                        else (midpoint, 0, avatar.width, avatar.height)
                    )
                    return square_crop(avatar.crop(bounds), top_bias=0.25).copy()
    
            raise FileNotFoundError(
                f"No still image, VTuber video frame, or avatar.png is available for {speaker}."
            )
    
        portraits = {
            speaker: load_portrait(speaker).resize((225, 225), Image.LANCZOS)
            for speaker in ("cat", "dog")
        }
        mask_large = Image.new("L", (1008, 1008), 0)
        ImageDraw.Draw(mask_large).ellipse((3, 3, 1005, 1005), fill=255)
        face_mask = mask_large.resize((225, 225), Image.LANCZOS)
        circle_mask = Image.new("L", (252, 252), 0)
        ImageDraw.Draw(circle_mask).ellipse((0, 0, 251, 251), fill=255)
        circle_mask_path = "speaker_circle_mask.png"
        circle_mask.save(circle_mask_path)
    
        assets = {"circle_mask": circle_mask_path}
        for speaker, color in (("cat", (129, 140, 248)), ("dog", (251, 191, 36))):
            portrait = portraits[speaker]
            listening_face = ImageEnhance.Brightness(portrait).enhance(0.72).convert("RGBA")
            listening = Image.new("RGBA", (225, 225), (0, 0, 0, 0))
            listening.paste(listening_face, (0, 0), face_mask)
            listening_path = f"{speaker}_avatar.png"
            listening.save(listening_path)
            assets[f"{speaker}_idle"] = listening_path
    
            ring_glow = Image.new("RGBA", (252, 252), (0, 0, 0, 0))
            ImageDraw.Draw(ring_glow).ellipse(
                (6, 6, 246, 246), outline=(*color, 220), width=15
            )
            ring = ring_glow.filter(ImageFilter.GaussianBlur(14))
            ring_draw = ImageDraw.Draw(ring)
            ring_draw.ellipse((6, 6, 246, 246), outline=(*color, 255), width=9)
            ring_draw.ellipse((15, 15, 237, 237), outline=(255, 255, 255, 180), width=2)
            ring_path = f"{speaker}_avatar_ring.png"
            ring.save(ring_path)
            assets[f"{speaker}_ring"] = ring_path
    
            speaking_face = ImageEnhance.Brightness(portrait).enhance(1.18).convert("RGBA")
            speaking = Image.new("RGBA", (252, 252), (0, 0, 0, 0))
            speaking.paste(speaking_face, (14, 14), face_mask)
            speaking.alpha_composite(ring)
            speaking_path = f"{speaker}_avatar_speaking.png"
            speaking.save(speaking_path)
            assets[f"{speaker}_speaking"] = speaking_path
    
        return assets
