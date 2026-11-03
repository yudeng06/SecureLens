"""
시연 준비 (7주차 중간발표): (주)한빛테크 기밀 자산 43건 + 한문 인감 1건(10주차) + 공개 양식 3건을 실제 앱 DB(database/chroma_db)에 등록
실행 (SecureLens_setup 폴더에서):
    python tools/demo_setup.py            # 비어 있는 것만 등록 (이미 등록된 ID 는 건너뜀)
    python tools/demo_setup.py --reset    # DB 를 비우고 처음부터 등록 (약 5~10분, CPU)
등록 방식은 data_gen/validate.py events 와 같다 → 시연 결과가 측정 결과와 같은 조건
  - 이미지 경로: 이미지 원본 + 문서 자산의 페이지 이미지 (문서를 화면 캡처해 올리는 경우 대응)
  - 문서 경로: Word·Excel·PDF·코드·텍스트 원본
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pandas as pd
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import config  # noqa: E402
from backend import pipeline  # noqa: E402
from database import chroma_manager as db  # noqa: E402

DS = ROOT / "dataset_hanbit"
WHITELIST = [("queries/negative/hard/NEG__approval_template_blank.docx", "표준 품의서 양식 (공개)"),
             ("queries/negative/hard/NEG__proposal_template_blank.docx", "표준 제안서 양식 (공개)"),
             ("queries/negative/hard/NEG__business_plan_template_blank.txt", "표준 사업계획서 양식 (공개)")]
# 9주차 인감 평가 세트의 한문 법인 인감 (문서 속 한문 인감 시연용, 10주차 추가)
EXTRA_IMAGES = [("seal_eval/registry/AP-11_corporate_seal_hanja.png", "AP-11", "법인 인감 (한문)", "1급 기밀")]
SUPPORTED = {".docx", ".xlsx", ".pdf", ".txt", ".md", ".csv", ".json", *config.CODE_EXTENSIONS}


def main(reset: bool):
    t0 = time.perf_counter()
    if reset:
        db.reset_all()
        print("DB 초기화 완료")
    have_img = {d["document_id"] for d in db.list_documents()}
    have_doc = {d["document_id"] for d in db.list_text_documents()}
    have_pub = {p["public_id"] for p in db.list_public()}

    for f, name in WHITELIST:
        p = DS / f
        if f"PUB-{pipeline._safe_name(p.stem)}" not in have_pub:
            pipeline.register_public(p.read_bytes(), p.name, name)
    print(f"공개 양식 {len(WHITELIST)}건 확인")

    assets = pd.read_csv(DS / "manifest/assets.csv").fillna("")
    for i, a in enumerate(assets.itertuples(), 1):
        src = DS / a.file if a.file.endswith(".png") else (DS / a.page_image if a.page_image else None)
        if src and a.asset_id not in have_img:
            pipeline.register_document(Image.open(src).convert("RGB"), a.asset_id, a.title, a.security_level_name, src.name)
        p = DS / a.file
        if p.suffix.lower() in SUPPORTED and a.asset_id not in have_doc:
            pipeline.register_file(p.read_bytes(), a.asset_id, a.title, a.security_level_name, p.name)
        print(f"  [{i:2d}/{len(assets)}] {a.asset_id} {a.title}", flush=True)
    for f, aid, title, level in EXTRA_IMAGES:
        if aid not in have_img and (DS / f).exists():
            pipeline.register_document(Image.open(DS / f).convert("RGB"), aid, title, level, Path(f).name)
            print(f"  [추가] {aid} {title}", flush=True)
    print(f"\n완료: 이미지 {len(db.list_documents())}건 · 문서 {len(db.list_text_documents())}건 · "
          f"공개 양식 {len(db.list_public())}건 ({time.perf_counter() - t0:.0f}s)")
    print("다음: python -m streamlit run frontend/app.py")


if __name__ == "__main__":
    main("--reset" in sys.argv)
