"""
등록 / 탐지 전체 흐름 (Streamlit 과 FastAPI 가 같은 함수를 호출)

[등록]  이미지 → CLIP 임베딩 → OCR → 텍스트 임베딩 → ChromaDB 저장
[탐지]  이미지 → CLIP 임베딩(회전 TTA) → ChromaDB 검색 → 코사인 유사도
        → OCR → OCR 텍스트 유사도 → 최종 유사도 → 정책 판정

[문서 파일 등록]  Word/PDF/코드 → 텍스트 추출 → 텍스트 임베딩 → ChromaDB 저장
[문서 파일 탐지]  텍스트 추출 → 텍스트 임베딩 → ChromaDB 검색 → 문서 유사도(공통 n-gram 가중치↓) → 정책 판정
"""
from __future__ import annotations

import re
import time
from pathlib import Path

from PIL import Image

import config
from ai import clip_model, document_parser, ocr_model, rectify, text_embedding
from backend import audit_log, risk_engine, risk_policy, similarity
from database import chroma_manager as db


def _safe_name(name: str) -> str:
    return re.sub(r"[^\w가-힣.\-]", "_", name)


def register_document(image: Image.Image, document_id: str, document_name: str,
                      security_level: str, file_name: str, ocr_text: str | None = None) -> dict:
    """
    기밀 이미지 등록. ocr_text 를 주면 OCR 을 건너뛰고 그 텍스트를 저장한다.
    (회전·크롭 등 '등록용 변형본'은 OCR 이 실패하기 쉬우므로 원본의 OCR 텍스트를 함께 넣는 용도)
    """
    t0 = time.perf_counter()
    image = clip_model.rotate_white(image, 0)

    # 원본 사본 보관 (dataset/confidential)
    saved = config.CONFIDENTIAL_DIR / f"{_safe_name(document_id)}__{_safe_name(Path(file_name).stem)}.png"
    image.save(saved)

    image_vec = clip_model.embed_image(image)
    ocr = (ocr_model.extract_text(image) if ocr_text is None
           else {"text": ocr_text, "chars": ocr_model._meaningful_len(ocr_text)})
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


def _company_mismatch(query_text: str, asset_text: str) -> bool:
    """회사명 불일치 규칙 (7주차): 인감·로고처럼 글자가 짧은 자산에 우리 회사명이 있는데,
    업로드 글자에는 회사 표기(주식회사·대표이사 등)만 있고 우리 회사명 조각(2글자)이 하나도 없으면 다른 회사로 본다."""
    q = re.sub(r"\s+", "", query_text or "")
    a = re.sub(r"\s+", "", asset_text or "")
    if not q or not a or len(a) > config.SHORT_ASSET_MAX_CHARS or not re.search(config.COMPANY_MARKERS, q):
        return False
    ours = [n for n in config.COMPANY_NAMES if n.lower() in a.lower()]
    if not ours:
        return False
    pieces = {n.lower()[i:i + 2] for n in ours for i in range(len(n) - 1)}
    return not any(p in q.lower() for p in pieces)


_ocr_freq_cache: tuple[tuple, object] | None = None


def _ocr_doc_freq():
    """등록 OCR 텍스트의 n-gram 문서 빈도. 같은 원본의 변형본('ID#변형')은 한 문서로 센다."""
    global _ocr_freq_cache
    texts, public = db.ocr_texts(), db.public_texts()
    key = (tuple(sorted((k, len(v)) for k, v in texts.items())), tuple(sorted((k, len(v)) for k, v in public.items())))
    if _ocr_freq_cache is None or _ocr_freq_cache[0] != key:
        merged: dict[str, str] = {}
        for k, v in texts.items():
            base = k.split("#")[0]
            merged[base] = merged.get(base, "") + "\n" + v
        _ocr_freq_cache = (key, similarity.ngram_doc_freq_with_public(merged.values(), public.values()),
                           similarity.public_grams(public.values()))
    return _ocr_freq_cache[1], _ocr_freq_cache[2]


