"""
등록 / 탐지 전체 흐름 (Streamlit 과 FastAPI 가 같은 함수를 호출)

[등록]  이미지 → CLIP 임베딩 → OCR → 텍스트 임베딩 → ChromaDB 저장
[탐지]  이미지 → CLIP 임베딩(회전 TTA) → ChromaDB 검색 → 코사인 유사도
        → OCR → OCR 텍스트 유사도 → 최종 유사도 → 정책 판정

[문서 파일 등록]  Word/PDF/코드 → 텍스트 추출 → 텍스트 임베딩 → ChromaDB 저장
[문서 파일 탐지]  텍스트 추출 → 텍스트 임베딩 → ChromaDB 검색 → 문서 유사도(공통 n-gram 가중치↓) → 정책 판정
"""
from __future__ import annotations

import hashlib
import re
import time
from collections import OrderedDict
from pathlib import Path

from PIL import Image

import config
from ai import clip_model, document_parser, drawing, embedded, ocr_model, rectify, seal, text_embedding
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


_seal_cache: tuple[tuple, dict] | None = None


_drawing_cache: tuple | None = None


def _seal_assets() -> dict:
    """등록 이미지 중 '인감 자산'(이미지 대부분이 인감 1개)의 인영 마스크·CLIP 벡터. 등록 상태가 바뀔 때만 다시 계산."""
    global _seal_cache
    key = db.registry_version()
    if _seal_cache is None or _seal_cache[0] != key:
        assets = {}
        for d in db.list_documents():
            did = d["document_id"]
            path = config.CONFIDENTIAL_DIR / d["file_name"]
            if "#" in did or not path.exists():
                continue
            found = seal.find_seals(Image.open(path))
            if found and found[0]["area_ratio"] >= config.SEAL_ASSET_MIN_AREA:
                m = seal.ink_mask(found[0]["norm"])
                if m is not None:
                    assets[did] = {"mask": m, "vec": clip_model.embed_image(found[0]["norm"])}
        _seal_cache = (key, assets)
    return _seal_cache[1]


def _drawing_refs() -> dict:
    """등록 이미지 중 도면 자산(이름 기준)의 SIFT 특징점 — 등록 도면끼리 공통인 양식 특징점은 뺀 것 (14주차).
    등록 상태가 바뀔 때만 다시 계산."""
    global _drawing_cache
    key = db.registry_version()
    if _drawing_cache is None or _drawing_cache[0] != key:
        refs = {}
        for d in db.list_documents():
            did = d["document_id"]
            path = config.CONFIDENTIAL_DIR / d["file_name"]
            if "#" in did or not path.exists() or not drawing.is_drawing(d["document_name"]):
                continue
            refs[did] = drawing.features(Image.open(path))
        _drawing_cache = (key, drawing.remove_common(refs))
    return _drawing_cache[1]


def _drawing_candidate(image: Image.Image, query_vecs: dict) -> dict | None:
    """도면 일부 대조 (14주차): 업로드가 등록 도면의 일부(모서리 크롭 등)로 확인되면 그 도면 후보 (최소 WARNING)."""
    refs = _drawing_refs()
    aid, m = drawing.best_match(image, refs)
    if aid is None or not m["plausible"] or m["cells"] < config.DRAWING_MIN_CELLS:
        return None
    doc = db.get_document(aid)
    clip_sim, angle = similarity.clip_similarity_tta(query_vecs, doc["image_vec"])
    d = risk_policy.evaluate(1.0, block_th=2.0, warn_th=1.0)
    return {"document_id": aid, "metadata": doc["metadata"], "clip_similarity": clip_sim, "clip_best_angle": angle,
            "ocr_similarity": None, "ocr_detail": None, "final_similarity": clip_sim,
            "score_method": (f"도면 일부 일치: 특징점 {m['inliers']}개가 {m['cells']}칸에 고르게 분포 "
                             f"≥ {config.DRAWING_MIN_CELLS}칸 (공통 양식 제외)"),
            "unique_match": None, "decision": d.decision, "drawing_match": m}


