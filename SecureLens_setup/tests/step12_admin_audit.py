"""12단계: 7주차 기능 테스트 — 감사 로그 · 관리자 정책 설정 · 회사명 불일치 규칙
실행: python tests/step12_admin_audit.py
- 모델·DB 없이 실행 (가상의 탐지 결과 사용). 감사 로그·정책 파일은 임시 폴더에 만든다 (runtime/ 은 건드리지 않음)
"""
import _path  # noqa: F401

import json
import tempfile
from pathlib import Path

import config

_tmp = Path(tempfile.mkdtemp(prefix="securelens_step12_"))
config.AUDIT_LOG_PATH = _tmp / "audit_log.jsonl"
config.POLICY_SETTINGS_PATH = _tmp / "policy_settings.json"

from backend import audit_log, policy_settings, risk_engine  # noqa: E402
from backend.pipeline import _company_mismatch  # noqa: E402

results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(f"{'✅' if ok else '❌'} {name}" + (f"   ({detail})" if detail else ""))


# ── 1. 회사명 불일치 규칙 ──────────────────────────
SEAL = "주식회사한빛테크대표이사인법인인감가상견본"           # AP-05 등록 OCR
check("타사 인감 (OCR 이 첫 글자 놓침) → 불일치", _company_mismatch("식회사론전자대표이사인법인인감가상견본", SEAL))
check("타사 인감 (온전히 읽힘) → 불일치", _company_mismatch("주식회사새론전자대표이사인법인인감이미지 ㆍ 가상견본", SEAL))
check("우리 인감 → 일치", not _company_mismatch("주식회사한빛테크대표이사인법인인감가상견본", SEAL))
check("우리 인감, OCR 일부 누락('빛테크') → 일치", not _company_mismatch("식회사빛테크대표이사인", SEAL))
check("메신저 캡처 안의 우리 인감 → 일치", not _company_mismatch("지난번말한자료이거야.보고지워줘주식회사한빛테크대표이사인", SEAL))
check("회사 표기가 안 읽힘 (모니터 촬영) → 규칙 적용 안 함", not _company_mismatch("법인인감이미지 ㆍ 가상견본", SEAL))
check("글자가 긴 일반 문서 자산 → 규칙 적용 안 함",
      not _company_mismatch("주식회사새론전자 대표이사", SEAL + "가" * config.SHORT_ASSET_MAX_CHARS))
check("자산에 우리 회사명이 없음 → 규칙 적용 안 함", not _company_mismatch("주식회사새론전자대표이사인", "대표이사인 직인"))

# ── 2. 관리자 정책 설정 ──────────────────────────
s = risk_engine.scorer()
base = s.RiskConfig()
check("설정 파일 없음 → risk_scorer 기본값", risk_engine.risk_config().th_block == base.th_block)
policy_settings.save({"th_block": 45.0, "unknown_key": 1})
cfg = risk_engine.risk_config()
check("차단 기준 45 저장 → 다음 판정부터 반영", cfg.th_block == 45.0, f"th_block={cfg.th_block}")
check("알 수 없는 항목은 저장하지 않음", "unknown_key" not in json.loads(config.POLICY_SETTINGS_PATH.read_text()))
check("τ 보정값은 설정과 무관하게 유지", cfg.tau["image-final"] == config.RISK_TAU["image-final"])
for bad, why in (({"w_level": 0.5, "w_perm": 0.5, "w_evasion": 0.5}, "가중치 합 ≠ 1"),
                 ({"th_warn": 60.0, "th_block": 50.0}, "경고 ≥ 차단")):
    try:
        policy_settings.save(bad)
        check(f"잘못된 설정 거부: {why}", False)
    except ValueError as e:
        check(f"잘못된 설정 거부: {why}", True, str(e))

# 같은 매칭이 설정에 따라 다른 판정: 기밀 비허가, τ_low 정확히 (x = 0 → 불확실 매칭)
#   정책표 단계 점수: R = G 2 + A 2 − 2 = 2 → 경고 / 가중합 v0.2: R = 100·0.55·(0.35+0.25) = 33 → 경고
meta = {"doc_id": "X", "confidentiality_level": "기밀", "content_type": "text_document", "department": "A",
        "allowed_departments": ["A"], "allowed_roles": ["팀원"], "status": "active", "is_whitelisted": False}
