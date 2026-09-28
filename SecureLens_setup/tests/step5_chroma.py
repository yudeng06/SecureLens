"""5단계: ChromaDB 등록 테스트
실행: python tests\\step5_chroma.py
- dataset/ 의 테스트용 기밀 이미지 5건을 등록하고 목록을 출력한다.
- 이미 등록돼 있으면 덮어쓴다(upsert).
"""
import _path  # noqa: F401

from PIL import Image

import config
from backend.pipeline import register_document
from database import chroma_manager as db

SEED = [
    ("CONF-001", "무선 핸드헬드 바코드 스캐너 하우징 도면", "1급 기밀", "CONF-001_original.png"),
    ("CONF-002", "3분기 내부업무보고서", "1급 기밀", "CONF-002_screenshot.png"),
    ("CONF-003", "스마트 재고관리 시스템 기술 사양서", "2급 기밀", "CONF-003_screenshot.png"),
    ("CONF-004", "팀 회의록", "2급 기밀", "CONF-004_screenshot.png"),
    ("CONF-005", "소스코드 화면 캡처", "3급 기밀", "CONF-005_screenshot.png"),
]

for doc_id, name, level, file in SEED:
    r = register_document(Image.open(config.DATASET_DIR / file), doc_id, name, level, file)
    print(f"[등록] {doc_id}  OCR {r['ocr_chars']:4d}자  dim={r['embedding_dim']}  {r['elapsed_sec']:.1f}s")

print(f"\n이미지 컬렉션: {db.image_collection().count()}건 / 텍스트 컬렉션: {db.text_collection().count()}건")
for m in db.list_documents():
    print(f"  {m['document_id']} | {m['security_level']} | {m['document_name']} | {m['file_name']} | OCR: {m['ocr_text'][:40]}...")
