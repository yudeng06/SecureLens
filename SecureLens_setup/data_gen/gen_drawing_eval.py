"""
도면 일부 평가셋 생성 (14주차, 2026-12-02) → dataset_hanbit/drawing_eval/

양성: 등록 도면 7종(이름 기준 도면 자산) × 면적 25·40·60% × 위치 5곳(네 모서리·가운데) = 105장
음성: 도면처럼 생긴 공개 자료(방문객 안내도 · 공개 검색 아키텍처 그림) × 같은 크롭 = 30장
split: 왼쪽 위·오른쪽 아래·가운데 = calib (기준값 계산용) / 오른쪽 위·왼쪽 아래 = test (성능 확인용)

실행: python data_gen/gen_drawing_eval.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import config  # noqa: E402

DS = ROOT / "dataset_hanbit"
OUT = DS / "drawing_eval"
RATIOS = (0.25, 0.40, 0.60)
POS = {"tl": "왼쪽위", "tr": "오른쪽위", "bl": "왼쪽아래", "br": "오른쪽아래", "c": "가운데"}
CALIB = {"tl", "br", "c"}
NEG = {"visitor_map": "queries/negative/hard/neg_center_visitor_map.png",
       "public_architecture": "queries/negative/hard/neg_public_search_architecture.png"}


def crops(im: Image.Image):
    W, H = im.size
    for r in RATIOS:
        cw, ch = int(W * r ** 0.5), int(H * r ** 0.5)   # 면적 비율 r (가로·세로 각각 √r)
        boxes = {"tl": (0, 0), "tr": (W - cw, 0), "bl": (0, H - ch), "br": (W - cw, H - ch),
                 "c": ((W - cw) // 2, (H - ch) // 2)}
        for k, (x, y) in boxes.items():
            yield r, k, im.crop((x, y, x + cw, y + ch))


def main():
    (OUT / "queries").mkdir(parents=True, exist_ok=True)
    assets = pd.read_csv(DS / "manifest/assets.csv").fillna("")
    dr = assets[assets.title.str.contains(config.DRAWING_NAME_PATTERN, regex=True) & assets.file.str.endswith(".png")]
    rows = []
    for a in dr.itertuples():
        for r, k, c in crops(Image.open(DS / a.file).convert("RGB")):
            f = f"drawing_eval/queries/{a.asset_id}__crop{int(r * 100)}_{k}.png"
            c.save(DS / f)
            rows.append({"query_id": f"DRW-{len(rows) + 1:03d}", "file": f, "label": 1, "original_id": a.asset_id,
                         "title": a.title, "ratio": r, "position": POS[k], "split": "calib" if k in CALIB else "test"})
    for name, src in NEG.items():
        for r, k, c in crops(Image.open(DS / src).convert("RGB")):
            f = f"drawing_eval/queries/NEG__{name}__crop{int(r * 100)}_{k}.png"
            c.save(DS / f)
            rows.append({"query_id": f"DRW-{len(rows) + 1:03d}", "file": f, "label": 0, "original_id": "",
                         "title": name, "ratio": r, "position": POS[k], "split": "calib" if k in CALIB else "test"})
    pd.DataFrame(rows).to_csv(OUT / "manifest.csv", index=False, encoding="utf-8-sig")
    print(f"도면 {len(dr)}종 → 양성 {sum(r['label'] for r in rows)}장 · 음성 {sum(1 - r['label'] for r in rows)}장 → {OUT}")


if __name__ == "__main__":
    main()
