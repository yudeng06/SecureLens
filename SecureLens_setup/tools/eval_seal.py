"""
인감 평가 (9주차) — 문서 속 인감 · 한문 인감 (dataset_hanbit/seal_eval, data_gen/gen_seal_eval.py 로 생성)

1) 인영 대조 기준값(SEAL_MATCH_TH) 근거: calib 음성(타사 인감)의 인영 일치도 최댓값 + 여유 0.02.
   → 결과를 보고 고른 값이 아니라 calib 음성에서 계산한 값이고, 성능은 test 로만 확인한다.
2) 인감 기능 끔 / 켬 으로 같은 쿼리를 판정해 비교 (결과: dataset_hanbit/baseline/results_seal.csv)

실행: python tools/eval_seal.py   (모델 필요, 수 분. 임시 DB 사용 — database/chroma_db 는 건드리지 않음)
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

_tmp = Path(tempfile.mkdtemp(prefix="securelens_seal_"))
config.CHROMA_DIR, config.CONFIDENTIAL_DIR = _tmp / "chroma", _tmp / "confidential"
config.CONFIDENTIAL_DIR.mkdir(parents=True)
config.AUDIT_LOG_PATH, config.POLICY_SETTINGS_PATH = _tmp / "audit.jsonl", _tmp / "policy.json"

from ai import seal  # noqa: E402
from backend import pipeline  # noqa: E402

DS = ROOT / "dataset_hanbit"
SE = DS / "seal_eval"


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
    pipeline.register_document(Image.open(SE / "registry/AP-11_corporate_seal_hanja.png").convert("RGB"),
                               "AP-11", "법인 인감 (한문)", "1급 기밀", "AP-11_corporate_seal_hanja.png")


def threshold(man: pd.DataFrame) -> float:
    """calib 음성 쿼리 속 인감의 인영 일치도 최댓값 (등록 인감 전체 대상) + 0.02.
    calib 음성 = 인감 평가 세트의 calib 음성 + 기존 데이터셋(queries.csv)의 calib 음성 이미지 중 인감이 보이는 것."""
    assets = pipeline._seal_assets()
    main = pd.read_csv(DS / "manifest/queries.csv")
    main = main[(main.split == "calib") & (main.label == 0) & (main.modality == "image")]
    files = list(man[(man.split == "calib") & (man.label == 0)].file) + list(main.file)
    worst, rows = 0.0, []
    for f in files:
        for s in seal.find_seals(Image.open(DS / f)):
            m = seal.ink_mask(s["norm"])
            if m is None:
                continue
            for aid, a in assets.items():
                v = seal.impression_score(m, a["mask"])
                rows.append((f, aid, round(v, 3)))
                worst = max(worst, v)
    print(f"인감 자산: {sorted(assets)}")
    top = max(rows, key=lambda r: r[2]) if rows else None
    print(f"calib 음성 인영 일치도 최댓값 {worst:.3f} (calib 음성 {len(files)}건 중 인감 비교 {len(rows)}쌍, 최댓값: {top})"
          f" → 기준값 {worst + 0.02:.2f}")
    return round(worst + 0.02, 2)


def run(man: pd.DataFrame, use_seal: bool) -> list[dict]:
    config.USE_SEAL = use_seal
    out = []
    for q in man.itertuples():
        r = pipeline.detect(Image.open(DS / q.file).convert("RGB"))
        top = (r.get("matched_metadata") or {}).get("document_id", "").split("#")[0]
        out.append({"query_id": q.query_id, "file": q.file, "label": q.label, "original_id": q.original_id,
                    "kind": q.kind, "split": q.split, "seal": "on" if use_seal else "off",
                    "decision": r["similarity_decision"], "score": round(r["final_similarity"], 4), "top1": top,
                    "correct": (top == q.original_id) if q.label else r["similarity_decision"] == "ALLOW",
                    "rule": r["score_method"][:80]})
    return out


def main():
    man = pd.read_csv(SE / "manifest.csv").fillna("")
    man["file"] = man.file.str.replace("^seal_eval/", "seal_eval/", regex=True)
    register()
    th = threshold(man)
    if abs(th - config.SEAL_MATCH_TH) > 1e-9:
        print(f"※ config.SEAL_MATCH_TH({config.SEAL_MATCH_TH}) 와 계산값({th})이 다름 → 계산값으로 측정")
        config.SEAL_MATCH_TH = th
    df = pd.DataFrame(run(man, False) + run(man, True))
    df.to_csv(DS / "baseline/results_seal.csv", index=False, encoding="utf-8-sig")
    df["flag"] = df.decision.isin(["BLOCK", "WARNING"])
    for split in ("calib", "test"):
        print(f"\n===== {split} =====")
        t = df[df.split == split].groupby(["kind", "seal"]).agg(n=("flag", "size"), 탐지=("flag", "mean"),
                                                              정답=("correct", "mean")).unstack("seal")
        print(t.round(2).to_string())
    for seal_on in ("off", "on"):
        d = df[df.seal == seal_on]
        pos, neg = d[d.label == 1], d[d.label == 0]
        print(f"\n[인감 기능 {seal_on}] 양성 {len(pos)}건 탐지 {pos.flag.mean():.1%} (정답 자산 {pos.correct.mean():.1%}) · "
              f"음성 {len(neg)}건 오탐 {neg.flag.mean():.1%}  | test 양성 {pos[pos.split == 'test'].flag.mean():.1%} · "
              f"test 오탐 {neg[neg.split == 'test'].flag.mean():.1%}")


if __name__ == "__main__":
    main()
