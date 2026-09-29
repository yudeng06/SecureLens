"""
등록 / 탐지 전체 흐름 (Streamlit 과 FastAPI 가 같은 함수를 호출)

[등록]  이미지 → CLIP 임베딩 → OCR → 텍스트 임베딩 → ChromaDB 저장
[탐지]  이미지 → CLIP 임베딩(회전 TTA) → ChromaDB 검색 → 코사인 유사도
        → OCR → OCR 텍스트 유사도 → 최종 유사도 → 정책 판정

[문서 파일 등록]  Word/PDF/코드 → 텍스트 추출 → 텍스트 임베딩 → ChromaDB 저장
[문서 파일 탐지]  텍스트 추출 → 텍스트 임베딩 → ChromaDB 검색 → 문서 유사도 → 정책 판정
"""
from __future__ import annotations

import re
import time
from pathlib import Path

from PIL import Image

import config
from ai import clip_model, document_parser, ocr_model, text_embedding
from backend import risk_policy, similarity
from database import chroma_manager as db


def _safe_name(name: str) -> str:
    return re.sub(r"[^\w가-힣.\-]", "_", name)


def register_document(image: Image.Image, document_id: str, document_name: str,
                      security_level: str, file_name: str) -> dict:
    t0 = time.perf_counter()
    image = clip_model.rotate_white(image, 0)

    # 원본 사본 보관 (dataset/confidential)
    saved = config.CONFIDENTIAL_DIR / f"{_safe_name(document_id)}__{_safe_name(Path(file_name).stem)}.png"
    image.save(saved)

    image_vec = clip_model.embed_image(image)
    ocr = ocr_model.extract_text(image)
    text_vec = text_embedding.embed_text(ocr["text"])

    db.add_document(document_id, document_name, security_level,
                    saved.name, ocr["text"], image_vec, text_vec)
    return {
        "document_id": document_id,
        "file_name": saved.name,
        "ocr_text": ocr["text"],
        "ocr_chars": ocr["chars"],
        "embedding_dim": int(image_vec.shape[0]),
        "elapsed_sec": time.perf_counter() - t0,
    }


def detect(image: Image.Image, use_tta: bool | None = None) -> dict:
    t0 = time.perf_counter()
    use_tta = config.CLIP_ROTATION_TTA if use_tta is None else use_tta
    image = clip_model.rotate_white(image, 0)

    # 1) CLIP 임베딩 (회전 우회 대응 TTA)
    if use_tta:
        query_vecs = clip_model.embed_image_tta(image)
    else:
        query_vecs = {0: clip_model.embed_image(image)}

    # 2) OCR + 텍스트 임베딩
    ocr = ocr_model.extract_text(image)
    query_text_vec = text_embedding.embed_text(ocr["text"])

    # 3) ChromaDB 후보 검색 (이미지 벡터 검색 ∪ 텍스트 벡터 검색)
    candidate_ids: set[str] = set()
    for v in query_vecs.values():
        candidate_ids |= {h["id"] for h in db.search_images(v)}
    if query_text_vec is not None:
        candidate_ids |= {h["id"] for h in db.search_texts(query_text_vec)}

    # 4) 후보별 유사도 계산
    candidates = []
    for cid in candidate_ids:
        doc = db.get_document(cid)
        if doc is None:
            continue
        clip_sim, angle = similarity.clip_similarity_tta(query_vecs, doc["image_vec"])
        ocr_res = similarity.ocr_similarity(ocr["text"], query_text_vec,
                                            doc["metadata"]["ocr_text"], doc["text_vec"])
        ocr_sim = ocr_res["score"] if ocr_res else None
        final, method = similarity.final_similarity(clip_sim, ocr_sim)
        candidates.append({
            "document_id": cid,
            "metadata": doc["metadata"],
            "clip_similarity": clip_sim,
            "clip_best_angle": angle,
            "ocr_similarity": ocr_sim,
            "ocr_detail": ocr_res,
            "final_similarity": final,
            "score_method": method,
        })
    candidates.sort(key=lambda c: c["final_similarity"], reverse=True)

    if not candidates:
        decision = risk_policy.evaluate(0.0)
        return {
            "matched": False, "matched_metadata": None,
            "clip_similarity": 0.0, "clip_best_angle": 0, "ocr_similarity": None,
            "ocr_detail": None, "final_similarity": 0.0, "score_method": "등록된 기밀 문서 없음",
            "decision": decision.decision, "risk_level": decision.risk_level,
            "message": decision.message, "query_ocr_text": ocr["text"],
            "query_ocr_angle": ocr["angle"], "candidates": [],
            "elapsed_sec": time.perf_counter() - t0,
        }

    best = candidates[0]
    decision = risk_policy.evaluate(best["final_similarity"])
    return {
        "matched": True,
        "matched_metadata": best["metadata"],
        "clip_similarity": best["clip_similarity"],
        "clip_best_angle": best["clip_best_angle"],
        "ocr_similarity": best["ocr_similarity"],
        "ocr_detail": best["ocr_detail"],
        "final_similarity": best["final_similarity"],
        "score_method": best["score_method"],
        "decision": decision.decision,
        "risk_level": decision.risk_level,
        "message": decision.message,
        "query_ocr_text": ocr["text"],
        "query_ocr_angle": ocr["angle"],
        "candidates": candidates,
        "elapsed_sec": time.perf_counter() - t0,
    }


