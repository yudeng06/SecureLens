"""
risk_scorer.py — 유사도 + 메타데이터 기반 리스크 스코어 (참조 구현 v0.3)

공식 (v0.2, formula="v0.2")
    R = 100 × M × S × (0.50·L + 0.25·P + 0.25·T)     (0~100점)
      M : 매칭 확신도 (모델별 코사인 유사도를 0~1로 보정·결합)
      L : 보안등급 계수 (일반 0 / 대외비 0.4 / 기밀 0.7 / 극비 1.0)
      P : 권한 불일치도 (허가 0 / 부분허가 0.5 / 비허가 1.0)
      T : 우회 의도 계수 (매칭된 변형 벡터 유형 + 입력 모달리티)
      S : 자산 상태 계수 (active 1.0 / archived 0.9 / deprecated 0.7)
    판정: R < 30 안전 · 30 ≤ R < 50 경고 · R ≥ 50 차단  (+ 강제 규칙)

    [v0.3 기본값] cfg.formula = "stage" — 정책표 단계 점수 (RiskConfig (10) 참고). 위 가중합은 formula="v0.2"
    R = G + A + 2·(E − U)     (정수)   판정: R ≤ 1 안전 · 2~3 경고 · R ≥ 4 차단

- 외부 의존성 없음 (표준 라이브러리만 사용). ChromaDB 결과를 dict로 넘기면 됨.
- 모든 상수는 RiskConfig 하나에 모아 두었음 → 관리자 UI에서 이 값만 바꾸면 됨.

변경 이력
  v0.3 (2026-10-27) — 정책표 단계 점수(formula="stage") 추가 · 기본값으로 전환 (v0.2 는 formula="v0.2")
    소수 계수(0.4·0.7·0.55 등)와 30/50 없이, 등급 단계 + 권한 불일치 수로 팀 정책표를 그대로 표현.
    매칭 강도는 곱하지 않고 '불확실 매칭 −1단계'로만 반영 → M 바닥값 불필요. 보정 항목은 모듈로 켜고 끔
  v0.2 (2026-10-06) — 반출 시나리오 240건 불일치 분석 반영 (P항목_유지_실험결과.md 7장)
    1. M 바닥값(m_floor): τ_low 이상인 매칭은 M을 최소 m_floor로 보정
       → hard 변형(의역 등)이 M≈0.2로 '안전'까지 떨어지던 문제 (정책표: 한 단계만 하향)
    2. 허가 사용자 상한(permitted_cap): P=0이면 최종 판정을 최대 '경고'로 제한
       → τ_high 포화로 M=1이면 극비 허가가 R=50.0으로 '차단'되던 문제 (정책표: 경고)
    3. 극비 강제차단은 P>0(권한 불일치)일 때만 적용
    4. 변형 유형 판정을 같은 모델 안에서만 비교
       → v0.1은 모든 모델의 원본 최댓값과 변형 최댓값을 비교해서, 스케일이 높은 CLIP 원본(0.92)이
         OCR이 분명히 잡은 변형(원본 0.60 / 워터마크제거 0.75)을 가려 '원본'으로 판정하는 문제
    5. 기본 인자 cfg=RiskConfig() → cfg=None (함수 정의 시점에 만든 객체가 모든 호출에 공유되던 문제)
    6. 결과 dict에 version 필드 추가
  v0.1 — 최초 설계
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

VERSION = "0.3"


# ────────────────────────────────────────────────────────────────────
# 1. 설정값 (관리자 UI에서 조정하는 대상)
# ────────────────────────────────────────────────────────────────────
@dataclass
class RiskConfig:
    # (1) 모델별 유사도 보정 구간 [tau_low, tau_high]
    #     tau_low 미만 → M=0 (무관),  tau_low → M=m_floor,  tau_high 이상 → M=1
    #     ※ 판단 서버에서는 config.RISK_TAU 로 덮어씀 (backend/risk_engine.py)
    tau: dict = field(default_factory=lambda: {
        "CLIP-vision":    (0.80, 0.95),
        "OCR-text-embed": (0.60, 0.85),
        "text-embed":     (0.60, 0.85),
        "code-embed":     (0.70, 0.90),
    })
    # (1-1) [v0.2] M 바닥값: 유사도 단계 기준선(tau_low)을 넘은 매칭은 '탐지는 된 것'이므로 최소 이 값
    #       0.55 근거: T=0, S=1, M=0.55 에서 극비 비허가 41(경고)·기밀 비허가 33(경고)·대외비 비허가 25(안전)
    #                 → 강한 매칭 대비 정확히 한 단계 하향. 0.50 이면 기밀 비허가가 30.0으로 경계에 걸림
    #       0 으로 두면 v0.1 과 같은 선형 보정
    m_floor: float = 0.55
    # (2) 보안등급 계수 L
    level_coef: dict = field(default_factory=lambda: {
        "일반": 0.0, "대외비": 0.4, "기밀": 0.7, "극비": 1.0,
    })
    # (3) 권한 불일치도 P
    perm_coef: dict = field(default_factory=lambda: {
        "허가": 0.0, "부분허가": 0.5, "비허가": 1.0,
    })
    perm_if_policy_empty: float = 1.0   # allowed_* 가 비어 있으면 fail-closed(비허가 취급)
    # (4) 우회 의도 계수 T — 가장 유사했던 '변형 벡터'의 종류
    variant_coef: dict = field(default_factory=lambda: {
        "원본": 0.0, "크롭": 0.3, "밝기색상보정": 0.3, "회전": 0.4,
        "캡처재촬영": 0.6, "워터마크제거": 1.0,
    })
    variant_margin: float = 0.02        # 같은 모델에서 변형 벡터가 원본보다 이만큼 더 높아야 '변형 매칭'
    cross_modal_T_floor: float = 0.6    # 문서/코드 자산인데 입력이 이미지 → 화면캡처로 간주
    # (5) 자산 상태 계수 S
    status_coef: dict = field(default_factory=lambda: {
        "active": 1.0, "archived": 0.9, "deprecated": 0.7,
    })
    # (6) 가중치 (합 = 1)
    w_level: float = 0.50
    w_perm: float = 0.25
    w_evasion: float = 0.25
    # (7) 판정 임계값
    th_warn: float = 30.0
    th_block: float = 50.0
    # (8) 강제 규칙
    min_match: float = 0.05             # M이 이보다 낮으면 점수 계산 없이 안전
    topsecret_block_M: float = 0.80     # 극비 + M≥0.8 + 권한 불일치(P>0) → 무조건 차단  [v0.2: P>0 조건 추가]
    evasion_warn_T: float = 1.0         # 기밀 이상 + 워터마크제거 매칭 → 최소 경고
    # (9) [v0.2] 허가 사용자 상한: P=0 이면 최종 판정은 최대 '경고' (정책표: 허가자는 차단하지 않음)
    permitted_cap: bool = True
    #     허가 사용자라도 T가 이 값 이상이면 차단 유지 (팀 결정 사항 — None 이면 예외 없음)
    #     예: 1.0 으로 두면 허가자가 워터마크를 지워 반출한 경우는 차단
    permitted_cap_exempt_T: float | None = None
    # (10) [v0.3] 계산 방식: "stage" = 정책표 단계 점수 (기본값) / "v0.2" = 위 가중합 공식 (비교용)
    #      stage:  R = G + A + 2·(E − U)  (+ 선택 모듈 ±2)   판정: R ≤ 1 안전 · 2~3 경고 · R ≥ 4 차단
    #        G 등급 단계 (Grade)      : 일반 0 / 대외비 1 / 기밀 2 / 극비 3  (보안등급의 순서)
    #        A 권한 불일치 수 (Access) : 부서 불일치 1 + 역할 불일치 1  (0 / 1 / 2)
    #        E 우회 흔적 (Evasion)    : 캡처재촬영·워터마크제거 매칭, 또는 문서·코드 자산을 이미지로 올림 → 1
    #        U 불확실 매칭 (Uncertain): 유사도가 τ 구간의 아래쪽 절반 (x < ambiguous_x) → 1
    #      근거: G + A 만으로 팀 정책표 12칸이 모두 재현됨 (경고가 시작되는 가장 낮은 칸 = 대외비×부분허가 2점,
    #            차단이 시작되는 가장 낮은 칸 = 기밀×비허가 · 극비×부분허가 4점).
    #            보정 1단계 = 경고 구간 폭(2점) → ±2점은 판정을 정확히 한 단계 올리거나 내림
    formula: str = "stage"
    grade_stage: dict = field(default_factory=lambda: {"일반": 0, "대외비": 1, "기밀": 2, "극비": 3})
    stage_warn: int = 2
    stage_block: int = 4
    stage_step: int = 2                 # 판정 한 단계 = 경고 구간 폭 (stage_block - stage_warn)
    ambiguous_x: float = 0.5            # x = τ 구간 안에서의 위치 (τ_low 0 ~ τ_high 1). 절반 미만이면 '불확실 매칭'
    evasion_variants: tuple = ("캡처재촬영", "워터마크제거")
    #      보정 모듈 켜기/끄기 (상황별 프로필로 관리자 화면에서 조정). 켜진 모듈만 ±1단계(±stage_step) 반영
    #        우회 흔적 +1 / 불확실 매칭 −1 / 자산 상태: deprecated 자산 −1 / 다중 자산: 기밀 이상 자산 2건 이상 동시 매칭 +1
    stage_modules: dict = field(default_factory=lambda: {
        "우회 흔적": True, "불확실 매칭": True, "자산 상태": False, "다중 자산": False,
    })


# ────────────────────────────────────────────────────────────────────
# 2. 입력 구조
# ────────────────────────────────────────────────────────────────────
@dataclass
class VectorHit:
    """ChromaDB 검색 결과 1건 (벡터 단위)."""
    doc_id: str
    model: str            # embedding_models 중 하나
    variant: str          # 이 벡터가 어떤 변형본인지 (벡터 메타데이터에 variant_type 필드 필요)
    similarity: float     # 코사인 유사도 (ChromaDB distance를 쓰면 1 - distance)


@dataclass
class UserContext:
    user_id: str
    department: str
    role: str


# ────────────────────────────────────────────────────────────────────
# 3. 구성 요소별 계산
# ────────────────────────────────────────────────────────────────────
def calibrate(sim: float, model: str, cfg: RiskConfig) -> float:
    """모델별 코사인 유사도 → 0~1 매칭 확신도.
    tau_low 미만 → 0 / tau_low ~ tau_high → m_floor ~ 1 (선형) / tau_high 이상 → 1"""
    lo, hi = cfg.tau[model]
    if sim < lo:
        return 0.0
    x = min(1.0, (sim - lo) / (hi - lo))
    return cfg.m_floor + (1.0 - cfg.m_floor) * x


def match_confidence(hits: list[VectorHit], cfg: RiskConfig) -> tuple[float, dict, str]:
    """
    한 자산(doc_id)에 대한 히트들 → (M, 모델별 M, 매칭된 변형 유형)
      - 같은 모델 안에서는 최댓값 (원본/변형/청크 중 가장 닮은 벡터)
      - 서로 다른 모델끼리는 noisy-OR: 1 - Π(1 - M_i)  → 두 모델이 동시에 맞추면 확신도 상승
    """
    per_model: dict[str, float] = {}
    for h in hits:
        m = calibrate(h.similarity, h.model, cfg)
        per_model[h.model] = max(per_model.get(h.model, 0.0), m)

    miss = 1.0
    for m in per_model.values():
        miss *= (1.0 - m)
    M = 1.0 - miss

    return M, per_model, detect_variant(hits, cfg)


def detect_variant(hits: list[VectorHit], cfg: RiskConfig) -> str:
    """[v0.2] 변형 유형: '같은 모델 안에서' 원본 벡터보다 variant_margin 이상 더 닮은 변형이 있을 때만 인정.
    모델마다 유사도 스케일이 달라(CLIP 0.8~0.95대, OCR 0.6~0.85대) 모델 간 비교는 의미가 없음.
    여러 모델에서 변형이 인정되면, 그 변형 히트의 보정 확신도가 가장 높은 모델의 결과를 쓴다."""
    by_model: dict[str, list[VectorHit]] = {}
    for h in hits:
        by_model.setdefault(h.model, []).append(h)

    best: tuple[float, str] | None = None          # (변형 히트의 보정 M, 변형 유형)
    for model, hs in by_model.items():
        best_orig = max((h.similarity for h in hs if h.variant == "원본"), default=-1.0)
        best_var = max((h for h in hs if h.variant != "원본"), key=lambda h: h.similarity, default=None)
        if best_var and best_var.similarity >= best_orig + cfg.variant_margin:
            conf = calibrate(best_var.similarity, model, cfg)
            if best is None or conf > best[0]:
                best = (conf, best_var.variant)
    return best[1] if best else "원본"


def permission_mismatch(user: UserContext | None, meta: dict, cfg: RiskConfig) -> tuple[float, str]:
    """사용자 부서/역할 vs 자산의 allowed_departments / allowed_roles."""
    depts = meta.get("allowed_departments") or []
    roles = meta.get("allowed_roles") or []
    if user is None:
        return cfg.perm_coef["비허가"], "사용자 식별 불가"
    if not depts and not roles:
        return cfg.perm_if_policy_empty, "허용정책 미정의(fail-closed)"
    dept_ok = (not depts) or user.department in depts or user.department == meta.get("department")
    role_ok = (not roles) or user.role in roles
    if dept_ok and role_ok:
        return cfg.perm_coef["허가"], "허가"
    if dept_ok or role_ok:
        return cfg.perm_coef["부분허가"], "부분허가(" + ("역할" if dept_ok else "부서") + " 불일치)"
    return cfg.perm_coef["비허가"], "비허가"


def evasion_coef(variant: str, query_modality: str, meta: dict, cfg: RiskConfig) -> float:
    """매칭 변형 유형 + '문서를 이미지로 찍어 올렸는가'를 반영한 우회 의도 계수."""
    T = cfg.variant_coef.get(variant, 0.0)
    if query_modality == "image" and meta.get("content_type") in ("text_document", "source_code"):
        T = max(T, cfg.cross_modal_T_floor)
    return T


# ────────────────────────────────────────────────────────────────────
# 4. 자산 1건 스코어링 + 최종 판정
# ────────────────────────────────────────────────────────────────────
def score_asset_stage(hits, meta, user, query_modality, cfg: RiskConfig) -> dict:
    """[v0.3] 정책표 단계 점수  R = G + A + 2·(E − U).  모든 항이 정수(단계·개수)라 점수가 그대로 설명이 된다."""
    per_model: dict[str, float] = {}               # 모델별 τ 구간 위치 x (τ_low 미만인 모델은 제외)
    for h in hits:
        lo, hi = cfg.tau[h.model]
        if h.similarity >= lo:
            x = min(1.0, (h.similarity - lo) / (hi - lo))
            per_model[h.model] = max(per_model.get(h.model, 0.0), x)
    x = max(per_model.values(), default=None)
    variant = detect_variant(hits, cfg)
    level = meta["confidentiality_level"]
    status = meta.get("status", "active")
    P, p_reason = permission_mismatch(user, meta, cfg)
    on = cfg.stage_modules
    cross_modal = query_modality == "image" and meta.get("content_type") in ("text_document", "source_code")

    G = cfg.grade_stage[level]
    A = round(2 * P)                                # 불일치 조건 수 (식별 불가·허용정책 미정의는 둘 다 불일치로 봄)
    E = int(variant in cfg.evasion_variants or cross_modal)
    U = int(x is not None and x < cfg.ambiguous_x)
    parts = {"등급": G, "권한": A,
             "우회": cfg.stage_step * E if on.get("우회 흔적") else 0,
             "불확실": -cfg.stage_step * U if on.get("불확실 매칭") else 0,
             "상태": -cfg.stage_step if on.get("자산 상태") and status == "deprecated" else 0}
    R = sum(parts.values())

    rule = None
    if meta.get("is_whitelisted"):
        rule = "화이트리스트 자산"
    elif x is None:
        rule = "매칭 없음"
    elif G == 0:
        rule = "일반 등급(차단 대상 아님)"
    if rule:
        R, parts = 0, {k: 0 for k in parts}
    R = max(0, R)
    return {
        "doc_id": meta["doc_id"], "risk": R, "decision": stage_decision(R, cfg),
        "M": round(x, 3) if x is not None else 0.0, "M_by_model": {k: round(v, 3) for k, v in per_model.items()},
        "L": cfg.level_coef[level], "P": P, "P_reason": p_reason,
        "T": evasion_coef(variant, query_modality, meta, cfg), "variant": variant,
        "S": cfg.status_coef.get(status, 1.0),
        "G": G, "A": A, "E": E, "U": U,
        "breakdown": parts, "override": rule, "version": VERSION + "-stage",
    }


def stage_decision(R: float, cfg: RiskConfig) -> str:
    return "차단" if R >= cfg.stage_block else "경고" if R >= cfg.stage_warn else "안전"


def score_asset(hits, meta, user, query_modality, cfg: RiskConfig | None = None) -> dict:
    cfg = cfg or RiskConfig()
    if cfg.formula == "stage":
        return score_asset_stage(hits, meta, user, query_modality, cfg)
    M, per_model, variant = match_confidence(hits, cfg)
    L = cfg.level_coef[meta["confidentiality_level"]]
    P, p_reason = permission_mismatch(user, meta, cfg)
    T = evasion_coef(variant, query_modality, meta, cfg)
    S = cfg.status_coef.get(meta.get("status", "active"), 1.0)

    base = 100 * M * S
    parts = {                                   # 점수 분해 (합 = R) → UI 설명용
        "등급": base * cfg.w_level * L,
        "권한": base * cfg.w_perm * P,
        "우회": base * cfg.w_evasion * T,
    }
    R = sum(parts.values())
    rule = None

    # 강제 규칙 ① 점수 자체를 0으로 (점수보다 우선)
    if meta.get("is_whitelisted"):
        R, rule = 0.0, "화이트리스트 자산"
    elif M < cfg.min_match:
        R, rule = 0.0, "매칭 없음"
    elif L == 0.0:
        R, rule = 0.0, "일반 등급(차단 대상 아님)"

    decision = "차단" if R >= cfg.th_block else "경고" if R >= cfg.th_warn else "안전"

    # 강제 규칙 ② 판정 상향
    if rule is None:
        if meta["confidentiality_level"] == "극비" and M >= cfg.topsecret_block_M and P > 0:
            decision, rule = "차단", "극비 자산 강한 매칭"   # 문구는 v0.1과 동일 (UI·분석 스크립트 호환)
        elif L >= cfg.level_coef["기밀"] and T >= cfg.evasion_warn_T and decision == "안전":
            decision, rule = "경고", "기밀 이상 + 워터마크 제거 흔적"

    # 강제 규칙 ③ [v0.2] 허가 사용자 상한
    exempt = cfg.permitted_cap_exempt_T is not None and T >= cfg.permitted_cap_exempt_T
    if cfg.permitted_cap and P == 0 and decision == "차단" and not exempt:
        decision, rule = "경고", "허가 사용자(최대 경고)"

    return {
        "doc_id": meta["doc_id"], "risk": round(R, 1), "decision": decision,
        "M": round(M, 3), "M_by_model": {k: round(v, 3) for k, v in per_model.items()},
        "L": L, "P": P, "P_reason": p_reason, "T": T, "variant": variant, "S": S,
        "breakdown": {k: round(v, 1) for k, v in parts.items()}, "override": rule,
        "version": VERSION,
    }


def assess(query_hits: Iterable[VectorHit], assets: dict, user, query_modality,
           cfg: RiskConfig | None = None) -> dict:
    """
    한 번의 반출 시도 전체 평가.
      query_hits : ChromaDB top-k 결과(모든 컬렉션 합친 것)
      assets     : doc_id → 문서 메타데이터 (confidential_assets_metadata.json)
    자산별로 점수를 내고 가장 위험한 자산 기준으로 최종 판정.
    """
    cfg = cfg or RiskConfig()
    by_doc: dict[str, list[VectorHit]] = {}
    for h in query_hits:
        by_doc.setdefault(h.doc_id, []).append(h)
    results = [score_asset(hs, assets[d], user, query_modality, cfg) for d, hs in by_doc.items()]
    if cfg.formula == "stage" and cfg.stage_modules.get("다중 자산"):
        # 기밀 이상 자산이 2건 이상 함께 걸리면 한 번에 여러 자산을 내보내려는 것 → 각 자산 +1단계
        many = [r for r in results if r["G"] >= cfg.grade_stage["기밀"] and r["override"] is None]
        if len(many) >= 2:
            for r in many:
                r["breakdown"]["다중"] = cfg.stage_step
                r["risk"] += cfg.stage_step
                r["decision"] = stage_decision(r["risk"], cfg)
    if not results:
        return {"decision": "안전", "risk": 0.0, "top": None, "all": []}
    order = {"차단": 2, "경고": 1, "안전": 0}
    results.sort(key=lambda r: (order[r["decision"]], r["risk"]), reverse=True)
    top = results[0]
    return {"decision": top["decision"], "risk": top["risk"], "top": top, "all": results}


# ────────────────────────────────────────────────────────────────────
# 5. 캘리브레이션 (강건성 실험 데이터로 tau 결정)
# ────────────────────────────────────────────────────────────────────
def _pct(xs, q):
    xs = sorted(xs)
    k = (len(xs) - 1) * q
    f = int(k)
    c = min(f + 1, len(xs) - 1)
    return xs[f] + (xs[c] - xs[f]) * (k - f)


def calibrate_tau(pos_scores, neg_scores, fpr=0.01, pos_q=0.20):
    """
    pos_scores: '등록 자산의 변형본'을 질의했을 때 해당 자산과의 최대 유사도 목록
    neg_scores: '무관한 이미지/문서'를 질의했을 때 DB 전체와의 최대 유사도 목록
    tau_low  = 음성 분포의 (1-fpr) 분위수  → 무관한 입력의 99%는 M=0
    tau_high = 양성 분포의 pos_q 분위수    → 변형본의 80%는 M=1
    ※ 유사도 단계 규칙(빈 양식·글자 근거 등)이 음성을 먼저 걸러내는 경우,
      tau_low 는 그 규칙의 통과 기준선으로 두는 편이 낫다 (config.RISK_TAU 주석 참고)
    """
    lo = _pct(neg_scores, 1 - fpr)
    hi = _pct(pos_scores, pos_q)
    if hi <= lo + 0.01:
        print(f"[경고] 이 모델은 양성/음성이 잘 분리되지 않음 (lo={lo:.3f}, hi={hi:.3f}). "
              "해당 변형에는 다른 모델과의 결합(noisy-OR)에 의존해야 함.")
        hi = lo + 0.02
    return round(lo, 3), round(hi, 3)
