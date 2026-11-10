"""17단계: 11주차 테스트 — 잘린 인감 대조 · 정책 선택지 재계산 · v1.0 기준 점검
실행: python tests/step17_week11.py
- 모델·DB 없이 실행 (OpenCV · pandas 만 사용). 측정 결과 csv(dataset_hanbit/baseline)를 읽기만 한다.
"""
import _path  # noqa: F401

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image

import config
from ai import seal

ROOT = Path(config.BASE_DIR)
DS = ROOT / "dataset_hanbit"
sys.path.insert(0, str(ROOT / "tools"))
import policy_options  # noqa: E402
import v1_check  # noqa: E402

results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(f"{'✅' if ok else '❌'} {name}" + (f"   ({detail})" if detail else ""))


# ── 1. 잘린 인감 대조 ──────────────────────────
asset = seal.find_seals(Image.open(DS / "registry/4_approval/AP-05_corporate_seal.png"))
check("등록 인감 AP-05 를 인감 자산으로 찾음", bool(asset) and asset[0]["area_ratio"] >= config.SEAL_ASSET_MIN_AREA)
mask = seal.ink_mask(asset[0]["norm"])


def part(f):
    return seal.partial_impression(Image.open(DS / f).convert("RGB"), mask)


ours = part("queries/positive/AP-05/AP-05__crop_center60.png")
other = part("queries/negative/hard/neg_other_company_seal__crop_center60.png")
corner = part("queries/positive/AP-05/AP-05__crop_corner25.png")
check("우리 인감 가운데 60% 크롭 → 잘린 인감 일치 (≥ 기준)", ours >= config.SEAL_MATCH_TH, f"{ours:.3f}")
check("타사 인감 가운데 60% 크롭 → 띠는 보이지만 불일치 (0.6 ~ 기준)",
      config.SEAL_PARTIAL_MIN_IMP <= other < config.SEAL_MATCH_TH, f"{other:.3f}")
check("모서리 25% 크롭은 띠가 안 보여 대조 근거로 안 씀 (< 0.6 → 판정 유지)", corner < config.SEAL_PARTIAL_MIN_IMP, f"{corner:.3f}")
check("잘린 인감 판별 조건: 두 크롭 모두 붉은 잉크 비율 ≥ 5%",
      all(seal.red_mask(Image.open(DS / f)).mean() >= config.SEAL_PARTIAL_MIN_RED for f in (
          "queries/positive/AP-05/AP-05__crop_center60.png", "queries/negative/hard/neg_other_company_seal__crop_center60.png")))
doc = DS / "seal_eval/queries/doc_ours_hangul_1.png"
if doc.exists():
    r = seal.red_mask(Image.open(doc)).mean()
    check("문서 속 인감(문서 전체)은 잘린 인감 조건에 안 걸림 (붉은 잉크 < 5%)", r < config.SEAL_PARTIAL_MIN_RED, f"{r:.3f}")
blank = Image.new("RGB", (200, 200), "white")
check("잉크 없는 이미지 → None", seal.partial_impression(blank, mask) is None)

# ── 2. 정책 선택지 재계산 ──────────────────────────
ev = pd.read_csv(DS / "baseline/results_events.csv")
E, U = ev.E.fillna(0), ev.U.fillna(0)
re_ = policy_options.stage(ev, E, U)
check("단계 점수 재계산 = 실제 판정 (240/240)", (re_ == ev.stage_decision).all() and len(ev) == 240, f"{(re_ == ev.stage_decision).sum()}")
b = policy_options.stage(ev, E * (ev.A.fillna(0) > 0), U)
cm = ev.event_id == "EVT-0166"
check("선택지 B(허가자 E 제외) → 극비 명부 허가자 캡처가 경고로 내려감", b[cm].iloc[0] == "경고")
check("극비 명부 허가자 캡처의 정답은 '차단' (정책표 + 캡처 +1단계)", ev[cm].desired.iloc[0] == "차단")
alt = policy_options.desired_shape_aware(ev)
flip = ev.file.str.contains("flip_h") & (ev.label == 1)
check("H3 정답: 좌우 반전(모양 변형)은 하향하지 않음",
      all(alt[i] != ev.desired[i] or ev.difficulty[i] != "hard" for i in ev[flip].index))
para = ev.file.str.contains("paraphrase")
check("H3 정답: 의역(정보가 줄어든 변형)은 정책표 정답과 같음", (alt[para] == ev.desired[para]).all())

# ── 3. v1.0 기준 점검 ──────────────────────────
m = v1_check.measure()
check("v1.0 점검: 지표 9개 모두 계산", all(m.get(k) is not None for k in v1_check.CRITERIA), str(len(m)))
check("v1.0 점검: 이미지 탐지율 계산값이 결과표와 같음",
      abs(m["이미지 탐지율 (양성)"] - (lambda d: (d[d.label == 1].decision != "ALLOW").mean())(
          pd.read_csv(DS / "baseline/results_image.csv"))) < 1e-9)

print(f"\n{sum(results)}/{len(results)} 통과")
sys.exit(0 if all(results) else 1)
