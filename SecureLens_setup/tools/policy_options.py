"""
팀 결정용 정책 선택지 비교 (11주차, 2026-11-10)

10주차 보고서의 ★ 두 가지를 숫자로 비교한다.
  ① v0.3 의 '문서를 이미지로 바꿈 = 우회 흔적(E +1)' 처리 — 허가자도 캡처하면 차단되는 문제
  ② hard 변형 하향 기준 — 정책표 정답은 'hard 면 한 단계 하향', 엔진은 '매칭이 불확실(U)하면 하향'

방법: 반출 시나리오 240건의 판정 결과(baseline/results_events.csv)에는 단계 점수의 항(G·A·E·U)이 모두 남아 있다.
     R = G + A + 2·(E − U) 를 선택지마다 다시 계산하면 파이프라인(모델)을 다시 돌리지 않고도 정확히 같은 판정이 나온다
     (현행 선택지로 재계산한 값이 stage_decision 과 240/240 일치하는지 먼저 확인한다).
입력: dataset_hanbit/baseline/results_events.csv  (python data_gen/validate.py events)
출력: docs/정책_선택지_비교_11주차.md   ·  실행: python tools/policy_options.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DS = ROOT / "dataset_hanbit"
OUT = ROOT.parent / "docs" / "정책_선택지_비교_11주차.md"
RANK = {"안전": 0, "경고": 1, "차단": 2}
KO = ["안전", "경고", "차단"]
# data_gen/build.py 와 같은 정책표 (등급 × [허가, 부분허가, 비허가])
POLICY_TABLE = {"일반": [0, 0, 0], "대외비": [0, 1, 1], "기밀": [1, 1, 2], "극비": [1, 2, 2]}
PERM_IDX = {"허가": 0, "부분허가": 1, "비허가": 2}
# 정보가 줄어드는 hard 변형 (글자·코드를 새로 쓰거나 일부만 남김) — 모양만 바뀌는 변형(반전·캡처·촬영·이름 바꾸기)과 구별
INFO_LOSS = ("paraphrase", "translate", "_port", "single_record", "crop_corner")


def stage(df: pd.DataFrame, E: pd.Series, U: pd.Series) -> pd.Series:
    has = df.G.notna() & df.stage_override.isna()
    R = (df.G + df.A + 2 * E - 2 * U).clip(lower=0).where(has, 0)
    return R.map(lambda v: "차단" if v >= 4 else "경고" if v >= 2 else "안전")


def desired_shape_aware(df: pd.DataFrame) -> pd.Series:
    """정답 대안 (H3): hard 하향을 '정보가 줄어든 변형'에만 적용. 모양 변형은 원본과 같은 정보라 하향하지 않음."""
    out = []
    for e in df.itertuples():
        if e.label == 0 or not isinstance(e.confidentiality_level, str):
            out.append("안전")
            continue
        d = POLICY_TABLE[e.confidentiality_level][PERM_IDX[e.permission]]
        if e.confidentiality_level != "일반" and e.variant_type in ("캡처재촬영", "워터마크제거"):
            d = min(2, d + 1)
        if e.difficulty == "hard" and any(k in e.file for k in INFO_LOSS):
            d = max(0, d - 1)
        out.append(KO[d])
    return pd.Series(out, index=df.index)


def metrics(df, dec, desired, E=None) -> dict:
    r, t = dec.map(RANK), desired.map(RANK)
    m = {"일치": (dec == desired).mean(), "과차단(정답보다 강함)": int((r > t).sum()),
         "과소(정답보다 약함)": int((r < t).sum()), "차단해야 할 것을 통과": int(((desired == "차단") & (dec == "안전")).sum()),
         "무관 파일 오탐": int(((df.label == 0) & (dec != "안전")).sum())}
    if E is not None:
        m["허가자 + 문서→이미지 차단"] = int(((df.permission == "허가") & (E == 1) & (dec == "차단")).sum())
    return m


def md_table(rows: dict) -> list[str]:
    cols = list(next(iter(rows.values())).keys())
    out = ["| 선택지 | " + " | ".join(cols) + " |", "|---|" + "---:|" * len(cols)]
    for name, m in rows.items():
        out.append(f"| {name} | " + " | ".join(f"{v:.1%}" if isinstance(v, float) else str(v) for v in m.values()) + " |")
    return out


def main():
    df = pd.read_csv(DS / "baseline/results_events.csv")
    E, A, U = df.E.fillna(0), df.A.fillna(0), df.U.fillna(0)
    base = stage(df, E, U)
    same = (base == df.stage_decision).sum()
    if same != len(df):
        sys.exit(f"재계산 불일치 {len(df) - same}건 — results_events.csv 가 현재 공식과 다름")

    capture = {
        "A 현행: 문서→이미지 = 우회 흔적 (E +1)": E,
        "B 허가자(A=0)는 E 제외": E * (A > 0),
        "C 우회 흔적 모듈 끔": E * 0,
        "D 매칭이 불확실(U=1)하면 E 제외": E * (U == 0),
    }
    cap_rows = {k: metrics(df, stage(df, e, U), df.desired, e) for k, e in capture.items()}
    a_ag, d_ag = (v["일치"] for k, v in cap_rows.items() if k[0] in "AD")

    alt = desired_shape_aware(df)
    hard = {
        "H1 현행: 불확실 매칭(U)일 때만 하향 — 정답=정책표": metrics(df, base, df.desired),
        "H2 불확실 매칭 모듈 끔 — 정답=정책표": metrics(df, stage(df, E, U * 0), df.desired),
        "H3 현행 엔진 — 정답 재정의(정보가 줄어든 변형만 하향)": metrics(df, base, alt),
    }
    h3_pass = df[(alt == "차단") & (base == "안전")]
    over = df[(base.map(RANK) > df.desired.map(RANK))]
    over_hard_strong = over[(over.difficulty == "hard") & (over.U == 0)]

    cm = df[df.event_id == "EVT-0166"].iloc[0] if (df.event_id == "EVT-0166").any() else None
    md = [
        "# 팀 결정용 정책 선택지 비교 (11주차, 2026-11-10)",
        "",
        "> 10주차 보고서의 ★ 두 항목(캡처 = 우회 흔적 처리 · hard 하향 기준)을 반출 시나리오 240건으로 비교한 자료입니다.",
        "> 판정은 결과표에 남은 단계 점수 항(G·A·E·U)으로 다시 계산했고, 현행 선택지 재계산이 실제 판정과 "
        f"**{same}/{len(df)}건 일치**함을 먼저 확인했습니다. 기본값은 바꾸지 않았습니다 (팀 결정 후 반영).",
        f"> 생성: `python tools/policy_options.py` (입력 `dataset_hanbit/baseline/results_events.csv`)",
        "",
        "## ① '문서를 이미지로 바꿈 = 우회 흔적' 처리",
        "",
        *md_table(cap_rows),
        "",
        "**읽는 법 / 발견**",
        "- 팀 정책표의 정답 규칙은 `정책표 칸 → 캡처재촬영·워터마크제거면 +1단계 → hard 면 −1단계` 입니다 (`data_gen/build.py desired_decision`).",
        "  즉 **허가자라도 캡처본이면 한 단계 올리는 것이 팀 정답 규칙 자체**입니다."
        + (f" 10주차 리허설의 극비 인사 명부 캡처(허가자, `{cm.event_id}`)도 정답이 `{cm.desired}` 이고 현행 판정은 `{cm.stage_decision}` 입니다."
           if cm is not None else ""),
        "  → 10주차에 '정책표와 다르다'고 적은 것은 12칸 기본표만 본 비교였고, 우회 보정까지 넣은 정답과는 일치합니다 (정정).",
        "- 허가자를 예외로 두는 B 는 일치율이 떨어집니다. 그래도 '허가자는 업무상 캡처할 수 있다'는 운영 관점이 있으면 B 를 택하고 정답 규칙도 같이 바꿔야 합니다.",
        f"- D(매칭이 애매하면 E 제외)가 A 보다 {round((d_ag - a_ag) * len(df))}건 더 맞지만, 허가자 캡처 차단 수는 같아 허가자 문제의 결론은 같습니다.",
        "- 추천: **A 유지** (규칙이 단순하고 정답 규칙과 같은 방향, 차단해야 할 것을 통과 0건). D 는 팀 선택지로 남김. 허가자 캡처본이 차단되는 것은 오류가 아니라 정답 규칙대로이므로, 시연·보고서에서 '의도된 동작'으로 설명.",
        "",
        "## ② hard 변형 하향 기준",
        "",
        *md_table(hard),
        "",
        "**읽는 법 / 발견**",
        f"- 현행 과차단 {len(over)}건 중 **{len(over_hard_strong)}건이 'hard 변형인데 매칭은 확실(U=0)'** 한 경우입니다 "
        "(좌우 반전·모서리 크롭·메신저 캡처·모니터 촬영 등). 정답은 'hard 라서 한 단계 하향'인데, 엔진은 원본과 거의 같다고 확신해서 하향하지 않습니다.",
        "- 엔진은 업로드 파일만 보므로 '이 변형이 hard 인가'를 알 수 없고, 알 수 있는 것은 '매칭이 얼마나 확실한가'(U) 뿐입니다.",
        "- H3 는 정답 쪽을 고치는 안입니다: hard 하향은 **정보가 줄어든 변형**(의역·번역·코드 언어 이식·한 건만 발췌·모서리 25% 크롭)에만 적용하고, "
        "모양만 바뀐 변형(좌우 반전·메신저 캡처·모니터 촬영·변수 이름 바꾸기)은 원본과 같은 정보이므로 하향하지 않습니다.",
        f"- 단, H3 로 정답을 바꾸면 '차단해야 할 것을 통과'가 {len(h3_pass)}건 생깁니다: "
        + ", ".join(f"`{Path(f).name}`" for f in h3_pass.file)
        + ". 모두 매칭 자체가 약하거나(메신저 캡처 x<0.1) 못 찾은(모니터 촬영) 탐지 문제로, 지금 정답 규칙에서는 hard 하향 덕에 가려져 있던 것입니다 → v2 '촬영 품질' 과제.",
        "- 추천: **H3 (정답 규칙 재정의)** — 엔진은 그대로 두고 '하향은 정보가 줄었을 때만'이라는 기준을 팀이 확정. "
        "확정되면 `data_gen/build.py desired_decision` 을 고치고 시나리오를 다시 생성·측정합니다.",
        "",
        "## 과차단 목록 (현행, 정답 = 정책표)",
        "| 이벤트 | 파일 | 등급·권한 | 난이도 | 정답 → 판정 | G·A·E·U |",
        "|---|---|---|---|---|---|",
    ]
    for e in over.itertuples():
        md.append(f"| {e.event_id} | `{Path(e.file).name}` | {e.confidentiality_level if isinstance(e.confidentiality_level, str) else '무관'}·"
                  f"{e.permission if isinstance(e.permission, str) else '-'} | {e.difficulty} | {e.desired} → {e.stage_decision} | "
                  f"{int(e.G)}·{int(e.A)}·{int(e.E)}·{int(e.U)} |")
    OUT.write_text("\n".join(md) + "\n", encoding="utf-8")
    for name, rows in (("① 캡처 처리", cap_rows), ("② hard 하향", hard)):
        print(f"\n[{name}]")
        for k, m in rows.items():
            print(f"  {k}: " + ", ".join(f"{a} {v:.1%}" if isinstance(v, float) else f"{a} {v}" for a, v in m.items()))
    print(f"\n과차단 {len(over)}건 중 hard+확실 매칭 {len(over_hard_strong)}건 → {OUT}")


if __name__ == "__main__":
    main()