def register_file(data: bytes, document_id: str, document_name: str,
                  security_level: str, file_name: str) -> dict:
    """문서 파일(Word/PDF/코드) 기밀 등록."""
    t0 = time.perf_counter()
    ftype = document_parser.file_type(file_name)
    text = document_parser.extract_text(data, file_name)
    text_vec = text_embedding.embed_text(text)
    if text_vec is None:
        raise ValueError("파일에서 텍스트를 추출하지 못했습니다. (스캔 PDF라면 이미지로 등록하세요)")

    db.add_text_document(document_id, document_name, security_level,
                         file_name, ftype, text, text_vec)
    return {
        "document_id": document_id,
        "file_name": file_name,
        "file_type": ftype,
        "text_chars": len(text),
        "embedding_dim": int(text_vec.shape[0]),
        "elapsed_sec": time.perf_counter() - t0,
    }


def detect_file(data: bytes, file_name: str) -> dict:
    """업로드된 문서 파일이 등록된 기밀 문서와 얼마나 유사한지 판정."""
    t0 = time.perf_counter()
    text = document_parser.extract_text(data, file_name)
    query_vec = text_embedding.embed_text(text)

    candidates = []
    if query_vec is not None:
        for hit in db.search_text_documents(query_vec):
            doc = db.get_text_document(hit["id"])
            res = similarity.doc_similarity(text, query_vec, doc["text"], doc["text_vec"])
            candidates.append({
                "document_id": hit["id"],
                "metadata": doc["metadata"],
                "doc_similarity": res["score"],
                "doc_detail": res,
            })
    candidates.sort(key=lambda c: c["doc_similarity"], reverse=True)

    best = candidates[0] if candidates else None
    score = best["doc_similarity"] if best else 0.0
    decision = risk_policy.evaluate(score)
    return {
        "matched": best is not None,
        "matched_metadata": best["metadata"] if best else None,
        "doc_similarity": score,
        "doc_detail": best["doc_detail"] if best else None,
        "final_similarity": score,
        "score_method": f"임베딩×{config.DOC_EMBED_WEIGHT} + n-gram×{1 - config.DOC_EMBED_WEIGHT:.1f}"
                        if best else ("텍스트 추출 실패" if query_vec is None else "등록된 기밀 문서 없음"),
        "decision": decision.decision,
        "risk_level": decision.risk_level,
        "message": decision.message,
        "query_text": text,
        "candidates": candidates,
        "elapsed_sec": time.perf_counter() - t0,
    }
