"""
유사도 계산 모듈

1) CLIP 이미지 유사도 : 코사인 유사도 (회전 TTA 시 최댓값)
2) OCR 텍스트 유사도  : 임베딩 코사인 × W + 글자 n-gram 포함률 × (1-W)
3) 최종 유사도        : CLIP × 0.7 + OCR × 0.3  (OCR 없으면 CLIP 단독)
4) 문서 파일 유사도   : 파일에서 추출한 텍스트로 2)와 같은 방식 (Word / PDF / 소스코드)
"""
from __future__ import annotations

import re

import numpy as np
from sklearn.metrics.pairwise import cosine_similarity

import config


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    """scikit-learn 코사인 유사도 (-1 ~ 1)."""
    return float(cosine_similarity(a.reshape(1, -1), b.reshape(1, -1))[0, 0])


def clip_similarity_tta(query_vecs: dict[int, np.ndarray], target_vec: np.ndarray) -> tuple[float, int]:
    """여러 회전 각도의 쿼리 벡터 중 가장 높은 유사도와 그 각도를 반환."""
    best_angle, best = 0, -1.0
    for angle, v in query_vecs.items():
        s = cosine(v, target_vec)
        if s > best:
            best_angle, best = angle, s
    return best, best_angle


def _ngrams(text: str, n: int) -> set[str]:
    s = re.sub(r"\s+", "", text.lower())
    return {s[i:i + n] for i in range(max(len(s) - n + 1, 0))}


def ngram_containment(query_text: str, original_text: str, n: int = config.CHAR_NGRAM) -> float:
    """
    업로드 이미지 텍스트의 글자 n-gram 중 원본에 포함된 비율 (0~1).
    크롭처럼 '원본의 일부'만 있는 경우에도 높게 나온다.
    """
    q, o = _ngrams(query_text, n), _ngrams(original_text, n)
    if not q or not o:
        return 0.0
    return len(q & o) / len(q)


def text_similarity(
    query_text: str, query_vec: np.ndarray | None,
    original_text: str, original_vec: np.ndarray | None,
    embed_weight: float,
) -> dict | None:
    """텍스트 유사도 = 임베딩 코사인 × W + n-gram 포함률 × (1-W). 어느 한쪽이라도 텍스트가 없으면 None."""
    if not query_text or not original_text or query_vec is None or original_vec is None:
        return None
    emb = max(cosine(query_vec, original_vec), 0.0)
    ngram = ngram_containment(query_text, original_text)
    return {"embedding": emb, "ngram": ngram, "score": embed_weight * emb + (1 - embed_weight) * ngram}


def ocr_similarity(
    query_text: str, query_vec: np.ndarray | None,
    original_text: str, original_vec: np.ndarray | None,
) -> dict | None:
    """OCR 유사도 계산. 어느 한쪽이라도 OCR 결과가 없으면 None."""
    return text_similarity(query_text, query_vec, original_text, original_vec, config.OCR_EMBED_WEIGHT)


def doc_similarity(
    query_text: str, query_vec: np.ndarray | None,
    original_text: str, original_vec: np.ndarray | None,
) -> dict | None:
    """문서 파일(Word/PDF/코드) 텍스트 유사도."""
    return text_similarity(query_text, query_vec, original_text, original_vec, config.DOC_EMBED_WEIGHT)


def final_similarity(clip_sim: float, ocr_sim: float | None) -> tuple[float, str]:
    """
    최종 유사도와 계산 방식 설명을 반환.
    OCR 결과가 없으면 CLIP 유사도만으로 판단한다.
    """
    if ocr_sim is None:
        return clip_sim, "CLIP only (OCR 결과 없음)"
    score = clip_sim * config.CLIP_WEIGHT + ocr_sim * config.OCR_WEIGHT
    return score, f"CLIP×{config.CLIP_WEIGHT} + OCR×{config.OCR_WEIGHT}"
