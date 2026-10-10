"""
관리자 정책 설정 (7주차) — 리스크 공식(RiskConfig)의 가중치·임계값·규칙을 화면에서 바꾸는 기능

- `위험도 계산 공식/risk_scorer.py` 의 RiskConfig 기본값은 건드리지 않고, 바꾼 값만 runtime/policy_settings.json 에 저장
- risk_engine.risk_config() 가 매 판정마다 이 파일을 읽어 덮어쓴다 → 저장 즉시 다음 판정부터 반영 (서버 재시작 불필요)
- 파일을 지우면(초기화) risk_scorer.py 기본값으로 돌아간다
"""
from __future__ import annotations

import json

import config

# 관리자 화면에서 바꿀 수 있는 항목: RiskConfig 필드 이름 → (설명, 최소, 최대, 단계)
EDITABLE = {
    "th_warn": ("경고 기준 (R ≥)", 0.0, 100.0, 1.0),
    "th_block": ("차단 기준 (R ≥)", 0.0, 100.0, 1.0),
    "w_level": ("가중치 · 등급 L", 0.0, 1.0, 0.05),
    "w_perm": ("가중치 · 권한 P", 0.0, 1.0, 0.05),
    "w_evasion": ("가중치 · 우회 T", 0.0, 1.0, 0.05),
    "m_floor": ("M 바닥값 (τ_low 를 넘은 매칭의 최소 확신도)", 0.0, 1.0, 0.05),
    "topsecret_block_M": ("극비 강제 차단 M 기준 (권한 불일치일 때)", 0.0, 1.0, 0.05),
    "permitted_cap": ("허가 사용자는 최대 '경고'", None, None, None),
}


def load() -> dict:
    p = config.POLICY_SETTINGS_PATH
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return {k: v for k, v in data.items() if k in EDITABLE}


def save(values: dict) -> dict:
    """EDITABLE 에 있는 항목만 저장. 가중치 합은 1 이 되도록 확인."""
    clean = {k: v for k, v in values.items() if k in EDITABLE}
    w = [clean.get(k) for k in ("w_level", "w_perm", "w_evasion")]
    if all(x is not None for x in w) and abs(sum(w) - 1.0) > 1e-6:
        raise ValueError(f"가중치 합이 1 이어야 합니다 (현재 {sum(w):.2f})")
    if "th_warn" in clean and "th_block" in clean and clean["th_warn"] >= clean["th_block"]:
        raise ValueError("경고 기준은 차단 기준보다 작아야 합니다")
    config.POLICY_SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    config.POLICY_SETTINGS_PATH.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
    return clean


def reset() -> None:
    if config.POLICY_SETTINGS_PATH.exists():
        config.POLICY_SETTINGS_PATH.unlink()


def apply(cfg):
    """RiskConfig 객체에 저장된 관리자 설정을 덮어쓴다."""
    for k, v in load().items():
        if hasattr(cfg, k):
            setattr(cfg, k, v)
    return cfg
