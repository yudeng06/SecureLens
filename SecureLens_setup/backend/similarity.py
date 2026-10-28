"""
유사도 계산 모듈

1) CLIP 이미지 유사도 : 코사인 유사도 (회전 TTA 시 최댓값)
2) OCR 텍스트 유사도  : 임베딩 코사인 × W + 글자 n-gram 포함률 × (1-W)
3) 최종 유사도        : CLIP × 0.7 + OCR × 0.3  (OCR 없으면 CLIP 단독 → risk_policy 에서 별도 임계값)
4) 문서 파일 유사도   : 파일에서 추출한 텍스트로 2)와 같은 방식 (Word / Excel / PDF / 소스코드)
                        단, n-gram 은 '여러 기밀 문서에 공통으로 나오는 조각'(양식 문구·코드 문법)의 가중치를 낮춘다.
"""
from __future__ import annotations

import math
import re
from collections import Counter

import numpy as np
from sklearn.metrics.pairwise import cosine_similarity

import config


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    """scikit-learn 코사인 유사도 (-1 ~ 1)."""
    return float(cosine_similarity(a.reshape(1, -1), b.reshape(1, -1))[0, 0])


def clip_similarity_tta(query_vecs: dict, target_vec: np.ndarray) -> tuple[float, int | str]:
    """여러 회전 각도(·좌우 반전 "mirror")의 쿼리 벡터 중 가장 높은 유사도와 그 키를 반환."""
    best_angle, best = 0, -1.0
    for angle, v in query_vecs.items():
        s = cosine(v, target_vec)
        if s > best:
            best_angle, best = angle, s
    return best, best_angle


# 문서 파일은 공백뿐 아니라 표·CSV·JSON 구분자도 지우고 비교한다.
# (원본 csv "a,b" ↔ 엑셀/워드 표 "a | b" ↔ JSON {"a": "b"} 처럼 형식만 바꾼 유출을 같은 글자열로 보기 위함)
WS_ONLY = r"\s+"
DOC_STRIP = r"[\s|,;:\t\"'{}\[\]]+"


def _ngrams(text: str, n: int, strip: str = WS_ONLY) -> set[str]:
    s = re.sub(strip, "", text.lower())
    return {s[i:i + n] for i in range(max(len(s) - n + 1, 0))}


def ngram_doc_freq(texts, n: int = config.CHAR_NGRAM, strip: str = WS_ONLY) -> Counter:
    """n-gram 별로 몇 개의 기밀 문서에 등장하는지 (문서 빈도)."""
    return Counter(g for t in texts for g in _ngrams(t, n, strip))


def ngram_doc_freq_with_public(texts, public_texts, n: int = config.CHAR_NGRAM, strip: str = WS_ONLY) -> Counter:
    """기밀 문서 빈도 + 공개 양식 글자는 WHITELIST_DF 만큼 더해 '흔한 글자'로 만든다."""
    df = ngram_doc_freq(texts, n, strip)
    for g in set().union(*[_ngrams(t, n, strip) for t in public_texts]) if public_texts else ():
        df[g] += config.WHITELIST_DF
    return df


def public_grams(public_texts, n: int = config.CHAR_NGRAM, strip: str = WS_ONLY) -> set[str]:
    return set().union(*[_ngrams(t, n, strip) for t in public_texts]) if public_texts else set()


def public_coverage(query_text: str, pub: set[str], n: int = config.CHAR_NGRAM, strip: str = WS_ONLY) -> float:
    """업로드 텍스트의 n-gram 중 공개 양식(화이트리스트)에 들어 있는 비율."""
    q = _ngrams(query_text, n, strip)
    return len(q & pub) / len(q) if q and pub else 0.0


def unique_match_ratio(query_text: str, original_text: str, doc_freq: Counter,
                       n: int = config.CHAR_NGRAM, strip: str = WS_ONLY) -> float:
    """
    업로드 텍스트의 n-gram 중 '후보 문서에만 있는 내용'(문서 빈도 1)과 일치하는 비율.
    빈 양식이나 같은 템플릿의 다른 문서는 공통 문구만 겹치므로 0 에 가깝다.
    """
    q, o = _ngrams(query_text, n, strip), _ngrams(original_text, n, strip)
    if not q:
        return 0.0
    return sum(doc_freq.get(g, 0) == 1 for g in q & o) / len(q)


