"""
OCR 텍스트 임베딩 모듈 (sentence-transformers, Python 내부 실행)

- OCR로 뽑은 텍스트를 벡터로 바꿔 '내용 유사도'를 계산한다.
- 한국어 문서를 다루므로 다국어 모델을 사용한다 (config.TEXT_EMBEDDING_MODEL).
"""
from __future__ import annotations

import threading

import numpy as np
from sentence_transformers import SentenceTransformer

import config

_model = None
_lock = threading.Lock()

# 모델 최대 입력 길이(토큰)를 넘는 긴 문서는 조각내서 평균낸다.
_CHUNK_CHARS = 300


def load_model() -> SentenceTransformer:
    global _model
    with _lock:
        if _model is None:
            _model = SentenceTransformer(config.TEXT_EMBEDDING_MODEL, device=config.DEVICE)
    return _model


def _chunks(text: str) -> list[str]:
    return [text[i:i + _CHUNK_CHARS] for i in range(0, len(text), _CHUNK_CHARS)] or [""]


_sem_model = None


def load_semantic_model() -> SentenceTransformer:
    global _sem_model
    with _lock:
        if _sem_model is None:
            _sem_model = SentenceTransformer(config.SEMANTIC_EMBEDDING_MODEL, device=config.DEVICE)
    return _sem_model


def embed_semantic(text: str) -> np.ndarray | None:
    """의미 보조 판정용 벡터 (multilingual-e5). 빈 텍스트면 None."""
    if not text or not text.strip():
        return None
    vecs = load_semantic_model().encode([config.SEMANTIC_PREFIX + c for c in _chunks(text)],
                                        normalize_embeddings=True)
    v = np.mean(vecs, axis=0)
    return (v / (np.linalg.norm(v) + 1e-12)).astype(np.float32)


def embed_text(text: str) -> np.ndarray | None:
    """텍스트 → 정규화된 벡터. 빈 텍스트면 None."""
    if not text or not text.strip():
        return None
    model = load_model()
    vecs = model.encode(_chunks(text), normalize_embeddings=True)
    v = np.mean(vecs, axis=0)
    return (v / (np.linalg.norm(v) + 1e-12)).astype(np.float32)
