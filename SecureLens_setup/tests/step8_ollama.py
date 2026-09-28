"""8단계: Ollama 연동 테스트
실행: python tests\\step8_ollama.py   (Ollama 앱 실행 + llama3 설치 필요)
- CLIP/OCR 은 Python 에서, 설명문 생성만 Ollama 에서 수행됨을 확인한다.
"""
import _path  # noqa: F401

from PIL import Image

import config
from backend import image_transform, ollama_client
from backend.pipeline import detect
from database import chroma_manager as db

ok, msg = ollama_client.is_available()
print(msg)
if not ok:
    raise SystemExit(1)

doc = db.get_document("CONF-001")
img = image_transform.apply(Image.open(config.CONFIDENTIAL_DIR / doc["metadata"]["file_name"]), "rotation")
r = detect(img)
print(f"\n판정: {r['decision']}  최종 {r['final_similarity']:.3f}\n")
print(ollama_client.explain_detection(r))
