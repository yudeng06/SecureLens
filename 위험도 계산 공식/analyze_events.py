"""
analyze_events.py — 반출 시나리오 240건 불일치 원인 분석 + 리스크 공식 수정안 시뮬레이션

사용법:
    python analyze_events.py baseline/results_events.csv

필요 컬럼: event_id, label, matched_asset, confidentiality_level, permission, variant_type,
          difficulty, desired, similarity_decision, risk_decision, R, M, L, P, T, override

※ 시뮬레이션은 CSV에 저장된 M·L·P·T 로 공식을 다시 계산한다 (S = 1.0 가정).
   기준선이 실제 결과(71.7%)와 같게 재현되는지 먼저 확인할 것.
   M 바닥값은 결합된 M 에 선형으로 적용한 근사치다. 정확한 값은 risk_scorer.calibrate 수정 후 재측정 필요.
"""
import sys

import pandas as pd

ORDER = {"안전": 0, "경고": 1, "차단": 2}
COLS = ["event_id", "matched_asset", "confidentiality_level", "permission", "variant_type",
        "difficulty", "desired", "similarity_decision", "risk_decision", "R", "M", "T", "override"]


# ────────────────────────────────────────────────
# 1. 불일치 원인 분류
# ────────────────────────────────────────────────
def cause(r) -> str:
    if r["similarity_decision"] == "안전" and pd.isna(r["M"]):
        return "① 탐지 단계 미탐 (유사도부터 안전)"
    if r["label"] == 0:
        return "⑥ 무관 파일 오탐"
    if r["permission"] == "허가" and r["confidentiality_level"] == "극비" and r["risk_decision"] == "차단":
        return "② 극비×허가 차단 (R=50 포화 + 강제규칙)"
    if r["desired"] == "경고" and r["risk_decision"] == "차단" and r["difficulty"] == "hard":
        return "③ hard 변형인데 강한 매칭 (정책표 하향 미반영)"
    if ORDER[r["risk_decision"]] < ORDER[r["desired"]] and r["M"] < 0.6:
        return "④ 낮은 M 으로 과소판정"
    return "⑤ 경계값 / T 관련"


# ────────────────────────────────────────────────
# 2. 수정안 재계산
# ────────────────────────────────────────────────
def rescore(r, cap: bool = False, floor: float | None = None) -> str:
    """cap: 허가 사용자(P=0)는 최대 경고 + 극비 강제차단은 P>0 일 때만
       floor: 유사도 단계를 통과한 매칭의 M 바닥값"""
    if pd.isna(r["M"]) or r["similarity_decision"] == "안전":
        return r["risk_decision"]
    M = r["M"] if floor is None else floor + (1 - floor) * r["M"]
    L, P, T = r["L"], r["P"], r["T"]
    if M < 0.05 or L == 0:
        return "안전"
    R = 100 * M * (0.5 * L + 0.25 * P + 0.25 * T)
    d = "차단" if R >= 50 else "경고" if R >= 30 else "안전"
    if L == 1.0 and M >= 0.8 and (P > 0 or not cap):
        d = "차단"
    elif L >= 0.7 and T >= 1.0 and d == "안전":
        d = "경고"
    if cap and P == 0 and d == "차단":
        d = "경고"
    return d


def summary(df, pred) -> str:
    neg = df["label"] == 0
    return (f"일치 {(pred == df['desired']).mean():.1%} | "
            f"무관 파일 오탐 {(pred[neg] != '안전').mean():.1%} | "
            f"차단 대상 통과 {((df['desired'] == '차단') & (pred == '안전')).mean():.1%}")


def main(path: str):
    df = pd.read_csv(path, encoding="utf-8-sig")
    print(f"전체 {len(df)}건")
    print(f"  유사도만   : {(df['similarity_decision'] == df['desired']).mean():.1%}")
    print(f"  리스크 공식: {(df['risk_decision'] == df['desired']).mean():.1%}")

    mm = df[df["desired"] != df["risk_decision"]].copy()
    mm["cause"] = mm.apply(cause, axis=1)
    print(f"\n[불일치 {len(mm)}건 원인별]")
    print(mm["cause"].value_counts().sort_index().to_string())

    print("\n[기존 집계와의 대응]")
    print(f"  강제규칙(극비 강한 매칭) 발동 불일치: {(mm['override'] == '극비 자산 강한 매칭').sum()}건")
    print(f"  경고→안전 전체: {((mm['desired'] == '경고') & (mm['risk_decision'] == '안전')).sum()}건 "
          f"(그중 유사도 단계 미탐 {((mm['desired'] == '경고') & (mm['risk_decision'] == '안전') & mm['M'].isna()).sum()}건)")

    both_ok = df["similarity_decision"] == df["desired"]
    risk_ok = df["risk_decision"] == df["desired"]
    print(f"\n유사도는 틀렸는데 리스크가 맞춘 건: {(~both_ok & risk_ok).sum()}건 / "
          f"유사도는 맞았는데 리스크가 틀린 건: {(both_ok & ~risk_ok).sum()}건")

    img = df["file"].str.lower().str.endswith((".png", ".jpg", ".jpeg")) & df["variant_type"].isin(["캡처재촬영", "워터마크제거"])
    print(f"이미지 캡처재촬영·워터마크제거 {img.sum()}건 중 T>0: {(df.loc[img, 'T'] > 0).sum()}건")

    print("\n[수정안 시뮬레이션 (S=1 가정)]")
    variants = [
        ("현재 (재계산)", {}),
        ("허가 사용자 최대 경고", {"cap": True}),
        ("M 바닥값 0.55", {"floor": 0.55}),
        ("두 가지 모두 (0.50)", {"cap": True, "floor": 0.50}),
        ("두 가지 모두 (0.55)", {"cap": True, "floor": 0.55}),
        ("두 가지 모두 (0.60)", {"cap": True, "floor": 0.60}),
    ]
    for name, kw in variants:
        pred = df.apply(lambda r: rescore(r, **kw), axis=1)
        print(f"  {name:<22} {summary(df, pred)}")

    print("\n[원인별 상세]")
    for c in sorted(mm["cause"].unique()):
        print(f"\n{c}")
        print(mm[mm["cause"] == c][COLS].to_string(index=False))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "baseline/results_events.csv")