def ngram_count(text: str, n: int = config.CHAR_NGRAM) -> int:
    return len(_ngrams(text, n))


def ngram_containment(query_text: str, original_text: str, n: int = config.CHAR_NGRAM,
                      doc_freq: Counter | None = None, strip: str = WS_ONLY) -> float:
    """
    업로드 이미지 텍스트의 글자 n-gram 중 원본에 포함된 비율 (0~1).
    크롭처럼 '원본의 일부'만 있는 경우에도 높게 나온다.
    doc_freq 를 주면 각 n-gram 을 1/sqrt(문서 빈도) 로 가중한다.
      → 여러 문서에 공통인 양식 문구('결재', '품의서')나 코드 문법('def ', 'self')은 덜 중요하게,
        한 문서에만 있는 고유한 내용은 더 중요하게 본다. (빈 양식·튜토리얼 코드 오탐 감소)
    """
    q, o = _ngrams(query_text, n, strip), _ngrams(original_text, n, strip)
    if not q or not o:
        return 0.0
    if doc_freq is None:
        return len(q & o) / len(q)

    def w(g: str) -> float:
        return 1.0 / math.sqrt(max(doc_freq.get(g, 0), 1))

    return sum(w(g) for g in q & o) / sum(w(g) for g in q)


def ngram_candidates(query_text: str, texts: dict[str, str], strip: str = WS_ONLY,
                     k: int = config.NGRAM_CANDIDATES, min_cov: float = config.NGRAM_CANDIDATE_MIN) -> list[str]:
    """
    업로드 글자가 많이 들어 있는 등록 문서 ID (포함률 상위 k개, min_cov 이상). 8주차.
    벡터 검색은 '의미'로 후보를 찾아서, 숫자·이름만 있는 표 발췌처럼 의미가 약한 글자는 원본을 놓친다.
    """
    q = _ngrams(query_text, config.CHAR_NGRAM, strip)
    if len(q) < config.IMAGE_TEXT_MIN_NGRAMS:
        return []
    cov = {i: len(q & _ngrams(t, config.CHAR_NGRAM, strip)) / len(q) for i, t in texts.items() if t}
    return [i for i, c in sorted(cov.items(), key=lambda x: -x[1])[:k] if c >= min_cov]


def text_similarity(
    query_text: str, query_vec: np.ndarray | None,
    original_text: str, original_vec: np.ndarray | None,
    embed_weight: float,
    doc_freq: Counter | None = None,
    strip: str = WS_ONLY,
) -> dict | None:
    """텍스트 유사도 = 임베딩 코사인 × W + n-gram 포함률 × (1-W). 어느 한쪽이라도 텍스트가 없으면 None."""
    if not query_text or not original_text or query_vec is None or original_vec is None:
        return None
    emb = max(cosine(query_vec, original_vec), 0.0)
    ngram = ngram_containment(query_text, original_text, doc_freq=doc_freq, strip=strip)
    return {"embedding": emb, "ngram": ngram, "score": embed_weight * emb + (1 - embed_weight) * ngram}


def ocr_similarity(
    query_text: str, query_vec: np.ndarray | None,
    original_text: str, original_vec: np.ndarray | None,
    doc_freq: Counter | None = None,
) -> dict | None:
    """OCR 유사도 계산. 어느 한쪽이라도 OCR 결과가 없으면 None. doc_freq: 등록 OCR 텍스트의 n-gram 문서 빈도."""
    return text_similarity(query_text, query_vec, original_text, original_vec, config.OCR_EMBED_WEIGHT, doc_freq)


def doc_similarity(
    query_text: str, query_vec: np.ndarray | None,
    original_text: str, original_vec: np.ndarray | None,
    doc_freq: Counter | None = None,
) -> dict | None:
    """문서 파일(Word/Excel/PDF/코드) 텍스트 유사도. doc_freq: 등록 문서 전체의 n-gram 문서 빈도."""
    return text_similarity(query_text, query_vec, original_text, original_vec, config.DOC_EMBED_WEIGHT, doc_freq,
                           strip=DOC_STRIP)