def _log(result: dict, kind: str, user_id: str | None, file_name: str | None, data: bytes | None,
         channel: str | None) -> dict:
    """보안팀 감사 로그 기록 (요구사항 다). 기록 항목은 result["audit"] 로도 돌려준다."""
    result["audit"] = audit_log.record(result, kind, user_id, file_name, data, channel)
    return result


def _apply_risk(result: dict, kind: str, user_id: str | None) -> dict:
    """
    유사도 판정 결과에 리스크 공식(기본: 정책표 단계 점수 R = G + A + 2·(E − U))을 적용해 최종 판정을 바꾼다.
    유사도 판정은 similarity_decision 으로 남겨 둔다 (비교·설명용).
    """
    result["similarity_decision"] = result["decision"]
    if not config.USE_RISK_SCORER:
        result["risk"] = None
        return result
    risk = (risk_engine.assess_image if kind == "image" else risk_engine.assess_file)(result, user_id)
    d = risk["decision"]
    result.update(risk=risk, decision=d, risk_level=config.RISK_LEVELS[d], message=config.POLICY_MESSAGES[d])
    return result


def reassess(result: dict, user_id: str | None, file_name: str | None = None, data: bytes | None = None,
             channel: str | None = None) -> dict:
    """같은 파일을 다른 사람이 보낸 경우: 유사도 단계(CLIP·OCR·n-gram)는 그대로 쓰고 리스크 공식만 다시 계산.
    (시연·일괄 평가에서 같은 이미지를 사용자 수만큼 다시 임베딩하지 않기 위함. 감사 로그는 건마다 남긴다)"""
    kind = "image" if "clip_similarity" in result else "file"
    d = result.get("similarity_decision", result["decision"])
    r = {**result, "decision": d, "risk_level": config.RISK_LEVELS[d], "message": config.POLICY_MESSAGES[d]}
    _apply_risk(r, kind, user_id)
    return _log(r, kind, user_id, file_name, data, channel)


