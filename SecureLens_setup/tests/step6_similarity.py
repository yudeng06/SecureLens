"""6단계: 유사도 계산 + 정책 판정 테스트
실행: python tests\\step6_similarity.py [문서ID]   (기본 CONF-001, 5단계 먼저 실행)
- 등록된 원본을 6가지로 변형해서 탐지하고, 실제 계산 결과를 표로 출력한다.
"""
import _path  # noqa: F401
import sys

from PIL import Image

import config
from backend import image_transform
from backend.pipeline import detect
from database import chroma_manager as db

doc_id = sys.argv[1] if len(sys.argv) > 1 else "CONF-001"
doc = db.get_document(doc_id)
if doc is None:
    sys.exit(f"{doc_id} 가 등록되어 있지 않습니다. 먼저 tests\\step5_chroma.py 를 실행하세요.")
original = Image.open(config.CONFIDENTIAL_DIR / doc["metadata"]["file_name"])

print(f"기준 문서: {doc_id} ({doc['metadata']['document_name']})\n")
print(f"{'테스트':<10}{'매칭':>10}{'CLIP':>8}{'OCR':>8}{'(임베딩':>9}{'n-gram)':>8}{'최종':>8}  판정")
for label, kind in image_transform.TRANSFORMS.items():
    test_img = image_transform.apply(original, kind)
    test_img.save(config.TEST_DIR / f"{doc_id}_{kind}.png")
    r = detect(test_img)
    ocr = f"{r['ocr_similarity']:.3f}" if r["ocr_similarity"] is not None else "  없음"
    matched = r["matched_metadata"]["document_id"] if r["matched"] else "-"
    det = r["ocr_detail"] or {"embedding": 0, "ngram": 0}
    print(f"{label:<10}{matched:>10}{r['clip_similarity']:8.3f}{ocr:>8}{det['embedding']:9.3f}{det['ngram']:8.3f}{r['final_similarity']:8.3f}  "
          f"{r['decision']} ({r['elapsed_sec']:.1f}s)")
