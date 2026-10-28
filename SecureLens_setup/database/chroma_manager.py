"""
ChromaDB 관리 모듈

컬렉션 3개를 사용한다.
  - confidential_images : CLIP 이미지 벡터 + metadata
  - confidential_texts  : OCR 텍스트 벡터 + metadata (OCR 결과가 있을 때만)
  - confidential_docs   : 문서 파일(Word/PDF/코드) 텍스트 벡터 + 원문 (documents 필드)

벡터는 우리가 직접(CLIP / sentence-transformers) 계산해서 넣는다.
→ ChromaDB 기본 임베딩 함수(all-MiniLM)는 사용하지 않는다.
"""
from __future__ import annotations

import chromadb
import numpy as np

import config

_client = None


def get_client():
    global _client
    if _client is None:
        _client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
    return _client


def _collection(name: str):
    # cosine 공간: distance = 1 - cosine_similarity
    return get_client().get_or_create_collection(
        name=name, metadata={"hnsw:space": "cosine"}, embedding_function=None
    )


def image_collection():
    return _collection(config.CHROMA_IMAGE_COLLECTION)


def text_collection():
    return _collection(config.CHROMA_TEXT_COLLECTION)


def doc_collection():
    return _collection(config.CHROMA_DOC_COLLECTION)


def sem_collection():
    return _collection(config.CHROMA_SEM_COLLECTION)


def public_collection():
    return _collection(config.CHROMA_PUBLIC_COLLECTION)


def add_public(public_id: str, name: str, file_name: str, text: str, vec: np.ndarray) -> None:
    """공개 양식(화이트리스트) 1건 등록."""
    public_collection().upsert(ids=[public_id], embeddings=[vec.tolist()], documents=[text],
                               metadatas=[{"public_id": public_id, "name": name, "file_name": file_name}])


def public_texts() -> dict[str, str]:
    r = public_collection().get(include=["documents"])
    return dict(zip(r["ids"], r["documents"]))


def list_public() -> list[dict]:
    r = public_collection().get(include=["metadatas"])
    return sorted(r["metadatas"], key=lambda m: m["public_id"])


def delete_public(public_id: str) -> None:
    public_collection().delete(ids=[public_id])


def add_semantic_vector(document_id: str, vec: np.ndarray, metadata: dict) -> None:
    sem_collection().upsert(ids=[document_id], embeddings=[vec.tolist()], metadatas=[metadata])


def search_semantic(query_vec: np.ndarray, top_k: int = 1) -> list[dict]:
    """의미 벡터 검색. 등록 시 의미 벡터를 만들지 않은 예전 DB 라면 빈 목록."""
    col = sem_collection()
    n = col.count()
    if n == 0:
        return []
    res = col.query(query_embeddings=[query_vec.tolist()], n_results=min(top_k, n))
    return [{"id": i, "similarity": 1.0 - d, "metadata": m}
            for i, d, m in zip(res["ids"][0], res["distances"][0], res["metadatas"][0])]


def add_document(
    document_id: str,
    document_name: str,
    security_level: str,
    file_name: str,
    ocr_text: str,
    image_vec: np.ndarray,
    text_vec: np.ndarray | None,
) -> None:
    """기밀 문서 1건 등록 (같은 ID면 덮어쓰기)."""
    metadata = {
        "document_id": document_id,
        "document_name": document_name,
        "security_level": security_level,
        "ocr_text": ocr_text,
        "file_name": file_name,
    }
    image_collection().upsert(
        ids=[document_id], embeddings=[image_vec.tolist()], metadatas=[metadata]
    )
    tc = text_collection()
    if text_vec is not None:
        tc.upsert(ids=[document_id], embeddings=[text_vec.tolist()],
                  metadatas=[metadata], documents=[ocr_text])
    else:
        tc.delete(ids=[document_id])


def search_images(query_vec: np.ndarray, top_k: int = config.SEARCH_TOP_K) -> list[dict]:
    """CLIP 벡터로 가장 비슷한 기밀 이미지 검색. similarity = 1 - distance."""
    col = image_collection()
    n = col.count()
    if n == 0:
        return []
    res = col.query(query_embeddings=[query_vec.tolist()], n_results=min(top_k, n))
    return [
        {"id": i, "similarity": 1.0 - d, "metadata": m}
        for i, d, m in zip(res["ids"][0], res["distances"][0], res["metadatas"][0])
    ]