def final_similarity(clip_sim: float, ocr_sim: float | None) -> tuple[float, str]:
    """
    최종 유사도와 계산 방식 설명을 반환.
    OCR 결과가 없으면 CLIP 유사도만으로 판단한다.
    """
    if ocr_sim is None:
        return clip_sim, "CLIP only (OCR 결과 없음)"
    score = clip_sim * config.CLIP_WEIGHT + ocr_sim * config.OCR_WEIGHT
    return score, f"CLIP×{config.CLIP_WEIGHT} + OCR×{config.OCR_WEIGHT}"


def identifiers(text: str) -> set[str]:
    """전화번호·이메일·주민번호·계좌·사번 같은 식별값 (config.IDENTIFIER_PATTERNS)."""
    # 앞뒤가 글자·숫자로 이어지지 않는 경우만 (더 긴 번호의 일부를 잘못 뽑지 않도록)
    return {m.lower() for p in config.IDENTIFIER_PATTERNS
            for m in re.findall(rf"(?<![A-Za-z0-9\-]){p}(?![A-Za-z0-9\-])", text or "")}


def identifier_match(query_text: str, texts: dict[str, str]) -> dict | None:
    """
    업로드 글자의 식별값이 등록 문서에 그대로 있는지 문서별로 센다.
    여러 문서에 흔한 값(회사 대표번호·공용 메일 등, ID_MAX_DOCS 개 문서 초과)은 제외.
    (같은 고객이 고객 명부와 CS 클레임 대장에 함께 있는 것처럼 2개 문서에 있는 값은 둘 다 센다)
    반환: {"document_id", "matched": [식별값...]} — 가장 많이 일치한 문서. 없으면 None.
    """
    ids = identifiers(query_text)
    if not ids:
        return None
    flat = {k: re.sub(r"\s+", "", v or "").lower() for k, v in texts.items()}
    hits: dict[str, list[str]] = {}
    for i in ids:
        where = [k for k, v in flat.items() if i in v]
        if 0 < len(where) <= config.ID_MAX_DOCS:
            for k in where:
                hits.setdefault(k, []).append(i)
    if not hits:
        return None
    doc_id = max(hits, key=lambda k: (len(hits[k]), -len(flat[k])))  # 같으면 짧은 문서(발췌 비중이 큰 쪽)
    return {"document_id": doc_id, "matched": sorted(hits[doc_id])}


def table_cells(text: str) -> list[str]:
    """표 텍스트(csv "a,b" / xlsx·docx "a | b")의 칸 값. 첫 줄(머리글)·1글자 값·숫자만 짧은 값은 뺀다."""
    rows = [r for r in (text or "").splitlines() if r.strip()][1:]
    cells = []
    for r in rows:
        for c in re.split(r"\s*[|,\t]\s*", r):
            c = re.sub(r"\s+", "", c.strip().strip('"')).lower()
            if len(c) >= 2 and not re.fullmatch(r"[\d.%]{1,3}", c):
                cells.append(c)
    return cells


def cell_match(query_text: str, texts: dict[str, str]) -> dict | None:
    """
    표 파일 칸 단위 일치 (8주차): 업로드 표의 칸 값이 등록 문서에 그대로 있는지 문서별로 센다.
    여러 문서에 흔한 값(ID_MAX_DOCS 초과: 부서명·직급 등)은 제외. identifier_match 와 같은 방식.
    반환: {"document_id", "matched": 일치 칸 수, "cells": 전체 칸 수, "ratio"} — 가장 많이 일치한 문서. 없으면 None.
    """
    cells = sorted(set(table_cells(query_text)))
    if not cells:
        return None
    flat = {k: re.sub(r"\s+", "", v or "").lower() for k, v in texts.items()}
    hits: dict[str, int] = {}
    for c in cells:
        where = [k for k, v in flat.items() if c in v]
        if 0 < len(where) <= config.ID_MAX_DOCS:
            for k in where:
                hits[k] = hits.get(k, 0) + 1
    if not hits:
        return None
    doc_id = max(hits, key=lambda k: (hits[k], -len(flat[k])))
    return {"document_id": doc_id, "matched": hits[doc_id], "cells": len(cells), "ratio": hits[doc_id] / len(cells)}
