"""
v1.0 완성 기준 자동 점검 (11주차, 2026-11-10)

docs/완성기준_v1.0_로드맵.md 1-2 의 성능 기준(제안값)을 최신 측정 결과 csv 로 한 번에 확인한다.
팀이 기준을 확정하면 이 스크립트가 '모두 충족'일 때의 커밋에 v1.0 태그를 붙이고, 이후 회귀 검사로 쓴다.

입력 (모두 dataset_hanbit/baseline/):
  results_image.csv   ← python data_gen/validate.py image
  results_text.csv    ← python data_gen/validate.py text
  results_events.csv  ← python data_gen/validate.py events   (+ timing_events.json)
  results_seal.csv    ← python tools/eval_seal.py
실행: python tools/v1_check.py      (모두 충족이면 종료 코드 0, 아니면 1)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
B = ROOT / "dataset_hanbit" / "baseline"

# (이름, 기준 설명, 비교 함수) — 기준값은 완성기준 문서 1-2 와 같게 유지 (★ 팀 확정 전 제안값)
CRITERIA = {
    "이미지 탐지율 (양성)": (">= 90%", lambda v: v >= 0.90),
    "이미지 오탐률 (음성)": ("<= 5%", lambda v: v <= 0.05),
    "문서·코드 탐지율 (양성)": (">= 90%", lambda v: v >= 0.90),
    "문서·코드 오탐률 (음성)": ("<= 5%", lambda v: v <= 0.05),
    "반출 시나리오 정책표 일치": (">= 80%", lambda v: v >= 0.80),
    "차단해야 할 것을 통과": ("0건", lambda v: v == 0),
    "인감 평가 탐지율 (양성)": (">= 80%", lambda v: v >= 0.80),
    "인감 평가 오탐률 (음성)": ("<= 5%", lambda v: v <= 0.05),
    "평균 판정 시간 (시나리오)": ("<= 1.5초", lambda v: v <= 1.5),
}


def measure() -> dict:
    m = {}
    img = pd.read_csv(B / "results_image.csv")
    m["이미지 탐지율 (양성)"] = (img[img.label == 1].decision != "ALLOW").mean()
    m["이미지 오탐률 (음성)"] = (img[img.label == 0].decision != "ALLOW").mean()
    txt = pd.read_csv(B / "results_text.csv")
    m["문서·코드 탐지율 (양성)"] = (txt[txt.label == 1].decision != "ALLOW").mean()
    m["문서·코드 오탐률 (음성)"] = (txt[txt.label == 0].decision != "ALLOW").mean()
    ev = pd.read_csv(B / "results_events.csv")
    m["반출 시나리오 정책표 일치"] = (ev.stage_decision == ev.desired).mean()
    m["차단해야 할 것을 통과"] = int(((ev.desired == "차단") & (ev.stage_decision == "안전")).sum())
    se = pd.read_csv(B / "results_seal.csv")
    se = se[se.seal == "on"]
    m["인감 평가 탐지율 (양성)"] = se[se.label == 1].correct.mean()
    m["인감 평가 오탐률 (음성)"] = (se[se.label == 0].decision != "ALLOW").mean()
    t = B / "timing_events.json"
    m["평균 판정 시간 (시나리오)"] = json.loads(t.read_text())["mean_s"] if t.exists() else None
    return m


def main() -> int:
    m = measure()
    ok_all = True
    print(f"{'지표':28s} {'기준':>9s} {'현재':>9s}  판정")
    for name, (rule, fn) in CRITERIA.items():
        v = m.get(name)
        if v is None:
            ok, shown = False, "측정 없음"
        else:
            ok = bool(fn(v))
            shown = f"{v:.1%}" if isinstance(v, float) and name != "평균 판정 시간 (시나리오)" else (
                f"{v:.2f}초" if name == "평균 판정 시간 (시나리오)" else f"{v}건")
        ok_all &= ok
        print(f"{name:28s} {rule:>9s} {shown:>9s}  {'충족' if ok else '미충족'}")
    print("\n→ v1.0 성능 기준 " + ("모두 충족 (팀 확정 후 이 커밋에 `git tag v1.0`)" if ok_all else "미충족 항목 있음"))
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