def detect(image: Image.Image, use_tta: bool | None = None, user_id: str | None = None,
           file_name: str | None = None, data: bytes | None = None, channel: str | None = None) -> dict:
    """이미지 탐지. file_name·data(원본 바이트, 해시용)·channel 은 감사 로그에만 쓰인다."""
    t0 = time.perf_counter()
    use_tta = config.CLIP_ROTATION_TTA if use_tta is None else use_tta
    image = clip_model.rotate_white(image, 0)

    # 1) OCR (모니터 촬영이면 원근 보정본도 읽어 봄) + 텍스트 임베딩
    rect = rectify.rectify(image) if config.USE_RECTIFY else None
    ocr = ocr_model.extract_text(image, rectified=rect)
    query_text_vec = text_embedding.embed_text(ocr["text"])

    # 2) CLIP 임베딩 (회전·반전 우회 대응 TTA)
    #    속도 개선(7주차): 0° 원본에서 글자가 충분히 제대로 읽혔으면 회전·반전된 이미지가 아니므로 TTA 생략
    upright = (ocr["angle"] == 0 and not ocr["mirror"] and not ocr["rectified"]
               and ocr["eff"] >= config.OCR_MIN_CHARS * 3 and ocr["quality"] >= config.OCR_MIN_QUALITY)
    if use_tta and not (config.SKIP_TTA_IF_UPRIGHT and upright):
        query_vecs = clip_model.embed_image_tta(image)
    else:
        query_vecs = {0: clip_model.embed_image(image)}
    if ocr["rectified"]:
        # 원근 보정본으로 읽혔으면 보정본 모양도 비교 (반전·회전 비교는 그대로 유지: 반전된 화면 촬영본 대비)
        query_vecs["rect"] = clip_model.embed_image(rect)

    # 3) ChromaDB 후보 검색 (이미지 벡터 검색 ∪ 텍스트 벡터 검색)
    candidate_ids: set[str] = set()
    for v in query_vecs.values():
        candidate_ids |= {h["id"] for h in db.search_images(v)}
    if query_text_vec is not None:
        candidate_ids |= {h["id"] for h in db.search_texts(query_text_vec)}

    # 4) 후보별 유사도 계산
    candidates = []
    ocr_freq, pub = _ocr_doc_freq() if candidate_ids else (None, set())
    # 업로드 이미지 글자가 '제대로' 읽혔는가 → 글자 근거 규칙 적용 여부
    text_reliable = (ocr.get("quality", 1.0) >= config.OCR_MIN_QUALITY
                     and similarity.ngram_count(ocr["text"]) >= config.IMAGE_TEXT_MIN_NGRAMS)
    public_cov = similarity.public_coverage(ocr["text"], pub) if text_reliable else 0.0
    for cid in candidate_ids:
        doc = db.get_document(cid)
        if doc is None:
            continue
        clip_sim, angle = similarity.clip_similarity_tta(query_vecs, doc["image_vec"])
        ocr_res = similarity.ocr_similarity(ocr["text"], query_text_vec,
                                            doc["metadata"]["ocr_text"], doc["text_vec"], ocr_freq)
        ocr_sim = ocr_res["score"] if ocr_res else None
        final, method = similarity.final_similarity(clip_sim, ocr_sim)
        decision = risk_policy.evaluate_image(final, clip_only=ocr_sim is None)
        unique = None
        if public_cov >= config.PUBLIC_COVERAGE_ALLOW:
            # 규칙 ⓪: 글자 대부분이 공개 양식 → 빈 양식·공개 자료로 보고 ALLOW
            decision = risk_policy.evaluate(0.0)
            method += f" → 공개 양식 일치 {public_cov:.2f} (화이트리스트)"
        elif ocr.get("quality", 1.0) >= config.OCR_MIN_QUALITY and _company_mismatch(ocr["text"], doc["metadata"]["ocr_text"]):
            # 규칙 ⓪-1 (7주차): 인감·로고류 자산인데 업로드 글자의 회사명이 다름 → 타사 인감·로고
            decision = risk_policy.evaluate(0.0)
            method += " → 회사명 불일치 (타사 인감·로고로 판단)"
        elif text_reliable and ocr_res is not None:
            # 규칙 ①: 글자는 읽혔는데 이 문서만의 내용이 거의 없음 → 다른 문서 (빈 양식·같은 템플릿)
            unique = similarity.unique_match_ratio(ocr["text"], doc["metadata"]["ocr_text"], ocr_freq)
            if unique < config.IMAGE_MIN_UNIQUE:
                decision = risk_policy.evaluate(0.0)
                method += f" → 고유 내용 일치 {unique:.2f} < {config.IMAGE_MIN_UNIQUE} (다른 문서로 판단)"
        elif text_reliable and not doc["metadata"]["ocr_text"]:
            # 규칙 ②: 업로드엔 글자가 있는데 후보엔 없음 → 모양만으로는 판정하지 않음
            decision = risk_policy.evaluate(1.0 if clip_sim >= config.CLIP_ONLY_BLOCK_THRESHOLD else 0.0,
                                            block_th=2.0, warn_th=1.0)
            method += " → 후보에 글자 없음 (모양 단독 판정 제한)"
        candidates.append({
            "document_id": cid,
            "metadata": doc["metadata"],
            "clip_similarity": clip_sim,
            "clip_best_angle": angle,
            "ocr_similarity": ocr_sim,
            "ocr_detail": ocr_res,
            "final_similarity": final,
            "score_method": method,
            "unique_match": unique,
            "decision": decision.decision,
        })
    # 판정이 가장 강한 후보 우선, 같으면 점수 순 (CLIP 단독과 CLIP+OCR 은 임계값이 달라 점수만으로 비교 불가)
    candidates.sort(key=lambda c: (risk_policy.DECISION_RANK[c["decision"]], c["final_similarity"]),
                    reverse=True)

    if not candidates:
        decision = risk_policy.evaluate(0.0)
        result = _apply_risk({
            "matched": False, "matched_metadata": None,
            "clip_similarity": 0.0, "clip_best_angle": 0, "ocr_similarity": None,
            "ocr_detail": None, "final_similarity": 0.0, "score_method": "등록된 기밀 문서 없음",
            "decision": decision.decision, "risk_level": decision.risk_level,
            "message": decision.message, "query_ocr_text": ocr["text"],
            "query_ocr_angle": ocr["angle"], "query_rectified": ocr["rectified"], "candidates": [],
            "elapsed_sec": time.perf_counter() - t0,
        }, "image", user_id)
        return _log(result, "image", user_id, file_name, data, channel)

    best = candidates[0]
    d = best["decision"]
    decision = risk_policy.PolicyDecision(d, config.RISK_LEVELS[d], config.POLICY_MESSAGES[d])
    result = {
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
        "query_rectified": ocr["rectified"],
        "public_coverage": public_cov,
        "candidates": candidates,
    }
    _apply_risk(result, "image", user_id)
    result["elapsed_sec"] = time.perf_counter() - t0
    return _log(result, "image", user_id, file_name, data, channel)


