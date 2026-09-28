"""3단계: CLIP 이미지 임베딩 테스트
실행: python tests\\step3_clip.py
확인: 벡터 차원 512, 같은 문서의 변형끼리 유사도가 다른 문서보다 높아야 함
"""
import _path  # noqa: F401
import time

from PIL import Image

import config
from ai import clip_model
from backend.similarity import clip_similarity_tta, cosine

D = config.DATASET_DIR
t = time.perf_counter()
clip_model.load_model()
print(f"[OK] CLIP 로드: {config.CLIP_MODEL_NAME}/{config.CLIP_PRETRAINED} ({time.perf_counter() - t:.1f}s)")

orig = clip_model.embed_image(Image.open(D / "CONF-001_original.png"))
print(f"[OK] 벡터 차원: {orig.shape}, L2 norm = {(orig ** 2).sum() ** 0.5:.3f}")

print("\nCONF-001_original 과의 유사도      raw     회전TTA")
for name in ["CONF-001_original", "CONF-001_rotation", "CONF-001_crop", "CONF-001_resize",
             "CONF-001_screenshot", "CONF-003_screenshot", "CONF-005_screenshot"]:
    img = Image.open(D / f"{name}.png")
    raw = cosine(clip_model.embed_image(img), orig)
    tta, angle = clip_similarity_tta(clip_model.embed_image_tta(img), orig)
    print(f"  {name:<24} {raw:7.3f}   {tta:7.3f} (보정 {angle}°)")
