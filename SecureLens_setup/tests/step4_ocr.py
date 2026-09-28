"""4단계: OCR 테스트 (Tesseract kor+eng)
실행: python tests\\step4_ocr.py
확인: 한글이 깨지지 않고 읽혀야 함. 회전 이미지는 보정 각도가 찍혀야 함
"""
import _path  # noqa: F401
import time

from PIL import Image

import config
from ai import ocr_model
from backend import image_transform

img = Image.open(config.DATASET_DIR / "CONF-001_original.png")
for kind in ["original", "rotation", "crop"]:
    t = time.perf_counter()
    r = ocr_model.extract_text(image_transform.apply(img, kind))
    print(f"\n=== {kind}: {r['chars']}자, 보정각도 {r['angle']}°, {time.perf_counter() - t:.1f}s")
    print(r["text"][:300])
