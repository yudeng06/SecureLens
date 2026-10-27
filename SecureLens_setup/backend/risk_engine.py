"""
리스크 스코어 연결 모듈 (6주차)

팀 리스크 공식을 판단 서버에 연결한다.
  기본: 정책표 단계 점수  R = G + A + 2·(E − U)   (risk_scorer formula="stage")
  비교용: 김유정 설계 가중합  R = 100 × M × S × (0.50·L + 0.25·P + 0.25·T)   (formula="v0.2")
- 공식 구현은 저장소의 `위험도 계산 공식/risk_scorer.py` 를 그대로 불러와 쓴다 (단일 원본 → 팀원이 고치면 바로 반영).
- 이 모듈은 '입력 만들기'만 담당한다.
    M : 파이프라인이 계산한 모델별 유사도 (CLIP / OCR / 문서 / 코드 / 의미) → VectorHit
    L·S : 자산 메타데이터 (dataset_hanbit/policy/confidential_assets_metadata.json, 없으면 등록 정보로 대체)
    P : 사용자 부서·역할 (dataset_hanbit/policy/users.csv)
    T : 매칭된 변형본 종류('ID#회전' 형태로 등록된 경우) + 입력 형태(문서 자산을 이미지로 올렸는지)
- 유사도 단계의 글자 근거 규칙(빈 양식·글자 불일치 등)으로 ALLOW 된 후보는 M 계산에서 뺀다
  (규칙이 '다른 문서'라고 판단한 후보로 위험 점수가 생기지 않도록).
"""
from __future__ import annotations

import csv
import importlib.util
import json
import sys
from functools import lru_cache

import config
from backend import policy_settings

_RISK_DECISION = {"차단": "BLOCK", "경고": "WARNING", "안전": "ALLOW"}


@lru_cache(maxsize=1)
def scorer():
    """`위험도 계산 공식/risk_scorer.py` 를 모듈로 불러온다 (폴더 이름에 공백·한글이 있어 import 문 대신 경로로 로드)."""
    spec = importlib.util.spec_from_file_location("risk_scorer", config.RISK_SCORER_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod      # dataclass 가 모듈을 찾을 수 있도록 먼저 등록
    spec.loader.exec_module(mod)
    return mod


def risk_config():
    """RiskConfig 기본값 + 실측으로 보정한 τ (config.RISK_TAU) + 관리자 화면에서 바꾼 설정 (runtime/policy_settings.json)."""
    cfg = scorer().RiskConfig()
    cfg.tau = {**cfg.tau, **config.RISK_TAU}
    return policy_settings.apply(cfg)


@lru_cache(maxsize=1)
def _asset_meta() -> dict:
    if config.ASSET_METADATA_PATH.exists():
        return json.loads(config.ASSET_METADATA_PATH.read_text(encoding="utf-8"))
    return {}


@lru_cache(maxsize=1)
def users() -> dict:
    """user_id → {성명, department, role, ...}"""
    if not config.USERS_PATH.exists():
        return {}
    with open(config.USERS_PATH, encoding="utf-8-sig") as f:
        return {r["user_id"]: r for r in csv.DictReader(f)}


def user_context(user_id: str | None):
    u = users().get(user_id or "")
    return scorer().UserContext(u["user_id"], u["department"], u["role"]) if u else None


def asset_meta(doc_id: str, chroma_meta: dict | None, file_type: str | None) -> dict:
    """정책 메타데이터가 있으면 그것을, 없으면(관리자가 화면에서 새로 등록한 문서) 등록 정보로 최소 메타 생성."""
    m = _asset_meta().get(doc_id)
    if m:
        return m
    level = config.SECURITY_LEVEL_TO_CONFIDENTIALITY.get((chroma_meta or {}).get("security_level", ""), "기밀")
    content = {"code": "source_code", "document": "text_document", "text": "text_document"}.get(file_type or "", "image")
    # 허용 부서·역할 미정의 → risk_scorer 의 fail-closed(비허가) 규칙을 따른다
    return {"doc_id": doc_id, "confidentiality_level": level, "content_type": content, "department": "",
            "allowed_departments": [], "allowed_roles": [], "status": "active", "is_whitelisted": False}


def _split_variant(cid: str) -> tuple[str, str]:
    base, _, variant = cid.partition("#")
    return base, (variant or "원본")


def assess_image(result: dict, user_id: str | None) -> dict:
    """detect() 결과 → 리스크 평가."""
    s = scorer()
    hits = []
    for c in result["candidates"]:
        if c["decision"] == "ALLOW":
            continue
        doc_id, variant = _split_variant(c["document_id"])
        model = "CLIP-only" if c["ocr_similarity"] is None else "image-final"
        hits.append(s.VectorHit(doc_id, model, variant, c["final_similarity"]))
    metas = {c["document_id"].split("#")[0]: asset_meta(c["document_id"].split("#")[0], c["metadata"], None)
             for c in result["candidates"]}
    return _assess(hits, metas, user_id, "image")


def assess_file(result: dict, user_id: str | None) -> dict:
    """detect_file() 결과 → 리스크 평가."""
    s = scorer()
    hits, metas = [], {}
    for c in result["candidates"]:
        ftype = c["metadata"].get("file_type")
        metas[c["document_id"]] = asset_meta(c["document_id"], c["metadata"], ftype)
        if result["decision"] == "ALLOW" or c["doc_similarity"] < config.DOC_WARNING_THRESHOLD:
            continue
        model = "code-embed" if ftype == "code" else "text-embed"
        hits.append(s.VectorHit(c["document_id"], model, "원본", c["doc_similarity"]))
    sem = result.get("semantic")
    if sem and result["decision"] != "ALLOW" and sem["similarity"] >= config.SEMANTIC_WARNING_THRESHOLD:
        md = result["matched_metadata"] or {}
        metas.setdefault(sem["document_id"], asset_meta(sem["document_id"], md, md.get("file_type")))
        hits.append(s.VectorHit(sem["document_id"], "semantic-embed", "원본", sem["similarity"]))
    # 식별값(7주차)·표 칸(8주차)이 그대로 나온 문서 → 유사도는 낮아도 그 문서의 발췌로 보고
    # WARNING 기준값을 M 입력으로 쓴다
    for exact in (result.get("identifier"), result.get("table_cells")):
        if not exact or result["decision"] == "ALLOW":
            continue
        md = result["matched_metadata"] or {}
        metas.setdefault(exact["document_id"], asset_meta(exact["document_id"], md, md.get("file_type")))
        best = max((c["doc_similarity"] for c in result["candidates"] if c["document_id"] == exact["document_id"]),
                   default=0.0)
        hits.append(s.VectorHit(exact["document_id"], "text-embed", "원본", max(best, config.DOC_WARNING_THRESHOLD)))
    return _assess(hits, metas, user_id, "text")


def _assess(hits, metas: dict, user_id: str | None, modality: str) -> dict:
    cfg = risk_config()
    r = scorer().assess(hits, metas, user_context(user_id), modality, cfg)
    top = r["top"]
    return {
        "formula": cfg.formula,   # "stage" (정책표 단계 점수, 기본) / "v0.2" (가중합)
        "risk": r["risk"],
        "decision": _RISK_DECISION[r["decision"]],
        "decision_ko": r["decision"],
        "user": users().get(user_id or ""),
        "top": top,          # breakdown(점수 분해), override(관문·강제 규칙), stage 면 G·A·E·U 포함
        "all": r["all"],
    }