def _seal_candidates(image: Image.Image, query_text: str = "") -> tuple[list[dict], dict, bool]:
    """문서 속 인감 (9주차): 업로드 이미지의 붉은 인감을 잘라 등록 인감과 인영 대조.
    가운데 띠 일치도 ≥ SEAL_MATCH_TH 인 것만 후보로 올리고, 강도는 기존 CLIP 단독 기준으로 판정 (최소 WARNING).
    반환: (후보들, 인감 자산별 최고 인영 일치도, 업로드 이미지가 인감 단독인가)"""
    assets = _seal_assets()
    if not assets:
        return [], {}, False
    out, best_imp, seal_alone = {}, {}, False
    for s in seal.find_seals(image):
        q = seal.ink_mask(s["norm"])
        if q is None:
            continue
        seal_alone |= s["area_ratio"] >= config.SEAL_ASSET_MIN_AREA
        qv = None
        for aid, a in assets.items():
            imp = seal.impression_score(q, a["mask"])
            best_imp[aid] = max(best_imp.get(aid, 0.0), imp)
            if imp < config.SEAL_MATCH_TH:
                continue
            if (s["area_ratio"] >= config.SEAL_ASSET_MIN_AREA
                    and _company_mismatch(query_text, db.get_document(aid)["metadata"]["ocr_text"])):
                continue   # 인감 단독 이미지에서 다른 회사명이 읽힘 (규칙 ⓪-1) → 인영이 비슷해도 우리 인감 아님
                           # (문서 속 인감에는 적용 안 함: 문서 OCR 이 우리 회사명 줄을 놓치면 오판)
            qv = clip_model.embed_image(s["norm"]) if qv is None else qv
            clip_sim = similarity.cosine(qv, a["vec"])
            d = risk_policy.evaluate_image(clip_sim, clip_only=True)
            if d.decision == "ALLOW":
                d = risk_policy.evaluate(1.0, block_th=2.0, warn_th=1.0)   # 인영이 맞으면 최소 WARNING
            c = {"document_id": aid, "metadata": db.get_document(aid)["metadata"], "clip_similarity": clip_sim,
                 "clip_best_angle": "seal", "ocr_similarity": None, "ocr_detail": None, "final_similarity": clip_sim,
                 "score_method": f"문서 속 인감 인영 대조 {imp:.2f} ≥ {config.SEAL_MATCH_TH} (인감 CLIP {clip_sim:.3f})",
                 "unique_match": None, "decision": d.decision, "seal_box": s["box"], "seal_impression": imp}
            prev = out.get(aid)
            if prev is None or imp > prev["seal_impression"]:
                out[aid] = c
    return list(out.values()), best_imp, seal_alone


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


_result_cache: OrderedDict = OrderedDict()


def _cache_key(kind: str, data: bytes | None, *extra) -> tuple | None:
    """같은 파일 판정 결과 캐시 키 (8주차): 파일 해시 + 등록 상태. 원본 바이트가 없으면 캐시 안 함."""
    if not config.USE_RESULT_CACHE or not data:
        return None
    return (kind, hashlib.sha256(data).hexdigest(), extra, db.registry_version())


def _cached(key, t0: float, user_id, file_name, data, channel) -> dict | None:
    """캐시에 있으면 유사도 단계는 그대로 쓰고 리스크만 다시 계산 (reassess)."""
    if key is None or key not in _result_cache:
        return None
    _result_cache.move_to_end(key)
    r = reassess(_result_cache[key], user_id, file_name, data, channel)
    r.update(cached=True, elapsed_sec=time.perf_counter() - t0)
    return r


def _store(key, result: dict) -> None:
    if key is not None:
        _result_cache[key] = {**result, "cached": False}
        while len(_result_cache) > config.RESULT_CACHE_SIZE:
            _result_cache.popitem(last=False)


