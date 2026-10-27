"""
임계값 근거 분석 (9주차) — 7주차 피드백 "임계값·바닥값의 객관적 근거, 수치에 맞춰 경계를 정하지 말 것"

모델 없이 저장된 측정 결과(dataset_hanbit/baseline/*.csv)만으로 실행한다.
  (A) 단계 점수 기준값(경고 2 · 차단 4)이 팀 정책표 12칸에서 '유일하게' 정해짐을 전수 확인 — 데이터로 고른 값이 아님
  (B) τ(모델별 유사도 보정 구간)를 calib 절반만으로 다시 계산하고, test 절반의 분포와 비교 — 과적합 여부
  (C) 불확실 매칭 기준 ambiguous_x 를 0.1~0.9 로 바꿔 calib / test 일치율이 같이 움직이는지 — 경계값에 민감한지
결과: 콘솔 + docs/임계값_근거_분석.md (팀 공유용)

실행: python tools/threshold_evidence.py
"""
from __future__ import annotations

import itertools
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import config  # noqa: E402

DS = ROOT / "dataset_hanbit"
B = DS / "baseline"
OUT = ROOT.parent / "docs" / "임계값_근거_분석.md"

GRADES = {"대외비": 1, "기밀": 2, "극비": 3}
PERMS = {"허가": 0, "부분허가": 1, "비허가": 2}
POLICY = {"대외비": ["안전", "경고", "경고"], "기밀": ["경고", "경고", "차단"], "극비": ["경고", "차단", "차단"]}
ORDER = {"안전": 0, "경고": 1, "차단": 2}


def decide(r, warn, block):
    return "차단" if r >= block else "경고" if r >= warn else "안전"


def part_a(md: list[str]):
    md += ["## (A) 단계 점수 기준값은 팀 정책표에서 유일하게 정해진다", "",
           "R = G(등급 단계) + A(권한 불일치 수). 정책표 12칸 중 일반 등급 3칸은 강제 규칙(일반 → 안전)이라 제외한 9칸.", "",
           "| 등급 \\ 권한 | 허가 | 부분허가 | 비허가 |", "|---|---|---|---|"]
    for g, gv in GRADES.items():
        md.append(f"| {g} ({gv}) | " + " | ".join(f"{gv + pv} → {POLICY[g][i]}" for i, pv in enumerate(PERMS.values())) + " |")
    ok = [(w, b) for w, b in itertools.product(range(0, 7), range(0, 8)) if w < b
          and all(decide(gv + pv, w, b) == POLICY[g][i] for g, gv in GRADES.items() for i, pv in enumerate(PERMS.values()))]
    safe = max(gv + pv for g, gv in GRADES.items() for i, pv in enumerate(PERMS.values()) if POLICY[g][i] == "안전")
    warn = [gv + pv for g, gv in GRADES.items() for i, pv in enumerate(PERMS.values()) if POLICY[g][i] == "경고"]
    blk = min(gv + pv for g, gv in GRADES.items() for i, pv in enumerate(PERMS.values()) if POLICY[g][i] == "차단")
    md += ["", f"- 정책표의 '안전' 칸 점수 최댓값 = **{safe}**, '경고' 칸 점수 = **{min(warn)}~{max(warn)}**, '차단' 칸 최솟값 = **{blk}**",
           f"- 세 구간이 겹치지 않으므로 경계는 경고 ≥ {safe + 1}, 차단 ≥ {max(warn) + 1} 로 정해짐",
           f"- 정수 (경고, 차단) 기준 쌍을 전부 대입해 9칸이 모두 일치하는 경우: **{ok}** → 유일",
           f"- 현재 설정: 경고 ≥ {2}, 차단 ≥ {4} (risk_scorer.RiskConfig.stage_warn / stage_block)",
           "- 즉 v0.2 의 30·50 처럼 '측정 결과를 보고 고른 값'이 아니라, 팀이 먼저 합의한 정책표에서 계산되는 값", ""]
    print("\n".join(md[-6:]))
    return ok


def split_map() -> dict[str, str]:
    q = pd.read_csv(DS / "manifest/queries.csv")
    return dict(zip(q.file, q.split))


