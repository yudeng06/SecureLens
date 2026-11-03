"""
OCR 경량화 실험 (10주차) — 판정 속도 중 가장 오래 걸리는 OCR 을 줄일 수 있는지

설정 후보: OCR 전 축소 크기(OCR_MAX_SIDE) × 재시도 각도 수(OCR_RETRY_ANGLES)
지표 (calib 이미지 쿼리로만 고름 → test 는 data_gen/validate.py image 로 확인):
  - 1건 평균 OCR 시간 (초)
  - 양성: 원본 자산 글자(기준 설정 2400px 로 읽은 등록 이미지)의 3-gram 중 쿼리에서 읽힌 비율 (내용 보존율)
  - 양성 중 '읽기 실패'(OCR 점수 < OCR_MIN_CHARS) 비율
결과: dataset_hanbit/baseline/results_ocr_speed.csv + 콘솔 요약

실행: python tools/ocr_speed.py [--split calib|test]   (모델 불필요, Tesseract 만 사용. 수 분)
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
from ai import ocr_model  # noqa: E402
from backend.similarity import ngram_containment  # noqa: E402

DS = ROOT / "dataset_hanbit"
FULL = [-15, 15, -30, 30, -45, 45, 90, -90, 180]   # 9주차까지의 재시도 각도
SHORT = [-15, 15, 90, -90, 180]           # 45°·30° 처럼 실제 우회에서 드문 각도를 뺀 재시도
SETTINGS = [("기준 2400px · 재시도 9각", 2400, FULL),
            ("1800px · 재시도 9각", 1800, FULL),
            ("1400px · 재시도 9각", 1400, FULL),
            ("2400px · 재시도 5각", 2400, SHORT),
            ("1800px · 재시도 5각", 1800, SHORT)]


def apply(side: int, angles: list[int]) -> None:
    config.OCR_MAX_SIDE, config.OCR_RETRY_ANGLES = side, angles


def reference_texts(asset_ids: set[str]) -> dict[str, str]:
    """등록 자산 이미지의 글자 (기준 설정으로 한 번만 읽음)."""
    apply(2400, FULL)
    assets = pd.read_csv(DS / "manifest/assets.csv").fillna("").set_index("asset_id")
    out = {}
    for aid in sorted(asset_ids):
        a = assets.loc[aid]
        src = a.file if a.file.endswith(".png") else a.page_image
        if src:
            out[aid] = ocr_model.extract_text(Image.open(DS / src).convert("RGB"))["text"]
    return out


def main():
    split = sys.argv[sys.argv.index("--split") + 1] if "--split" in sys.argv else "calib"
    q = pd.read_csv(DS / "manifest/queries.csv").fillna("")
    q = q[(q.modality == "image") & (q.split == split)]
    refs = reference_texts(set(q[q.label == 1].original_id))
    images = {r.query_id: Image.open(DS / r.file).convert("RGB") for r in q.itertuples()}
    rows = []
    for name, side, angles in SETTINGS:
        apply(side, angles)
        for r in q.itertuples():
            t0 = time.perf_counter()
            o = ocr_model.extract_text(images[r.query_id])
            sec = time.perf_counter() - t0
            ref = refs.get(r.original_id, "") if r.label else ""
            rows.append({"setting": name, "max_side": side, "retries": len(angles), "query_id": r.query_id,
                         "label": r.label, "variant": r.variant, "sec": round(sec, 3), "chars": o["chars"],
                         "weak": o["score"] < config.OCR_MIN_CHARS,
                         "retention": round(ngram_containment(ref, o["text"]), 4) if ref and o["text"] else 0.0})
        d = pd.DataFrame([x for x in rows if x["setting"] == name])
        pos = d[d.label == 1]
        print(f"{name:22s} 평균 {d.sec.mean():.2f}s (최대 {d.sec.max():.1f}s) · 양성 내용 보존 {pos.retention.mean():.3f}"
              f" · 읽기 실패 {pos.weak.mean():.1%}", flush=True)
    df = pd.DataFrame(rows)
    df.to_csv(DS / f"baseline/results_ocr_speed_{split}.csv", index=False, encoding="utf-8-sig")
    base = df[df.setting == SETTINGS[0][0]].set_index("query_id")
    print(f"\n[{split}] 기준 대비 (양성 {int((base.label == 1).sum())}건 · 음성 {int((base.label == 0).sum())}건)")
    for name, *_ in SETTINGS[1:]:
        d = df[df.setting == name].set_index("query_id")
        pos = d.label == 1
        drop = (base.retention[pos] - d.retention[pos])
        print(f"  {name:22s} 시간 {d.sec.mean() / base.sec.mean():.0%} · 보존율 {d.retention[pos].mean() - base.retention[pos].mean():+.3f}"
              f" · 보존율 0.1 이상 떨어진 양성 {int((drop > 0.1).sum())}건")


if __name__ == "__main__":
    main()
