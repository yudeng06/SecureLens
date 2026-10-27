"""
step11_risk_v02.py — risk_scorer v0.2 변경점 회귀 테스트 (모델·DB 없이 실행)

실행 (SecureLens_setup 폴더에서):
    python tests/step11_risk_v02.py
다른 위치의 risk_scorer.py 를 시험하려면:
    python tests/step11_risk_v02.py "../위험도 계산 공식/risk_scorer.py"

τ 는 config.RISK_TAU (2026-10-06 calib 값)를 그대로 옮겨 씀 → config 를 import 하지 않아도 돌아가도록.
기존 step11_risk.py (7개 시나리오)는 그대로 두고, 이 파일은 v0.2 에서 바뀐 동작만 확인한다.
"""
import importlib.util
import sys
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "위험도 계산 공식" / "risk_scorer.py"
path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PATH
spec = importlib.util.spec_from_file_location("risk_scorer", path)
rs = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = rs
spec.loader.exec_module(rs)

RISK_TAU = {
    "image-final": (0.70, 0.814),
    "CLIP-only": (0.78, 0.95),
    "text-embed": (0.65, 0.829),
    "code-embed": (0.65, 0.939),
    "semantic-embed": (0.955, 0.976),
}


def cfg(**kw):
    kw.setdefault("formula", "v0.2")      # v0.3 부터 기본값은 정책표 단계 점수 → 이 파일은 v0.2 동작을 고정해서 확인
    c = rs.RiskConfig(**kw)
    c.tau = {**c.tau, **RISK_TAU}
    return c


def sim_for(model, M, c):
    """원하는 M 이 나오도록 유사도 역산 (m_floor 반영)."""
    lo, hi = c.tau[model]
    f = getattr(c, "m_floor", 0.0)
    x = (M - f) / (1 - f)
    return lo + x * (hi - lo)


def meta(level, doc_id="T-01", content="image", **kw):
    m = {"doc_id": doc_id, "confidentiality_level": level, "content_type": content,
         "department": "물류팀", "allowed_departments": ["물류팀"], "allowed_roles": ["팀장", "팀원"],
         "status": "active", "is_whitelisted": False}
    m.update(kw)
    return m


ALLOWED = rs.UserContext("U1", "물류팀", "팀원")       # 허가
PARTIAL = rs.UserContext("U2", "물류팀", "인턴")       # 부분허가 (역할 불일치)
DENIED = rs.UserContext("U3", "마케팅팀", "인턴")      # 비허가

C = cfg()
cases = []


def case(name, got, expect, note=""):
    cases.append((name, got, expect, note))


def hit(model, sim, variant="원본", doc="T-01"):
    return rs.VectorHit(doc, model, variant, sim)


# ── 1. 극비 × 허가 → 경고 (v0.1: 차단) ──────────────────────────
r = rs.score_asset([hit("image-final", sim_for("image-final", 0.85, C))], meta("극비"), ALLOWED, "image", C)
case("극비 허가 M=0.85 → 경고", r["decision"], "경고", f"M={r['M']} R={r['risk']} 규칙={r['override']}")

r = rs.score_asset([hit("image-final", 0.95)], meta("극비"), ALLOWED, "image", C)
case("극비 허가 M=1.0 → 경고 (R=50 포화)", r["decision"], "경고", f"M={r['M']} R={r['risk']} 규칙={r['override']}")

# ── 2. 극비 × 비허가 강제차단은 유지 ──────────────────────────
r = rs.score_asset([hit("image-final", sim_for("image-final", 0.85, C))], meta("극비"), DENIED, "image", C)
case("극비 비허가 M=0.85 → 차단 (강제규칙 유지)", r["decision"], "차단", f"R={r['risk']} 규칙={r['override']}")

r = rs.score_asset([hit("image-final", sim_for("image-final", 0.85, C))], meta("극비"), PARTIAL, "image", C)
case("극비 부분허가 M=0.85 → 차단", r["decision"], "차단", f"R={r['risk']} 규칙={r['override']}")

# ── 3. 허가 상한 예외 옵션 (팀 결정용) ──────────────────────────
r = rs.score_asset([hit("image-final", 0.95, "워터마크제거")], meta("극비"), ALLOWED, "image",
                   cfg(permitted_cap_exempt_T=1.0))
case("[옵션] 극비 허가 + 워터마크제거, 예외 T≥1.0 → 차단", r["decision"], "차단", f"T={r['T']} R={r['risk']}")

r = rs.score_asset([hit("image-final", 0.95, "워터마크제거")], meta("극비"), ALLOWED, "image", C)
case("[기본] 극비 허가 + 워터마크제거 → 경고", r["decision"], "경고", f"T={r['T']} R={r['risk']}")

# ── 4. hard 변형(애매한 매칭) → 한 단계만 하향 (v0.1: 안전) ─────────
# 의역본: 문서 유사도는 기준 미달, 의미 유사도(e5)만 0.96 → v0.1 M≈0.24
hard = [hit("semantic-embed", 0.96)]
r = rs.score_asset(hard, meta("기밀", content="text_document"), DENIED, "text", C)
case("hard 의역 기밀 비허가 → 경고 (강한 매칭이면 차단)", r["decision"], "경고", f"M={r['M']} R={r['risk']}")

