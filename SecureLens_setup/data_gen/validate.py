"""
dataset_hanbit 검증 + 베이스라인 측정 (현재 SecureLens 파이프라인 그대로 사용)
- 임시 ChromaDB(스크래치 폴더)에 등록하므로 git 으로 관리되는 database/chroma_db 는 건드리지 않는다.
실행: python data_gen/validate.py text     # 문서·코드·개인정보 (수 분)  [--no-whitelist: 공개 양식 등록 없이]
      python data_gen/validate.py image    # 이미지 CLIP+OCR (수십 분)
      python data_gen/validate.py image_variants   # 등록용 변형본까지 함께 등록 (팀 리스크 공식의 T 계산용)
결과: dataset_hanbit/baseline/results_{text|image}.csv + 콘솔 요약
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

_tmp = Path(tempfile.mkdtemp(prefix="securelens_validate_"))
config.CHROMA_DIR = _tmp / "chroma"
config.CONFIDENTIAL_DIR = _tmp / "confidential"
config.CONFIDENTIAL_DIR.mkdir(parents=True)

from backend import pipeline  # noqa: E402

DS = ROOT / "dataset_hanbit"
OUT = DS / "baseline"
# 공개 양식 화이트리스트 (회사가 표준 빈 양식을 '공개'로 등록했다는 가정, 2026-10-06~)
# ※ 이 3개 파일 자체도 음성 쿼리이므로, 화이트리스트 조건의 결과임을 보고서에 명시할 것. 끄려면 --no-whitelist
WHITELIST = ["queries/negative/hard/NEG__approval_template_blank.docx",
             "queries/negative/hard/NEG__proposal_template_blank.docx",
             "queries/negative/hard/NEG__business_plan_template_blank.txt"]
USE_WHITELIST = "--no-whitelist" not in sys.argv


def register_whitelist():
    if USE_WHITELIST:
        for f in WHITELIST:
            p = DS / f
            pipeline.register_public(p.read_bytes(), p.name, "표준 양식 (공개)")
        print(f"공개 양식 화이트리스트 {len(WHITELIST)}건 등록", flush=True)


SUPPORTED = {".docx", ".xlsx", ".pdf", ".txt", ".md", ".csv", ".json", *config.CODE_EXTENSIONS}


def summarize(df: pd.DataFrame, name: str):
    df["flagged"] = df["decision"].isin(["BLOCK", "WARNING"])
    pos, neg = df[df.label == 1], df[df.label == 0]
    print(f"\n===== {name} =====")
    print(f"양성 {len(pos)}건: 탐지(BLOCK/WARNING) {pos.flagged.mean():.1%}, BLOCK {(pos.decision == 'BLOCK').mean():.1%}, "
          f"정답 원본 매칭 {pos.correct_match.mean():.1%}")
    print(f"음성 {len(neg)}건: 오탐 {neg.flagged.mean():.1%}")
    print(pos.groupby("variant").agg(n=("flagged", "size"), detect=("flagged", "mean"), score=("score", "mean"))
          .sort_values("detect").round(3).to_string())
    print("\n난이도별:", pos.groupby("difficulty").flagged.mean().round(3).to_dict())
    print("split별 (양성 탐지 / 음성 오탐):",
          {s: (round(g[g.label == 1].flagged.mean(), 3), round(g[g.label == 0].flagged.mean(), 3)) for s, g in df.groupby("split")})
    fp = neg[neg.flagged]
    if len(fp):
        print("\n오탐 목록:\n" + fp[["file", "score", "top1"]].to_string(index=False))


def run_text():
    register_whitelist()
    assets = pd.read_csv(DS / "manifest/assets.csv")
    queries = pd.read_csv(DS / "manifest/queries.csv")
    for a in assets.itertuples():
        p = DS / a.file
        if p.suffix.lower() in SUPPORTED:
            pipeline.register_file(p.read_bytes(), a.asset_id, a.title, a.security_level_name, p.name)
    rows = []
    for q in queries[queries.modality == "text"].itertuples():
        p = DS / q.file
        base = {"query_id": q.query_id, "file": q.file, "label": q.label, "original_id": q.original_id, "variant": q.variant,
                "difficulty": q.difficulty, "split": q.split}
        if p.suffix.lower() not in SUPPORTED:
            rows.append({**base, "decision": "UNSUPPORTED", "score": None, "top1": "", "correct_match": False})
            continue
        r = pipeline.detect_file(p.read_bytes(), p.name)
        top = r["matched_metadata"]["document_id"] if r["matched_metadata"] else ""
        rows.append({**base, "decision": r["decision"], "score": round(r["final_similarity"], 4), "top1": top,
                     "correct_match": top == q.original_id})
    df = pd.DataFrame(rows)
    OUT.mkdir(exist_ok=True)
    df.to_csv(OUT / "results_text.csv", index=False, encoding="utf-8-sig")
    unsup = df[df.decision == "UNSUPPORTED"]
    print(f"미지원 형식 {len(unsup)}건: {sorted(set(Path(f).suffix for f in unsup.file))}")
    summarize(df[df.decision != "UNSUPPORTED"].copy(), "텍스트 경로 (Text Embedding + n-gram)")


def run_image(with_variants: bool = False):
    """with_variants=True: 원본 + 등록용 변형본(회전·크롭·밝기·캡처재촬영)을 'asset_id#변형' ID로 함께 등록."""
    register_whitelist()
    assets = pd.read_csv(DS / "manifest/assets.csv").fillna("")
    queries = pd.read_csv(DS / "manifest/queries.csv")
    if with_variants:
        title = dict(zip(assets.asset_id, assets.title))
        level = dict(zip(assets.asset_id, assets.confidentiality_level))
        orig_ocr = {}  # 변형본은 원본 OCR 텍스트를 공유 (회전·크롭 변형본은 OCR 이 실패해 CLIP 단독 판정이 되던 문제)
        rv = pd.read_csv(DS / "manifest/registry_variants.csv")
        for v in sorted(rv.itertuples(), key=lambda v: v.variant_type != "원본"):
            r = pipeline.register_document(Image.open(DS / v.file).convert("RGB"), f"{v.asset_id}#{v.variant_type}",
                                           title[v.asset_id], level[v.asset_id], Path(v.file).name,
                                           ocr_text=orig_ocr.get(v.asset_id))
            if v.variant_type == "원본":
                orig_ocr[v.asset_id] = r["ocr_text"]
    else:
        for a in assets.itertuples():
            src = DS / a.file if a.file.endswith(".png") else (DS / a.page_image if a.page_image else None)
            if src:
                pipeline.register_document(Image.open(src).convert("RGB"), a.asset_id, a.title, a.security_level_name, src.name)
    print("등록 완료", flush=True)
    rows = []
    iq = queries[queries.modality == "image"]
    for i, q in enumerate(iq.itertuples(), 1):
        r = pipeline.detect(Image.open(DS / q.file).convert("RGB"))
        top_full = r["matched_metadata"]["document_id"] if r.get("matched_metadata") else ""
        top = top_full.split("#")[0]
        rows.append({"query_id": q.query_id, "matched_variant": top_full.split("#")[1] if "#" in top_full else "", "file": q.file, "label": q.label, "original_id": q.original_id,
                     "variant": q.variant, "difficulty": q.difficulty, "split": q.split, "decision": r["decision"],
                     "score": round(r["final_similarity"], 4), "clip": round(r.get("clip_similarity") or 0, 4),
                     "ocr": round(r.get("ocr_similarity") or 0, 4), "top1": top, "correct_match": top == q.original_id})
        if i % 20 == 0:
            print(f"{i}/{len(iq)}", flush=True)
    df = pd.DataFrame(rows)
    OUT.mkdir(exist_ok=True)
    df.to_csv(OUT / ("results_image_with_variants.csv" if with_variants else "results_image.csv"),
              index=False, encoding="utf-8-sig")
    summarize(df, "이미지 경로 (CLIP + OCR)" + (" — 변형본 함께 등록" if with_variants else ""))


if __name__ == "__main__":
    {"text": run_text, "image": run_image, "image_variants": lambda: run_image(True)}[
        sys.argv[1] if len(sys.argv) > 1 else "text"]()
