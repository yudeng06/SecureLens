"""
CLIP 이미지 임베딩 모듈 (OpenCLIP, Python 프로세스 내부에서 실행)

- Ollama와 무관하다. PyTorch + open_clip 으로 직접 모델을 로드한다.
- 출력 벡터는 L2 정규화되어 있으므로 내적 = 코사인 유사도.
"""
from __future__ import annotations

import threading

import numpy as np
import open_clip
import torch
from PIL import Image, ImageOps

import config

_model = None
_preprocess = None
_lock = threading.Lock()


def load_model():
    """모델을 한 번만 로드해서 재사용 (첫 실행 시 약 350MB 다운로드)."""
    global _model, _preprocess
    with _lock:
        if _model is None:
            model, _, preprocess = open_clip.create_model_and_transforms(
                config.CLIP_MODEL_NAME, pretrained=config.CLIP_PRETRAINED
            )
            model.eval().to(config.DEVICE)
            _model, _preprocess = model, preprocess
    return _model, _preprocess


def _to_rgb_on_white(image: Image.Image) -> Image.Image:
    """투명 배경(PNG)을 흰 배경으로 합쳐 RGB로 변환."""
    if image.mode in ("RGBA", "LA", "P"):
        image = image.convert("RGBA")
        bg = Image.new("RGBA", image.size, (255, 255, 255, 255))
        image = Image.alpha_composite(bg, image)
    return image.convert("RGB")


def rotate_white(image: Image.Image, angle: float) -> Image.Image:
    """흰 배경으로 채우며 회전 (expand=True 로 잘림 없음)."""
    if angle % 360 == 0:
        return image
    return _to_rgb_on_white(image).rotate(angle, expand=True, fillcolor=(255, 255, 255))


def trim_white(image: Image.Image, pad_ratio: float = 0.01) -> Image.Image:
    """
    바깥쪽 흰 여백 제거. 회전을 되돌린 이미지는 큰 흰 캔버스 가운데 문서가 작게 놓이므로
    여백을 잘라 원본과 같은 구도로 맞춘다. (등록 이미지·업로드 이미지에 동일하게 적용)
    """
    rgb = _to_rgb_on_white(image)
    gray = np.asarray(rgb.convert("L"))
    ys, xs = np.where(gray < 235)
    if len(xs) == 0:
        return rgb
    pad = int(max(rgb.size) * pad_ratio)
    box = (max(xs.min() - pad, 0), max(ys.min() - pad, 0),
           min(xs.max() + pad + 1, rgb.width), min(ys.max() + pad + 1, rgb.height))
    return rgb.crop(box)


@torch.no_grad()
def embed_images(images: list[Image.Image]) -> np.ndarray:
    model, preprocess = load_model()
    batch = torch.stack([preprocess(trim_white(im)) for im in images]).to(config.DEVICE)
    feats = model.encode_image(batch)
    feats = feats / feats.norm(dim=-1, keepdim=True)
    return feats.cpu().numpy().astype(np.float32)


def embed_image(image: Image.Image) -> np.ndarray:
    """이미지 1장 → 정규화된 512차원 벡터."""
    return embed_images([image])[0]


def embed_image_tta(image: Image.Image, angles: list[int] | None = None) -> dict:
    """
    회전·반전 우회 대응용: 업로드 이미지를 여러 각도로 되돌려 본 임베딩들.
    반환: {각도(int) 또는 "mirror": 벡터}. 검색 시 가장 높은 유사도를 주는 쪽을 채택한다.
    """
    angles = angles or config.CLIP_TTA_ANGLES
    keys: list = list(angles)
    images = [rotate_white(image, a) for a in angles]
    if config.CLIP_TTA_MIRROR:
        keys.append("mirror")
        images.append(ImageOps.mirror(_to_rgb_on_white(image)))
    vecs = embed_images(images)
    return dict(zip(keys, vecs))