def part_b(md: list[str]):
    md += ["## (B) τ (유사도 보정 구간) — calib 로 정하고 test 로 확인", "",
           "τ_low = 유사도 단계 규칙의 통과 기준선(경고 임계값), τ_high = 그 기준을 넘은 calib 양성 점수의 20백분위 (config.RISK_TAU 주석).",
           "같은 절차를 test 절반에 따로 적용했을 때 값이 비슷하면, calib 에 맞춘 값이 아니라 분포의 성질이라는 근거.", "",
           "| 모델 | τ_low (규칙 기준선) | τ_high 현재 설정 | calib 로 다시 계산 | test 로 계산 | calib 양성 수 | test 양성 수 |",
           "|---|---:|---:|---:|---:|---:|---:|"]
    rows = []
    for model, f, low in (("image-final", "results_image.csv", config.WARNING_THRESHOLD),
                          ("text-embed", "results_text.csv", config.DOC_WARNING_THRESHOLD)):
        d = pd.read_csv(B / f)
        d = d[(d.label == 1) & (d.score >= low)]
        if model == "text-embed":   # 코드 파일은 code-embed 로 따로 보정
            d = d[~d.file.str.contains(r"\.(?:py|js|ts|java|c|cpp|go|sql)$", regex=True)]
        c, t = d[d.split == "calib"].score, d[d.split == "test"].score
        hi = config.RISK_TAU[model][1]
        md.append(f"| {model} | {low} | {hi} | {np.percentile(c, 20):.3f} | {np.percentile(t, 20):.3f} | {len(c)} | {len(t)} |")
        rows.append((model, hi, np.percentile(c, 20), np.percentile(t, 20)))
    md += ["", "- 현재 측정 결과(9주차)로 다시 계산해도 calib·test 의 20백분위 차이가 작으면 τ_high 는 특정 쿼리 몇 개에 맞춘 값이 아님",
           "- τ_low 는 측정값이 아니라 유사도 단계의 판정 기준선을 그대로 씀 (규칙을 통과한 매칭만 리스크 계산 대상)", ""]
    print("\n".join(md[-(len(rows) + 4):]))


def part_c(md: list[str]):
    ev = pd.read_csv(B / "results_events.csv")
    sm = split_map()
    ev["split"] = ev.file.map(sm).fillna("test")
    xs = [round(v, 1) for v in np.arange(0.1, 0.91, 0.1)]
    md += ["## (C) 불확실 매칭 기준 ambiguous_x 민감도 (반출 시나리오 240건, 단계 점수 v0.3)", "",
           "x = 유사도가 τ 구간 안에서 차지하는 위치(0~1). x < ambiguous_x 이면 '불확실 매칭'으로 한 단계 내림(U=1).",
           f"calib {int((ev.split == 'calib').sum())}건 / test {int((ev.split == 'test').sum())}건 (쿼리 파일 기준 split).",
           "저장된 G·A·E·x 로 판정만 다시 계산 (자산이 여러 개 매칭될 때 1위 자산이 바뀌는 경우는 반영 안 됨 — 근사).", "",
           "| ambiguous_x | calib 일치율 | test 일치율 | 차단 대상 통과 (전체) |", "|---:|---:|---:|---:|"]
    res = []
    for ax in xs:
        def dec(r):
            if pd.notna(r.stage_override) or pd.isna(r.G):
                return r.stage_decision if pd.notna(r.stage_override) else "안전"
            u = int(r.x < ax)
            return decide(max(0, r.G + r.A + 2 * (r.E - u)), 2, 4)
        d = ev.apply(dec, axis=1)
        c = (d[ev.split == "calib"] == ev.desired[ev.split == "calib"]).mean()
        t = (d[ev.split == "test"] == ev.desired[ev.split == "test"]).mean()
        under = ((ev.desired == "차단") & (d == "안전")).sum()
        res.append((ax, c, t, under))
        md.append(f"| {ax}{' (현재)' if abs(ax - 0.5) < 1e-9 else ''} | {c:.1%} | {t:.1%} | {under}건 |")
    best_c = max(res, key=lambda r: r[1])
    spread = max(r[2] for r in res if 0.3 <= r[0] <= 0.7) - min(r[2] for r in res if 0.3 <= r[0] <= 0.7)
    md += ["", f"- calib 에서 가장 좋은 값은 {best_c[0]} (calib {best_c[1]:.1%}, test {best_c[2]:.1%}); 현재 0.5 는 τ 구간의 가운데라는 정의로 정한 값",
           f"- 0.3~0.7 범위에서 test 일치율 변동 폭 {spread:.1%}p → 경계값 하나에 결과가 크게 좌우되지 않음" if spread < 0.05 else
           f"- 0.3~0.7 범위에서 test 일치율 변동 폭 {spread:.1%}p → 이 값은 결과에 영향이 커서 팀 합의로 정해야 함",
           "- 수치를 최대화하는 값으로 바꾸지 않음 (피드백: 특정 수치에 맞추면 데이터가 편향됨). calib 최적값과 test 결과를 함께 보고만 함", ""]
    print("\n".join(md[-(len(xs) + 5):]))


def main():
    md = ["# 임계값 근거 분석 (9주차, 자동 생성)", "",
          "`python SecureLens_setup/tools/threshold_evidence.py` 로 다시 만들 수 있음. 모델 없이 저장된 측정 결과만 사용.", ""]
    part_a(md)
    part_b(md)
    part_c(md)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("\n".join(md), encoding="utf-8")
    print(f"\n→ {OUT}")


if __name__ == "__main__":
    main()