r = rs.score_asset(hard, meta("극비", content="text_document"), DENIED, "text", C)
case("hard 의역 극비 비허가 → 경고 (강한 매칭이면 차단)", r["decision"], "경고", f"M={r['M']} R={r['risk']}")

r = rs.score_asset(hard, meta("대외비", content="text_document"), DENIED, "text", C)
case("hard 의역 대외비 비허가 → 안전 (강한 매칭이면 경고)", r["decision"], "안전", f"M={r['M']} R={r['risk']}")

r = rs.score_asset([hit("text-embed", 0.95)], meta("기밀", content="text_document"), DENIED, "text", C)
case("강한 매칭 기밀 비허가 → 차단 (변화 없음)", r["decision"], "차단", f"M={r['M']} R={r['risk']}")

# ── 5. 바닥값은 τ_low 이상에만 적용 ──────────────────────────
r = rs.score_asset([hit("image-final", 0.69)], meta("극비"), DENIED, "image", C)
case("τ_low 미만(0.69 < 0.70) → M=0, 안전", r["decision"], "안전", f"M={r['M']} 규칙={r['override']}")
case("τ_low 정확히 → M = m_floor",
     round(rs.calibrate(0.70, "image-final", C), 3), getattr(C, "m_floor", 0.0))
case("m_floor=0 이면 v0.1 과 같은 선형 보정",
     round(rs.calibrate(0.757, "image-final", cfg(m_floor=0.0)), 3), 0.5)

# ── 6. 변형 판정: 같은 모델 안에서만 비교 (v0.1: 모델 간 비교) ───────
# v0.1 은 모든 모델의 원본 최댓값(CLIP 0.92)과 변형 최댓값(OCR 0.75)을 비교해 '원본'으로 판정 → 워터마크 제거를 놓침
mixed = [hit("CLIP-vision", 0.92, "원본"), hit("OCR-text-embed", 0.60, "원본"),
         hit("OCR-text-embed", 0.75, "워터마크제거")]
_, _, v = rs.match_confidence(mixed, C)
case("CLIP 원본 0.92 + OCR 원본 0.60 / 워터마크제거 0.75 → 워터마크제거 (v0.1: 원본으로 놓침)", v, "워터마크제거")

same = [hit("CLIP-vision", 0.85, "원본"), hit("CLIP-vision", 0.90, "회전")]
_, _, v = rs.match_confidence(same, C)
case("CLIP 원본 0.85 vs CLIP 회전 0.90 → 회전", v, "회전")

near = [hit("CLIP-vision", 0.89, "원본"), hit("CLIP-vision", 0.90, "회전")]
_, _, v = rs.match_confidence(near, C)
case("CLIP 원본 0.89 vs 회전 0.90 (margin 0.02 미만) → 원본", v, "원본")

two = [hit("CLIP-vision", 0.85, "원본"), hit("CLIP-vision", 0.94, "캡처재촬영"),
       hit("OCR-text-embed", 0.62, "원본"), hit("OCR-text-embed", 0.70, "크롭")]
_, _, v = rs.match_confidence(two, C)
case("두 모델에서 변형 인정 → 확신도 높은 쪽(CLIP 캡처재촬영)", v, "캡처재촬영")

# ── 7. 기존 동작 유지 확인 ──────────────────────────────────
r = rs.score_asset([hit("image-final", 0.95)], meta("기밀", allowed_departments=[], allowed_roles=[]),
                   ALLOWED, "image", C)
case("허용정책 미정의 → fail-closed(P=1) → 차단", (r["P"], r["decision"]), (1.0, "차단"), r["P_reason"])

r = rs.score_asset([hit("image-final", 0.95)], meta("기밀"), None, "image", C)
case("사용자 식별 불가 → P=1", r["P"], 1.0, r["P_reason"])

r = rs.score_asset([hit("image-final", 0.95)], meta("일반"), DENIED, "image", C)
case("일반 등급 → 안전", r["decision"], "안전", r["override"])

r = rs.score_asset([hit("image-final", 0.95)], meta("극비", is_whitelisted=True), DENIED, "image", C)
case("화이트리스트 → 안전", r["decision"], "안전", r["override"])

r = rs.score_asset([hit("image-final", 0.95)], meta("기밀", content="text_document"), ALLOWED, "image", C)
case("문서 자산을 이미지로 업로드 → T=0.6", r["T"], 0.6)

# ── 8. 기본 인자 cfg=None ──────────────────────────────────
r = rs.score_asset([hit("CLIP-vision", 0.95)], meta("기밀"), DENIED, "image")
case("cfg 생략해도 동작 (매번 새 RiskConfig)", r["decision"], "차단", f"version={r.get('version', '0.1')}")
r = rs.assess([], {}, DENIED, "image")
case("히트 없음 → 안전", r["decision"], "안전")

# ── 결과 출력 ──────────────────────────────────────────────
print(f"risk_scorer: {path}  (version {getattr(rs, 'VERSION', '0.1')})\n")
passed = 0
for name, got, expect, note in cases:
    ok = got == expect
    passed += ok
    mark = "✅" if ok else "❌"
    line = f"{mark} {name}"
    if not ok:
        line += f"   기대={expect!r} 실제={got!r}"
    if note:
        line += f"   ({note})"
    print(line)
print(f"\n{passed}/{len(cases)} 통과")
sys.exit(0 if passed == len(cases) else 1)