def search_texts(query_vec: np.ndarray, top_k: int = config.SEARCH_TOP_K) -> list[dict]:
    col = text_collection()
    n = col.count()
    if n == 0:
        return []
    res = col.query(query_embeddings=[query_vec.tolist()], n_results=min(top_k, n))
    return [
        {"id": i, "similarity": 1.0 - d, "metadata": m}
        for i, d, m in zip(res["ids"][0], res["distances"][0], res["metadatas"][0])
    ]


def get_document(document_id: str) -> dict | None:
    """ID로 이미지 벡터·텍스트 벡터·metadata 조회."""
    r = image_collection().get(ids=[document_id], include=["embeddings", "metadatas"])
    if not r["ids"]:
        return None
    t = text_collection().get(ids=[document_id], include=["embeddings"])
    return {
        "id": document_id,
        "metadata": r["metadatas"][0],
        "image_vec": np.asarray(r["embeddings"][0], dtype=np.float32),
        "text_vec": np.asarray(t["embeddings"][0], dtype=np.float32) if t["ids"] else None,
    }


def add_text_document(
    document_id: str,
    document_name: str,
    security_level: str,
    file_name: str,
    file_type: str,
    text: str,
    text_vec: np.ndarray,
) -> None:
    """기밀 문서 파일 1건 등록 (같은 ID면 덮어쓰기). 원문은 metadata가 아닌 documents 필드에 저장."""
    metadata = {
        "document_id": document_id,
        "document_name": document_name,
        "security_level": security_level,
        "file_name": file_name,
        "file_type": file_type,
    }
    doc_collection().upsert(ids=[document_id], embeddings=[text_vec.tolist()],
                            metadatas=[metadata], documents=[text])


def search_text_documents(query_vec: np.ndarray, top_k: int = config.SEARCH_TOP_K) -> list[dict]:
    col = doc_collection()
    n = col.count()
    if n == 0:
        return []
    res = col.query(query_embeddings=[query_vec.tolist()], n_results=min(top_k, n))
    return [
        {"id": i, "similarity": 1.0 - d, "metadata": m}
        for i, d, m in zip(res["ids"][0], res["distances"][0], res["metadatas"][0])
    ]


def get_text_document(document_id: str) -> dict | None:
    """ID로 문서 파일의 텍스트 벡터·원문·metadata 조회."""
    r = doc_collection().get(ids=[document_id], include=["embeddings", "metadatas", "documents"])
    if not r["ids"]:
        return None
    return {
        "id": document_id,
        "metadata": r["metadatas"][0],
        "text": r["documents"][0],
        "text_vec": np.asarray(r["embeddings"][0], dtype=np.float32),
    }


def ocr_texts() -> dict[str, str]:
    """등록된 기밀 이미지의 {ID: OCR 텍스트} (OCR 결과가 있는 것만)."""
    r = text_collection().get(include=["documents"])
    return dict(zip(r["ids"], r["documents"]))


def text_document_texts() -> dict[str, str]:
    """등록된 문서 파일 전체의 {ID: 원문} (n-gram 문서 빈도 계산용)."""
    r = doc_collection().get(include=["documents"])
    return dict(zip(r["ids"], r["documents"]))


def list_text_documents() -> list[dict]:
    r = doc_collection().get(include=["metadatas"])
    return sorted(r["metadatas"], key=lambda m: m["document_id"])


def list_documents() -> list[dict]:
    r = image_collection().get(include=["metadatas"])
    return sorted(r["metadatas"], key=lambda m: m["document_id"])


def delete_document(document_id: str) -> None:
    image_collection().delete(ids=[document_id])
    text_collection().delete(ids=[document_id])
    doc_collection().delete(ids=[document_id])
    sem_collection().delete(ids=[document_id])


def reset_all() -> None:
    client = get_client()
    for name in (config.CHROMA_IMAGE_COLLECTION, config.CHROMA_TEXT_COLLECTION,
                 config.CHROMA_DOC_COLLECTION, config.CHROMA_SEM_COLLECTION, config.CHROMA_PUBLIC_COLLECTION):
        try:
            client.delete_collection(name)
        except Exception:
            pass


def registry_version() -> tuple:
    """등록 상태 식별값 (컬렉션별 ID 목록). 등록·삭제가 있으면 바뀐다 → 판정 결과 캐시 무효화용."""
    return tuple(tuple(sorted(c.get(include=[])["ids"]))
                 for c in (image_collection(), doc_collection(), public_collection()))
