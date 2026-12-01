"""
도면 일부 대조 평가 (14주차, 2026-12-02) — dataset_hanbit/drawing_eval (data_gen/gen_drawing_eval.py 로 생성)

1) 기준값(DRAWING_MIN_CELLS) 근거: calib 쪽 '틀린 짝'의 퍼진 칸 수 최댓값 + 2
   - 틀린 짝 = 음성 쿼리(공개 안내도 조각 + 기존 이미지 음성 calib)가 아무 도면과 맞은 값,
              양성 조각이 '자기 도면이 아닌 다른 도면'과 맞은 값
   → 결과를 보고 고른 값이 아니라 calib 에서 계산한 값이고, 성능은 test 로 확인한다.
2) 도면 대조 끔 / 켬 으로 같은 쿼리를 전체 파이프라인에 넣어 비교
   (결과: dataset_hanbit/baseline/results_drawing.csv, 콘솔 요약)

실행: python tools/eval_drawing.py   (모델 필요, 수 분. 임시 DB 사용 — database/chroma_db 는 건드리지 않음)
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import pandas as pd
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import config  # noqa: E402

_tmp = Path(tempfile.mkdtemp(prefix="securelens_drawing_"))
config.CHROMA_DIR, config.CONFIDENTIAL_DIR = _tmp / "chroma", _tmp / "confidential"
config.CONFIDENTIAL_DIR.mkdir(parents=True)
config.AUDIT_LOG_PATH, config.POLICY_SETTINGS_PATH = _tmp / "audit.jsonl", _tmp / "policy.json"

from ai import drawing  # noqa: E402
from backend import pipeline  # noqa: E402

DS = ROOT / "dataset_hanbit"
FLAG = {"BLOCK", "WARNING"}


def register():
    for f in ["queries/negative/hard/NEG__approval_template_blank.docx",
              "queries/negative/hard/NEG__proposal_template_blank.docx",
              "queries/negative/hard/NEG__business_plan_template_blank.txt"]:
        pipeline.register_public((DS / f).read_bytes(), Path(f).name, "표준 양식 (공개)")
    assets = pd.read_csv(DS / "manifest/assets.csv").fillna("")
    for a in assets.itertuples():
        src = DS / a.file if a.file.endswith(".png") else (DS / a.page_image if a.page_image else None)
        if src:
            pipeline.register_document(Image.open(src).convert("RGB"), a.asset_id, a.title, a.security_level_name, src.name)


def threshold(dq: pd.DataFrame, refs: dict) -> tuple[int, pd.DataFrame]:
    """calib 의 '틀린 짝' 최대 칸 수 + 2"""
    iq = pd.read_csv(DS / "manifest/queries.csv")
    neg_img = iq[(iq.modality == "image") & (iq.label == 0) & (iq.split == "calib")]
    wrong = []
    for q in list(dq[dq.split == "calib"].itertuples()) + list(neg_img.itertuples()):
        fq = drawing.features(Image.open(DS / q.file).convert("RGB"))
        for aid, fr in refs.items():
            if q.label == 1 and aid == q.original_id:
                continue
            m = drawing.match(fq, fr)
            if m["plausible"]:
                wrong.append({"file": q.file, "ref": aid, **m})
    w = pd.DataFrame(wrong)
    worst = int(w.cells.max()) if len(w) else 0
    return worst + 2, w.sort_values("cells", ascending=False).head(5)


def main():
    register()
    refs = pipeline._drawing_refs()
    print("도면 자산:", {k: f"{v['n_all']}점 중 공통 양식 {v['n_common']}점 제외" for k, v in refs.items()})
    dq = pd.read_csv(DS / "drawing_eval/manifest.csv")
    th, worst = threshold(dq, refs)
    print(f"\n기준값 근거: calib 틀린 짝 최대 {th - 2}칸 → DRAWING_MIN_CELLS = {th} (현재 설정 {config.DRAWING_MIN_CELLS})")
    print(worst.to_string(index=False))

    rows = []
    for on in (False, True):
        config.USE_DRAWING_MATCH = on
        for q in dq.itertuples():
            r = pipeline.detect(Image.open(DS / q.file).convert("RGB"))
            top = r["matched_metadata"]["document_id"] if r.get("matched_metadata") else ""
            rows.append({"mode": "켬" if on else "끔", "query_id": q.query_id, "file": q.file, "label": q.label,
                         "original_id": q.original_id, "ratio": q.ratio, "position": q.position, "split": q.split,
                         "decision": r["similarity_decision"], "top1": top, "correct_match": top == q.original_id,
                         "method": r["score_method"]})
    df = pd.DataFrame(rows)
    df["flagged"] = df.decision.isin(FLAG)
    out = DS / "baseline/results_drawing.csv"
    df.to_csv(out, index=False, encoding="utf-8-sig")
    print(f"\n결과 → {out}")
    for mode, g in df.groupby("mode", sort=False):
        pos, neg = g[g.label == 1], g[g.label == 0]
        hit = pos.flagged & pos.correct_match
        print(f"\n[도면 대조 {mode}] 양성 탐지(정답 도면) {hit.mean():.1%} ({hit.sum()}/{len(pos)}) · 음성 오탐 {neg.flagged.mean():.1%}")
        print("  면적별:", pos.assign(h=hit).groupby("ratio").h.mean().round(3).to_dict())
        print("  split별 (탐지 / 오탐):", {s: (round((x[x.label == 1].flagged & x[x.label == 1].correct_match).mean(), 3),
                                          round(x[x.label == 0].flagged.mean(), 3)) for s, x in g.groupby("split")})


if __name__ == "__main__":
    main()