_doc_freq_cache: tuple[tuple, object] | None = None


def _doc_freq():
    """등록 문서 전체의 n-gram 문서 빈도. 등록 문서 목록이 바뀔 때만 다시 계산."""
    global _doc_freq_cache
    texts, public = db.text_document_texts(), db.public_texts()
    key = (tuple(sorted((k, len(v)) for k, v in texts.items())), tuple(sorted((k, len(v)) for k, v in public.items())))
    if _doc_freq_cache is None or _doc_freq_cache[0] != key:
        _doc_freq_cache = (key, similarity.ngram_doc_freq_with_public(texts.values(), public.values(),
                                                                      strip=similarity.DOC_STRIP),
                           similarity.public_grams(public.values(), strip=similarity.DOC_STRIP))
    return _doc_freq_cache[1], _doc_freq_cache[2]


def register_public(data: bytes, file_name: str, name: str) -> dict:
    """
    공개 양식(화이트리스트) 등록: 회사 표준 빈 양식·공개 자료. 기밀로 판정하지 않으며,
    그 글자는 '흔한 글자'로 취급되어 기밀 판정 근거에서 빠진다. 이미지(OCR)·문서 파일 모두 가능.
    """
    ext = Path(file_name).suffix.lower()
    if ext in (".png", ".jpg", ".jpeg", ".bmp", ".webp"):
        import io
        text = ocr_model.extract_text(Image.open(io.BytesIO(data)).convert("RGB"))["text"]
    else:
        text = document_parser.extract_text(data, file_name)
    vec = text_embedding.embed_text(text)
    if vec is None:
        raise ValueError("공개 양식에서 텍스트를 추출하지 못했습니다.")
    public_id = f"PUB-{_safe_name(Path(file_name).stem)}"
    db.add_public(public_id, name, file_name, text, vec)
    return {"public_id": public_id, "text_chars": len(text)}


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
    if config.USE_SEMANTIC:
        sem_vec = text_embedding.embed_semantic(text)
        db.add_semantic_vector(document_id, sem_vec, {"document_id": document_id, "document_name": document_name,
                                                      "security_level": security_level, "file_name": file_name,
                                                      "file_type": ftype})
    return {
        "document_id": document_id,
        "file_name": file_name,
        "file_type": ftype,
        "text_chars": len(text),
        "embedding_dim": int(text_vec.shape[0]),
        "elapsed_sec": time.perf_counter() - t0,
    }


