"""9단계: 전체 통합 테스트
실행: python tests\\step9_integration.py
- 등록된 모든 기밀 문서 × 6가지 변형을 탐지 (양성 테스트)
- 기밀이 아닌 이미지를 탐지 (음성 테스트: ALLOW 가 나와야 정상)
- 결과를 tests/results_integration.csv 로 저장
"""
import _path  # noqa: F401

import numpy as np
import pandas as pd
from PIL import Image, ImageDraw, ImageFont

import config
from backend import image_transform
from backend.pipeline import detect
from database import chroma_manager as db

rows = []
docs = db.list_documents()
if not docs:
    raise SystemExit("등록된 문서가 없습니다. tests\\step5_chroma.py 를 먼저 실행하세요.")

for m in docs:
    original = Image.open(config.CONFIDENTIAL_DIR / m["file_name"])
    for label, kind in image_transform.TRANSFORMS.items():
        r = detect(image_transform.apply(original, kind))
        rows.append({
            "구분": "양성", "원본": m["document_id"], "테스트": label,
            "매칭": r["matched_metadata"]["document_id"] if r["matched"] else "-",
            "CLIP": round(r["clip_similarity"], 3),
            "OCR": None if r["ocr_similarity"] is None else round(r["ocr_similarity"], 3),
            "최종": round(r["final_similarity"], 3), "판정": r["similarity_decision"],
        })
        print(rows[-1])


# ── 음성 테스트: 기밀과 무관한 이미지 ──
def text_image(lines):
    img = Image.new("RGB", (1600, 1100), "white")
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(config.KOREAN_FONT_PATH, 36)
    for i, line in enumerate(lines):
        d.text((100, 100 + i * 70), line, fill="black", font=f)
    return img


rng = np.random.default_rng(0)
negatives = {
    "점심 메뉴 공지": text_image(["사내 식당 10월 점심 메뉴 안내", "월: 김치찌개, 화: 돈까스",
                               "수: 비빔밥, 목: 짜장면, 금: 카레", "문의: 총무팀 내선 1234"]),
    "풍경(랜덤 그라데이션)": Image.fromarray(
        (np.linspace(0, 255, 800)[None, :, None] * np.ones((600, 1, 3)) * rng.uniform(0.3, 1, 3)).astype(np.uint8)),
    "빈 흰 종이": Image.new("RGB", (1600, 1100), "white"),
}
for label, img in negatives.items():
    img.save(config.TEST_DIR / f"negative_{label.split('(')[0].strip()}.png")
    r = detect(img)
    rows.append({
        "구분": "음성", "원본": "-", "테스트": label,
        "매칭": r["matched_metadata"]["document_id"] if r["matched"] else "-",
        "CLIP": round(r["clip_similarity"], 3),
        "OCR": None if r["ocr_similarity"] is None else round(r["ocr_similarity"], 3),
        "최종": round(r["final_similarity"], 3), "판정": r["similarity_decision"],
    })
    print(rows[-1])

df = pd.DataFrame(rows)
out = config.BASE_DIR / "tests" / "results_integration.csv"
df.to_csv(out, index=False, encoding="utf-8-sig")
print("\n", df.to_string(index=False))
print(f"\n저장: {out}")