def detect(image: Image.Image, use_tta: bool | None = None, user_id: str | None = None,
           file_name: str | None = None, data: bytes | None = None, channel: str | None = None) -> dict:
    """이미지 탐지. file_name·data(원본 바이트, 해시용)·channel 은 감사 로그에만 쓰인다."""
    t0 = time.perf_counter()
    use_tta = config.CLIP_ROTATION_TTA if use_tta is None else use_tta
    key = _cache_key("image", data, use_tta)
    hit = _cached(key, t0, user_id, file_name, data, channel)
    if hit is not None:
        return hit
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

    # 2-1) 메신저·화면 캡처 안의 이미지 영역 (8주차): 잘라낸 영역의 모양·글자도 따로 비교
    #      (대화방 배경·말풍선 글자가 섞이면 CLIP 점수와 '고유 내용 일치' 비율이 낮아져 놓치던 문제)
    texts = [(ocr["text"], query_text_vec, ocr)]
    # (모니터 촬영처럼 원근 보정 영역이 잡힌 사진은 보정 쪽에서 처리하므로 건너뜀)
    emb = embedded.crop(image) if config.USE_EMBED_CROP and rect is None else None
    if emb is not None:
        query_vecs["embed"] = clip_model.embed_image(emb)
        e_ocr = ocr_model.extract_text(emb, try_rotations=False)
        if similarity.ngram_count(e_ocr["text"]) >= config.IMAGE_TEXT_MIN_NGRAMS:
            texts.append((e_ocr["text"], text_embedding.embed_text(e_ocr["text"]), e_ocr))

    # 3) ChromaDB 후보 검색 (이미지 벡터 검색 ∪ 텍스트 벡터 검색 ∪ 글자 겹침 상위 문서)
    candidate_ids: set[str] = set()
    for v in query_vecs.values():
        candidate_ids |= {h["id"] for h in db.search_images(v)}
    for t, tv, _ in texts:
        if tv is not None:
            candidate_ids |= {h["id"] for h in db.search_texts(tv)}
    if candidate_ids:
        ocr_all = db.ocr_texts()
        for t, _, _ in texts:
            candidate_ids |= set(similarity.ngram_candidates(t, ocr_all))

    # 4) 후보별 유사도 계산
    candidates = []
    ocr_freq, pub = _ocr_doc_freq() if candidate_ids else (None, set())

    def reliable(o: dict) -> bool:
        """업로드 이미지 글자가 '제대로' 읽혔는가 → 글자 근거 규칙 적용 여부"""
        return o.get("quality", 1.0) >= config.OCR_MIN_QUALITY and similarity.ngram_count(o["text"]) >= config.IMAGE_TEXT_MIN_NGRAMS

    def weak(o: dict) -> bool:
        """글자가 몇 개밖에 안 읽힘 (8주차): 쓰레기 글자 몇 개로 '다른 문서' 판단을 하지 않음"""
        return config.WEAK_OCR_CLIP_ONLY and not o.get("rectified") and o.get("score", 1e9) < config.OCR_MIN_CHARS

    text_reliable = reliable(ocr)
    public_cov = similarity.public_coverage(ocr["text"], pub) if text_reliable else 0.0

    def judge(doc: dict, clip_sim: float, text: str, text_vec, o: dict) -> dict:
        """후보 1개를 업로드 글자 1벌(전체 또는 잘라낸 영역)로 판정."""
        ocr_res = similarity.ocr_similarity(text, text_vec, doc["metadata"]["ocr_text"], doc["text_vec"], ocr_freq)
        ocr_sim = ocr_res["score"] if ocr_res else None
        final, method = similarity.final_similarity(clip_sim, ocr_sim)
        decision = risk_policy.evaluate_image(final, clip_only=ocr_sim is None)
        unique = None
        if public_cov >= config.PUBLIC_COVERAGE_ALLOW:
            # 규칙 ⓪: 글자 대부분이 공개 양식 → 빈 양식·공개 자료로 보고 ALLOW
            decision = risk_policy.evaluate(0.0)
            method += f" → 공개 양식 일치 {public_cov:.2f} (화이트리스트)"
        elif o.get("quality", 1.0) >= config.OCR_MIN_QUALITY and _company_mismatch(text, doc["metadata"]["ocr_text"]):
            # 규칙 ⓪-1 (7주차): 인감·로고류 자산인데 업로드 글자의 회사명이 다름 → 타사 인감·로고
            decision = risk_policy.evaluate(0.0)
            method += " → 회사명 불일치 (타사 인감·로고로 판단)"
        elif reliable(o) and weak(o) and clip_sim >= config.CLIP_ONLY_BLOCK_THRESHOLD:
            # 규칙 ①-0 (8주차): 글자는 몇 개만(쓰레기 글자) 읽혔는데 모양이 거의 같음 → 글자 비교 대신 CLIP 단독
            #   (15° 기울인 통장 사본처럼 OCR 실패로 '다른 문서' 판정되던 문제. 모양이 애매하면 기존 규칙 ① 그대로)
            final, method = clip_sim, "CLIP only (글자 거의 안 읽힘, 모양 일치)"
            decision = risk_policy.evaluate_image(final, clip_only=True)
        elif reliable(o) and ocr_res is not None:
            # 규칙 ①: 글자는 읽혔는데 이 문서만의 내용이 거의 없음 → 다른 문서 (빈 양식·같은 템플릿)
            unique = similarity.unique_match_ratio(text, doc["metadata"]["ocr_text"], ocr_freq)
            if unique < config.IMAGE_MIN_UNIQUE:
                decision = risk_policy.evaluate(0.0)
                method += f" → 고유 내용 일치 {unique:.2f} < {config.IMAGE_MIN_UNIQUE} (다른 문서로 판단)"
        elif reliable(o) and not doc["metadata"]["ocr_text"]:
            # 규칙 ②: 업로드엔 글자가 있는데 후보엔 없음 → 모양만으로는 판정하지 않음
            decision = risk_policy.evaluate(1.0 if clip_sim >= config.CLIP_ONLY_BLOCK_THRESHOLD else 0.0,
                                            block_th=2.0, warn_th=1.0)
            method += " → 후보에 글자 없음 (모양 단독 판정 제한)"
        return {"ocr_similarity": ocr_sim, "ocr_detail": ocr_res, "final_similarity": final,
                "score_method": method, "unique_match": unique, "decision": decision.decision}

    for cid in candidate_ids:
        doc = db.get_document(cid)
        if doc is None:
            continue
        clip_sim, angle = similarity.clip_similarity_tta(query_vecs, doc["image_vec"])
        # 글자 1벌씩 판정해 가장 강한 쪽 (잘라낸 영역 쪽이 채택되면 근거에 표시)
        tries = [judge(doc, clip_sim, t, tv, o) for t, tv, o in texts]
        best_try = max(enumerate(tries), key=lambda x: (risk_policy.DECISION_RANK[x[1]["decision"]],
                                                       x[1]["final_similarity"]))
        j = best_try[1]
        if best_try[0] > 0:
            j["score_method"] += " [캡처 안 이미지 영역]"
        candidates.append({
            "document_id": cid,
            "metadata": doc["metadata"],
            "clip_similarity": clip_sim,
            "clip_best_angle": angle,
            **j,
        })
    # 5) 문서 속 인감 (9주차): 인영이 맞으면 그 인감 자산 후보를 추가 (같은 자산 후보보다 강할 때만 교체).
    #    공개 양식 화이트리스트(규칙 ⓪)보다 우선 — 공개 서식에 찍힌 우리 인감도 유출이므로
    if config.USE_SEAL:
        seal_cands, best_imp, seal_alone = _seal_candidates(
            image, ocr["text"] if ocr.get("quality", 1.0) >= config.OCR_MIN_QUALITY else "")
        if seal_alone:
            # 업로드가 인감 단독 이미지인데 인영이 안 맞음 → 모양만 같은 타사 인감 (한문 인감은 OCR 회사명 규칙이 못 읽음)
            for c in candidates:
                aid = c["document_id"].split("#")[0]
                if aid in best_imp and best_imp[aid] < config.SEAL_MATCH_TH and c["decision"] != "ALLOW":
                    c["decision"] = "ALLOW"
                    c["score_method"] += f" → 인영 불일치 {best_imp[aid]:.2f} < {config.SEAL_MATCH_TH} (타사 인감)"
        elif seal.red_mask(image).mean() >= config.SEAL_PARTIAL_MIN_RED:
            # [11주차] 잘린 인감: 인감 단독으로 안 잡혔는데 이미지 대부분이 붉은 잉크 → 가운데만 자른 인감일 수 있음
            #   (원 테두리가 끊겨 find_seals 가 못 잡음). 등록 인감도 같은 비율로 잘라 띠를 대조하고,
            #   띠가 보이는데(≥ SEAL_PARTIAL_MIN_IMP) 어느 등록 인감과도 안 맞으면(< SEAL_MATCH_TH) 타사 인감 일부로 보고,
            #   인감 자산 후보와 '그림만 비교한(CLIP 단독)' 다른 자산 후보를 ALLOW (인감 조각이 도면 등과 모양이 비슷한 것은 근거 아님).
            #   띠가 안 보이는 크롭(모서리 등, < SEAL_PARTIAL_MIN_IMP)은 판단할 수 없으므로 판정을 그대로 둔다.
            imps = {aid: seal.partial_impression(image, a["mask"]) for aid, a in _seal_assets().items()}
            imps = {k: v for k, v in imps.items() if v is not None}
            best = max(imps.values(), default=None)
            if best is not None and config.SEAL_PARTIAL_MIN_IMP <= best < config.SEAL_MATCH_TH:
                for c in candidates:
                    aid = c["document_id"].split("#")[0]
                    if c["decision"] != "ALLOW" and (aid in imps or c["ocr_similarity"] is None):
                        c["decision"] = "ALLOW"
                        c["score_method"] += f" → 잘린 인감 인영 불일치 {best:.2f} < {config.SEAL_MATCH_TH} (타사 인감 일부)"
        for sc in seal_cands:
            i = next((k for k, c in enumerate(candidates) if c["document_id"] == sc["document_id"]), None)
            if i is None:
                candidates.append(sc)
            elif risk_policy.DECISION_RANK[sc["decision"]] > risk_policy.DECISION_RANK[candidates[i]["decision"]]:
                candidates[i] = sc
    # 6) 도면 일부 (14주차): 이미 차단 판정이 있으면 생략. 같은 도면 후보가 안전이면 경고로 올림
    if config.USE_DRAWING_MATCH and not any(c["decision"] == "BLOCK" for c in candidates):
        dc = _drawing_candidate(image, query_vecs)
        if dc is not None:
            i = next((k for k, c in enumerate(candidates) if c["document_id"] == dc["document_id"]), None)
            if i is None:
                candidates.append(dc)
            elif risk_policy.DECISION_RANK[dc["decision"]] > risk_policy.DECISION_RANK[candidates[i]["decision"]]:
                dc["score_method"] = candidates[i]["score_method"] + " → " + dc["score_method"]
                dc["ocr_similarity"], dc["ocr_detail"] = candidates[i]["ocr_similarity"], candidates[i]["ocr_detail"]
                candidates[i] = dc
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
            "query_ocr_angle": ocr["angle"], "query_rectified": ocr["rectified"], "query_embedded": emb is not None,
            "candidates": [],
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
        "query_embedded": emb is not None,
        "public_coverage": public_cov,
        "candidates": candidates,
    }
    _apply_risk(result, "image", user_id)
    result["elapsed_sec"] = time.perf_counter() - t0
    _store(key, result)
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
    key = _cache_key("file", data, Path(file_name).suffix.lower())
    hit = _cached(key, t0, user_id, file_name, data, channel)
    if hit is not None:
        return hit
    text = document_parser.extract_text(data, file_name)
    if not text.strip():  # 12주차: 글자 없는 문서(스캔 PDF 등)를 '안전'으로 조용히 통과시키지 않음
        raise ValueError(document_parser.NO_TEXT_MSG)
    query_vec = text_embedding.embed_text(text)

    candidates = []
    public_cov = 0.0
    if query_vec is not None:
        doc_freq, pub = _doc_freq()
        public_cov = similarity.public_coverage(text, pub, strip=similarity.DOC_STRIP)
        # 의미 벡터 검색 ∪ 글자 겹침 상위 문서 (8주차: 숫자·이름만 있는 표 발췌도 원본을 후보에 넣음)
        ids = [h["id"] for h in db.search_text_documents(query_vec)]
        ids += [i for i in similarity.ngram_candidates(text, db.text_document_texts(), strip=similarity.DOC_STRIP)
                if i not in ids]
        for cid in ids:
            doc = db.get_text_document(cid)
            res = similarity.doc_similarity(text, query_vec, doc["text"], doc["text_vec"], doc_freq)
            candidates.append({
                "document_id": cid,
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
    # 표 파일 칸 단위 일치 규칙(8주차): 이름 열만 뽑는 식의 표 발췌
    cells = None
    if (config.USE_CELL_MATCH and query_vec is not None and public_cov < config.PUBLIC_COVERAGE_ALLOW
            and Path(file_name).suffix.lower() in config.TABULAR_EXTENSIONS):
        cells = similarity.cell_match(text, db.text_document_texts())
        if cells and cells["matched"] >= config.CELL_MATCH_MIN and cells["ratio"] >= config.CELL_MATCH_RATIO:
            if decision.decision == "ALLOW":
                decision = risk_policy.evaluate(config.DOC_WARNING_THRESHOLD, warn_th=config.DOC_WARNING_THRESHOLD)
                method = f"표 칸 {cells['matched']}/{cells['cells']}개 일치 (표 일부 열·행 발췌 의심)"
                hit = next((c for c in candidates if c["document_id"] == cells["document_id"]), None)
                if hit is None:
                    doc = db.get_text_document(cells["document_id"])
                    hit = {"document_id": cells["document_id"], "metadata": doc["metadata"],
                           "doc_similarity": score, "doc_detail": None}
                best = hit
        else:
            cells = None
    result = {
        "matched": best is not None,
        "matched_metadata": best["metadata"] if best else None,
        "doc_similarity": score,
        "doc_detail": best["doc_detail"] if best else None,
        "final_similarity": score,
        "score_method": method,
        "semantic": sem,
        "identifier": ident,
        "table_cells": cells,
        "public_coverage": public_cov,
        "decision": decision.decision,
        "risk_level": decision.risk_level,
        "message": decision.message,
        "query_text": text,
        "candidates": candidates,
    }
    _apply_risk(result, "file", user_id)
    result["elapsed_sec"] = time.perf_counter() - t0
    _store(key, result)
    return _log(result, "file", user_id, file_name, data, channel)
