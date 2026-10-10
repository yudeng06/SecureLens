"""
위험도 정책 프로필 (Risk Profile)
==================================
회사마다 '미탐(FN, 기밀인데 유출됨)'과 '오탐(FP, 기밀이 아닌데 차단됨)'의 가치가 다르다.
이 모듈은 회사가 정한 비용 비율(FN 1건 vs FP 1건)을 받아, calib 실측 데이터에서
기대 비용이 가장 작은 유사도 임계값을 자동으로 고르고, 그 값으로
  - 판정 임계값 (WARNING / BLOCK)
  - 리스크 공식의 M 보정 구간 τ = (τ_low, τ_high)
를 다시 계산한다. 결과는 config.py 가 import 시점에 덮어쓰므로
risk_policy(판정)와 risk_scorer(리스크 점수 R)에 동시에 반영된다.

임계값 선택 기준 (Bayes 결정 이론의 기대 비용 최소화)
    cost(t) = C_FN · π · FNR(t)  +  C_FP · (1 − π) · FPR(t)
    π  : 실제 환경에서 업로드 중 기밀 유출 시도의 비율(사전확률). 데이터셋 비율(양성 80%)이
         실제와 다르므로 데이터 건수 대신 '비율(rate)'에 π 를 곱해 쓴다.
    제약: max_fpr(오탐 상한), min_recall(탐지율 하한)을 걸 수 있다.
    → C_FN 이 클수록 임계값이 내려가고(FN 감소), C_FP 가 클수록 올라간다(FP 감소).
τ_high 는 기존 규칙 그대로 "τ_low 를 넘은 calib 양성 점수의 20백분위".

사용
    python risk_profile.py                    # 프리셋 전체 비교표
    python risk_profile.py --profile 보안우선  # 한 프로필 상세
    python risk_profile.py --fn-cost 10 --fp-cost 1 --prevalence 0.05
config.py 의 RISK_PROFILE 에 프리셋 이름이나 dict 를 넣으면 시스템 전체에 적용된다.
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass, asdict
from pathlib import Path

# ──────────────────────────────────────────────
# 1. 프로필 정의
# ──────────────────────────────────────────────
@dataclass
class RiskProfile:
    name: str
    fn_cost: float = 1.0          # 미탐 1건의 비용 (기밀 유출)
    fp_cost: float = 1.0          # 오탐 1건의 비용 (업무 방해)
    prevalence: float = 0.5       # 기밀 유출 시도의 사전확률 π (0.5 = 비율만으로 비교)
    max_fpr: float | None = None  # 오탐률 상한 (None = 제약 없음)
    min_recall: float | None = None  # 탐지율 하한 (None = 제약 없음)
    description: str = ""


PRESETS: dict[str, RiskProfile] = {
    "보안우선": RiskProfile("보안우선", fn_cost=5, fp_cost=1, min_recall=0.95,
                         description="유출 1건이 오탐 5건보다 치명적 (금융·방산·연구소)"),
    "균형": RiskProfile("균형", fn_cost=1, fp_cost=1,
                      description="두 오류를 같은 비중으로 (교차점·EER 부근)"),
    "업무우선": RiskProfile("업무우선", fn_cost=1, fp_cost=3, max_fpr=0.05,
                         description="오탐으로 인한 업무 중단을 최소화 (일반 사무 환경)"),
}

# 임계값 탐색 범위
GRID = [round(0.40 + i * 0.01, 2) for i in range(60)]   # 0.40 ~ 0.99
TAU_HIGH_PERCENTILE = 20                                   # 기존 규칙: 기준을 넘은 calib 양성의 20백분위
BLOCK_MARGIN = 0.05                                        # BLOCK 은 WARNING 보다 최소 이만큼 위


def resolve(profile) -> RiskProfile:
    """프리셋 이름 / dict / RiskProfile 모두 받아 RiskProfile 로 변환."""
    if isinstance(profile, RiskProfile):
        return profile
    if isinstance(profile, str):
        if profile not in PRESETS:
            raise ValueError(f"알 수 없는 프로필 '{profile}'. 프리셋: {list(PRESETS)}")
        return PRESETS[profile]
    if isinstance(profile, dict):
        base = asdict(PRESETS[profile["base"]]) if "base" in profile else {"name": "사용자정의"}
        base.update({k: v for k, v in profile.items() if k != "base"})
        base.setdefault("name", "사용자정의")
        return RiskProfile(**base)
    raise TypeError("profile 은 프리셋 이름(str), dict, RiskProfile 중 하나")


# ──────────────────────────────────────────────
# 2. 데이터 로드
# ──────────────────────────────────────────────
def load_scores(csv_path: Path, split: str | None = "calib", ext_filter=None):
    """results_*.csv → [(score, label)]. split=None 이면 전체."""
    rows = []
    with open(csv_path, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if split and r.get("split") != split:
                continue
            if ext_filter is not None and not ext_filter(r["file"]):
                continue
            rows.append((float(r["score"]), int(r["label"])))
    return rows


def rates(data, t: float):
    pos = [s for s, y in data if y == 1]
    neg = [s for s, y in data if y == 0]
    fnr = sum(s < t for s in pos) / len(pos) if pos else 0.0
    fpr = sum(s >= t for s in neg) / len(neg) if neg else 0.0
    return fpr, fnr


def percentile(vals, p):
    vals = sorted(vals)
    if not vals:
        return None
    k = (len(vals) - 1) * p / 100
    lo, hi = int(k), min(int(k) + 1, len(vals) - 1)
    return vals[lo] + (vals[hi] - vals[lo]) * (k - lo)


# ──────────────────────────────────────────────
# 3. 임계값 선택
# ──────────────────────────────────────────────
def choose_threshold(data, prof: RiskProfile):
    """기대 비용이 최소인 임계값. 제약을 만족하는 후보가 없으면 제약 위반이 가장 작은 값."""
    pi = prof.prevalence
    best, fallback = None, None
    for t in GRID:
        fpr, fnr = rates(data, t)
        cost = prof.fn_cost * pi * fnr + prof.fp_cost * (1 - pi) * fpr
        # 동률이면 비용이 큰 쪽 오류를 줄이는 방향(FN 우선이면 낮은 t)
        tie = fnr if prof.fn_cost >= prof.fp_cost else fpr
        cand = (cost, tie, t, fpr, fnr)
        violation = max(0.0, (fpr - prof.max_fpr) if prof.max_fpr is not None else 0.0) \
            + max(0.0, (prof.min_recall - (1 - fnr)) if prof.min_recall is not None else 0.0)
        if violation == 0.0:
            if best is None or cand[:2] < best[:2]:
                best = cand
        elif fallback is None or (violation, cand[:2]) < fallback[0]:
            fallback = ((violation, cand[:2]), cand)
    chosen = best or fallback[1]
    cost, _, t, fpr, fnr = chosen
    return {"threshold": t, "fpr": fpr, "fnr": fnr, "cost": cost,
            "constraint_met": best is not None}


def tau_high(data, t, cap=0.99):
    hi = percentile([s for s, y in data if y == 1 and s >= t], TAU_HIGH_PERCENTILE)
    if hi is None or hi <= t:
        hi = min(t + 0.10, cap)
    return round(hi, 3)


# ──────────────────────────────────────────────
# 4. 프로필 → 설정값
# ──────────────────────────────────────────────
def build_overrides(profile, baseline_dir: Path, code_exts,
                    base_image_block=0.80, base_doc_block=0.85) -> dict:
    """프로필을 config 덮어쓰기용 값과 근거 지표로 변환."""
    prof = resolve(profile)
    img_csv = baseline_dir / "results_image.csv"
    txt_csv = baseline_dir / "results_text.csv"
    is_code = lambda f: Path(f).suffix.lower() in code_exts

    img = load_scores(img_csv)
    doc = load_scores(txt_csv)
    img_sel = choose_threshold(img, prof)
    doc_sel = choose_threshold(doc, prof)
    ti, td = img_sel["threshold"], doc_sel["threshold"]

    code = load_scores(txt_csv, ext_filter=is_code)
    text = load_scores(txt_csv, ext_filter=lambda f: not is_code(f))

    overrides = {
        "WARNING_THRESHOLD": ti,
        "IMAGE_BLOCK_THRESHOLD": round(max(base_image_block, ti + BLOCK_MARGIN), 2),
        "DOC_WARNING_THRESHOLD": td,
        "BLOCK_THRESHOLD": round(max(base_doc_block, td + BLOCK_MARGIN), 2),
        "RISK_TAU": {
            "image-final": (ti, tau_high(img, ti)),
            "text-embed": (td, tau_high(text, td)),
            "code-embed": (td, tau_high(code, td)),
        },
    }
    # 검증: calib 로 고른 값을 test 세트에 적용 (점수 기준, 규칙 미포함)
    report = {}
    for key, path, t in (("image", img_csv, ti), ("doc", txt_csv, td)):
        test = load_scores(path, split="test")
        fpr, fnr = rates(test, t)
        sel = img_sel if key == "image" else doc_sel
        report[key] = {"threshold": t, "calib_fpr": sel["fpr"], "calib_fnr": sel["fnr"],
                       "test_fpr": fpr, "test_fnr": fnr, "constraint_met": sel["constraint_met"]}
    return {"profile": asdict(prof), "overrides": overrides, "report": report}


# ──────────────────────────────────────────────
# 5. CLI
# ──────────────────────────────────────────────
def _default_paths():
    here = Path(__file__).resolve().parent
    return here.parent / "SecureLens_setup" / "dataset_hanbit" / "baseline"


CODE_EXTS = [".py", ".java", ".js", ".ts", ".c", ".cpp", ".h", ".cs", ".go", ".kt", ".sql"]


def _print(res):
    p, o, r = res["profile"], res["overrides"], res["report"]
    print(f"\n[{p['name']}] FN:FP 비용 = {p['fn_cost']}:{p['fp_cost']}, π={p['prevalence']}"
          f"{', 오탐 상한 ' + str(p['max_fpr']) if p['max_fpr'] is not None else ''}"
          f"{', 탐지율 하한 ' + str(p['min_recall']) if p['min_recall'] is not None else ''}")
    if p["description"]:
        print("  " + p["description"])
    for k, label in (("image", "이미지"), ("doc", "문서")):
        x = r[k]
        flag = "" if x["constraint_met"] else "  ※ 제약을 모두 만족하는 값 없음 → 가장 가까운 값"
        print(f"  {label}: 임계값 {x['threshold']:.2f} | calib FP {x['calib_fpr']:.1%} FN {x['calib_fnr']:.1%}"
              f" | test FP {x['test_fpr']:.1%} FN {x['test_fnr']:.1%}{flag}")
    print(f"  → WARNING {o['WARNING_THRESHOLD']}/BLOCK {o['IMAGE_BLOCK_THRESHOLD']} (이미지), "
          f"WARNING {o['DOC_WARNING_THRESHOLD']}/BLOCK {o['BLOCK_THRESHOLD']} (문서)")
    print(f"  → RISK_TAU {o['RISK_TAU']}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="FN/FP 비용 비율로 임계값·리스크 공식 τ 자동 산출")
    ap.add_argument("--profile", help=f"프리셋: {', '.join(PRESETS)}")
    ap.add_argument("--fn-cost", type=float)
    ap.add_argument("--fp-cost", type=float)
    ap.add_argument("--prevalence", type=float)
    ap.add_argument("--max-fpr", type=float)
    ap.add_argument("--min-recall", type=float)
    ap.add_argument("--baseline", type=Path, default=_default_paths())
    a = ap.parse_args()

    custom = {k: v for k, v in {"fn_cost": a.fn_cost, "fp_cost": a.fp_cost, "prevalence": a.prevalence,
                                "max_fpr": a.max_fpr, "min_recall": a.min_recall}.items() if v is not None}
    if custom:
        prof = {**({"base": a.profile} if a.profile else {}), **custom}
        _print(build_overrides(prof, a.baseline, CODE_EXTS))
    elif a.profile:
        _print(build_overrides(a.profile, a.baseline, CODE_EXTS))
    else:
        for name in PRESETS:
            _print(build_overrides(name, a.baseline, CODE_EXTS))