hit = [s.VectorHit("X", "text-embed", "원본", config.RISK_TAU["text-embed"][0])]
denied = s.UserContext("u", "B", "인턴")
policy_settings.reset()
r1 = s.score_asset(hit, meta, denied, "text", risk_engine.risk_config())
policy_settings.save({"stage_warn": 1.0, "stage_block": 2.0})
r2 = s.score_asset(hit, meta, denied, "text", risk_engine.risk_config())
check("관리자가 기준을 낮추면 같은 매칭이 경고 → 차단 (단계 점수)", (r1["decision"], r2["decision"]) == ("경고", "차단"),
      f"R={r1['risk']} {r1['decision']} → {r2['decision']}")
policy_settings.save({"stage_modules.불확실 매칭": False})
r3 = s.score_asset(hit, meta, denied, "text", risk_engine.risk_config())
check("불확실 매칭 모듈을 끄면 같은 매칭이 경고 → 차단", r3["decision"] == "차단", f"R={r3['risk']} {r3['breakdown']}")
policy_settings.save({"formula": "v0.2", "th_warn": 30.0, "th_block": 50.0})
r4 = s.score_asset(hit, meta, denied, "text", risk_engine.risk_config())
policy_settings.save({"formula": "v0.2", "th_warn": 20.0, "th_block": 30.0})
r5 = s.score_asset(hit, meta, denied, "text", risk_engine.risk_config())
check("가중합(v0.2)으로 바꿔도 동작: 기준을 낮추면 경고 → 차단", (r4["decision"], r5["decision"]) == ("경고", "차단"),
      f"R={r4['risk']} {r4['decision']} → {r5['decision']}")
try:
    policy_settings.save({"formula": "unknown"})
    check("잘못된 설정 거부: 알 수 없는 계산 방식", False)
except ValueError as e:
    check("잘못된 설정 거부: 알 수 없는 계산 방식", True, str(e))
policy_settings.reset()
check("초기화 → 기본값 복귀", risk_engine.risk_config().formula == base.formula == "stage")

# ── 3. 감사 로그 ──────────────────────────────
fake = {"decision": "BLOCK", "similarity_decision": "BLOCK", "final_similarity": 0.97,
        "score_method": "임베딩×0.3 + n-gram×0.7", "message": config.POLICY_MESSAGES["BLOCK"],
        "matched_metadata": {"document_id": "CM-01", "document_name": "임직원 인사 명부", "ocr_text": "기밀 원문"},
        "risk": {"risk": 75.0, "user": {"department": "영업1팀", "role": "팀원"},
                 "top": {"doc_id": "CM-01", "M": 1.0, "L": 1.0, "P": 1.0, "P_reason": "비허가", "T": 0.0,
                         "variant": "원본", "breakdown": {"등급": 50.0, "권한": 25.0, "우회": 0.0},
                         "override": "극비 자산 강한 매칭"}}}
e = audit_log.record(fake, "file", "HB2017002", "인사명부.xlsx", b"secret bytes", channel="외부메일")
raw = config.AUDIT_LOG_PATH.read_text(encoding="utf-8")
check("차단 1건 기록", len(audit_log.read()) == 1 and audit_log.read()[0]["decision"] == "BLOCK")
check("기밀 원문·파일 내용은 로그에 없음", "기밀 원문" not in raw and "secret bytes" not in raw)
check("파일은 SHA-256 해시로만 기록", e["sha256"] and len(e["sha256"]) == 64)
check("판정 근거(R 분해·강제 규칙) 기록", e["breakdown"]["권한"] == 25.0 and e["override"] == "극비 자산 강한 매칭")
check("차단 안내 문구 = 요구사항 문구 포함", "사내 핵심 기밀로 분류된 자료입니다" in e["message"])
audit_log.record({**fake, "decision": "ALLOW", "risk": None}, "image", None)
check("최신순 조회·판정 필터", audit_log.read()[0]["decision"] == "ALLOW" and len(audit_log.read(decision="BLOCK")) == 1)
check("미식별 사용자 기록", audit_log.read()[0]["user_id"] == "미식별")

print(f"\n{sum(results)}/{len(results)} 통과")
raise SystemExit(0 if all(results) else 1)
