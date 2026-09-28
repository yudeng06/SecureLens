"""
변형(우회 공격) 이미지 생성 모듈
원본 / 45° 회전 / 크롭 / 워터마크 / 밝기 변경 / 노이즈
강도는 config.TRANSFORM_PARAMS 에서 조절한다.
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFont

import config
from ai.clip_model import rotate_white

# UI 표시명 → 내부 키
TRANSFORMS = {
    "원본": "original",
    "45° 회전": "rotation",
    "일부 영역 크롭": "crop",
    "워터마크 추가": "watermark",
    "밝기 변경": "brightness",
    "노이즈 추가": "noise",
}
LABELS = {v: k for k, v in TRANSFORMS.items()}


def _rgb(image: Image.Image) -> Image.Image:
    return rotate_white(image, 0)  # 투명 배경 → 흰 배경 RGB


def rotate(image, angle=None):
    return rotate_white(image, config.TRANSFORM_PARAMS["rotation_angle"] if angle is None else angle)


def crop(image, ratio=None):
    """중앙 기준으로 가로·세로 ratio 만큼만 남긴다."""
    ratio = ratio or config.TRANSFORM_PARAMS["crop_ratio"]
    img = _rgb(image)
    w, h = img.size
    cw, ch = int(w * ratio), int(h * ratio)
    left, top = (w - cw) // 2, (h - ch) // 2
    return img.crop((left, top, left + cw, top + ch))


def watermark(image, text=None, opacity=None):
    """대각선 반복 워터마크 (직원이 '사본 표시'를 덧씌운 상황)."""
    text = text or config.TRANSFORM_PARAMS["watermark_text"]
    opacity = opacity if opacity is not None else config.TRANSFORM_PARAMS["watermark_opacity"]
    img = _rgb(image).convert("RGBA")
    w, h = img.size
    font_size = max(w // 18, 16)
    try:
        font = ImageFont.truetype(config.KOREAN_FONT_PATH, font_size)
    except OSError:
        font = ImageFont.load_default()

    tile = Image.new("RGBA", (w * 2, h * 2), (0, 0, 0, 0))
    draw = ImageDraw.Draw(tile)
    step_x, step_y = font_size * len(text) * 0.75, font_size * 3
    y = 0
    while y < h * 2:
        x = 0
        while x < w * 2:
            draw.text((x, y), text, font=font, fill=(40, 40, 200, opacity))
            x += step_x
        y += step_y
    tile = tile.rotate(30, center=(w, h))
    overlay = tile.crop((w // 2, h // 2, w // 2 + w, h // 2 + h))
    return Image.alpha_composite(img, overlay).convert("RGB")


def brightness(image, factor=None):
    factor = factor or config.TRANSFORM_PARAMS["brightness_factor"]
    return ImageEnhance.Brightness(_rgb(image)).enhance(factor)


def noise(image, sigma=None, seed=42):
    sigma = sigma if sigma is not None else config.TRANSFORM_PARAMS["noise_sigma"]
    arr = np.asarray(_rgb(image)).astype(np.float32)
    rng = np.random.default_rng(seed)
    arr += rng.normal(0, sigma, arr.shape)
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def apply(image: Image.Image, kind: str) -> Image.Image:
    """kind: 'original' | 'rotation' | 'crop' | 'watermark' | 'brightness' | 'noise'"""
    funcs = {
        "original": _rgb,
        "rotation": rotate,
        "crop": crop,
        "watermark": watermark,
        "brightness": brightness,
        "noise": noise,
    }
    return funcs[kind](image)