def detect_file(data: bytes, file_name: str, user_id: str | None = None, channel: str | None = None) -> dict:
    """업로드된 문서 파일이 등록된 기밀 문서와 얼마나 유사한지 판정."""
    t0 = time.perf_counter()
    text = document_parser.extract_text(data, file_name)
    query_vec = text_embedding.embed_text(text)

    candidates = []
    public_cov = 0.0
    if query_vec is not None:
        doc_freq, pub = _doc_freq()
        public_cov = similarity.public_coverage(text, pub, strip=similarity.DOC_STRIP)
        for hit in db.search_text_documents(query_vec):
            doc = db.get_text_document(hit["id"])
            res = similarity.doc_similarity(text, query_vec, doc["text"], doc["text_vec"], doc_freq)
            candidates.append({
                "document_id": hit["id"],
                "metadata": doc["metadata"],
                "doc_similarity": res["score"],
                "doc_detail": res,
            })
    candidates.sort(key=lambda c: c["doc_similarity"], reverse=True)

    best = candidates[0] if candidates else None
    score = best["doc_similarity"] if best else 0.0
    decision = risk_policy.evaluate(score, warn_th=config.DOC_WARNING_THRESHOLD)
    method = (f"임베딩×{config.DOC_EMBED_WEIGHT} + n-gram×{1 - config.DOC_EMBED_WEIGHT:.1f}"
              if best else ("텍스트 추출 실패" if query_vec is None else "등록된 기밀 문서 없음"))

    if public_cov >= config.PUBLIC_COVERAGE_ALLOW:
        # 글자 대부분이 공개 양식(화이트리스트) → 빈 양식·공개 자료
        decision = risk_policy.evaluate(0.0)
        method += f" → 공개 양식 일치 {public_cov:.2f} (화이트리스트)"

    # 의미 보조 판정: 글자 비교로는 ALLOW 지만 내용이 같은 경우(의역·형식 변환) → WARNING 으로 올림
    sem = None
    if config.USE_SEMANTIC and query_vec is not None and public_cov < config.PUBLIC_COVERAGE_ALLOW:
        hits = db.search_semantic(text_embedding.embed_semantic(text))
        if hits:
            sem = {"document_id": hits[0]["id"], "similarity": hits[0]["similarity"]}
            if decision.decision == "ALLOW" and sem["similarity"] >= config.SEMANTIC_WARNING_THRESHOLD:
                decision = risk_policy.evaluate(config.DOC_WARNING_THRESHOLD, warn_th=config.DOC_WARNING_THRESHOLD)
                method = f"의미 유사도 {sem['similarity']:.3f} ≥ {config.SEMANTIC_WARNING_THRESHOLD} (의역·형식 변환 의심)"
                hit = next((c for c in candidates if c["document_id"] == sem["document_id"]), None)
                if hit is None:
                    doc = db.get_text_document(sem["document_id"])
                    hit = {"document_id": sem["document_id"], "metadata": doc["metadata"],
                           "doc_similarity": score, "doc_detail": None}
                best = hit
    # 고유 식별값 일치 규칙(7주차): 개인정보·거래처 1건만 문장으로 옮긴 경우
    ident = None
    if config.USE_ID_MATCH and query_vec is not None and public_cov < config.PUBLIC_COVERAGE_ALLOW:
        ident = similarity.identifier_match(text, db.text_document_texts())
        if ident and len(ident["matched"]) >= config.ID_MATCH_MIN:
            if decision.decision == "ALLOW":
                decision = risk_policy.evaluate(config.DOC_WARNING_THRESHOLD, warn_th=config.DOC_WARNING_THRESHOLD)
                method = f"고유 식별값 {len(ident['matched'])}개 일치 (개인정보·거래처 1건 발췌 의심)"
                hit = next((c for c in candidates if c["document_id"] == ident["document_id"]), None)
                if hit is None:
                    doc = db.get_text_document(ident["document_id"])
                    hit = {"document_id": ident["document_id"], "metadata": doc["metadata"],
                           "doc_similarity": score, "doc_detail": None}
                best = hit
        else:
            ident = None
    result = {
        "matched": best is not None,
        "matched_metadata": best["metadata"] if best else None,
        "doc_similarity": score,
        "doc_detail": best["doc_detail"] if best else None,
        "final_similarity": score,
        "score_method": method,
        "semantic": sem,
        "identifier": ident,
        "public_coverage": public_cov,
        "decision": decision.decision,
        "risk_level": decision.risk_level,
        "message": decision.message,
        "query_text": text,
        "candidates": candidates,
    }
    _apply_risk(result, "file", user_id)
    result["elapsed_sec"] = time.perf_counter() - t0
    return _log(result, "file", user_id, file_name, data, channel)
