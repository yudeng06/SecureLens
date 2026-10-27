"""11단계: 리스크 공식 연결 테스트 (6주차)
실행: python tests/step11_risk.py
- 모델 없이 '가상의 탐지 결과'를 risk_engine 에 넣어 리스크 공식(기본: 정책표 단계 점수 R = G + A + 2·(E − U))이 정책대로 나오는지 확인
- 자산 메타데이터: dataset_hanbit/policy/confidential_assets_metadata.json, 사용자: policy/users.csv
"""
import _path  # noqa: F401

import config
from backend import risk_engine

assert config.RISK_SCORER_PATH.exists(), f"리스크 공식 파일 없음: {config.RISK_SCORER_PATH}"
users = risk_engine.users()
meta = risk_engine._asset_meta()


def pick_user(asset_id: str, allowed: bool) -> str:
    """자산의 허용 부서·역할에 맞는(또는 안 맞는) 사용자 1명."""
    m = meta[asset_id]
    for uid, u in users.items():
        ok = (u["department"] in m["allowed_departments"] or u["department"] == m["department"]) \
            and u["role"] in m["allowed_roles"]
        bad = u["department"] not in m["allowed_departments"] and u["department"] != m["department"] \
            and u["role"] not in m["allowed_roles"]
        if (allowed and ok) or (not allowed and bad):
            return uid
    raise LookupError(asset_id)


def image_result(doc_id: str, final: float, ocr: float | None = 0.8, decision: str = "BLOCK") -> dict:
    return {"candidates": [{"document_id": doc_id, "metadata": {"security_level": "1급 기밀"}, "clip_similarity": final,
                            "ocr_similarity": ocr, "final_similarity": final, "decision": decision}]}


def file_result(doc_id: str, score: float, ftype: str = "document", decision: str = "BLOCK") -> dict:
    return {"decision": decision, "semantic": None, "matched_metadata": {"file_type": ftype},
            "candidates": [{"document_id": doc_id, "metadata": {"file_type": ftype}, "doc_similarity": score}]}


top_secret = next(k for k, m in meta.items() if m["confidentiality_level"] == "극비" and m["allowed_roles"])
secret = next(k for k, m in meta.items() if m["confidentiality_level"] == "기밀" and m["allowed_roles"]
              and m["content_type"] == "text_document")
cases = [
    # (설명, 결과, 사용자, 기대 판정)
    ("극비 문서 화면캡처, 비허가 사용자", risk_engine.assess_image(image_result(top_secret, 0.95), pick_user(top_secret, False)), "BLOCK"),
    # v0.3 정책표 단계 점수: 극비 허가(G3 + A0) + 문서를 이미지로 올림(우회 +2) = 5 → 차단
    #   (팀 정답표 build.desired_decision 과 같음. v0.2 는 '허가자 최대 경고' 규칙으로 경고)
    ("극비 문서 화면캡처, 허가 사용자 (우회 흔적 +1단계)", risk_engine.assess_image(image_result(top_secret, 0.95), pick_user(top_secret, True)), "BLOCK"),
    ("기밀 문서 파일 그대로, 비허가", risk_engine.assess_file(file_result(secret, 0.97), pick_user(secret, False)), "BLOCK"),
    ("기밀 문서 파일 그대로, 허가", risk_engine.assess_file(file_result(secret, 0.97), pick_user(secret, True)), "WARNING"),
    ("기밀 문서 애매한 매칭(0.70), 허가", risk_engine.assess_file(file_result(secret, 0.70), pick_user(secret, True)), "ALLOW"),
    ("유사도 규칙이 ALLOW 한 후보 (빈 양식 등)", risk_engine.assess_image(image_result(top_secret, 0.95, decision="ALLOW"), None), "ALLOW"),
    ("매칭 없음", risk_engine.assess_image({"candidates": []}, None), "ALLOW"),
]
fail = 0
for name, r, want in cases:
    top = r["top"] or {}
    ok = r["decision"] == want
    fail += not ok
    print(f"{'✅' if ok else '❌'} {name}: R={r['risk']} → {r['decision']} (기대 {want})"
          f"  M={top.get('M')} L={top.get('L')} P={top.get('P')}[{top.get('P_reason')}] T={top.get('T')}"
          f"  분해={top.get('breakdown')} 규칙={top.get('override')}")
print(f"\n{len(cases) - fail}/{len(cases)} 통과")
raise SystemExit(1 if fail else 0)
