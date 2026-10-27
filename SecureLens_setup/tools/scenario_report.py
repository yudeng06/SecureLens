"""
반출 시나리오 240건 공개용 설명서 생성 (9주차) — 7주차 피드백 "240건 시나리오를 체계적으로 정리해 GitHub 에 공개"

입력: dataset_hanbit/scenarios/upload_events.csv (data_gen/build.py 가 시드 고정으로 생성)
      dataset_hanbit/baseline/results_events.csv (python data_gen/validate.py events 결과, 있으면 판정 결과 요약도 넣음)
출력: dataset_hanbit/scenarios/README.md
실행: python tools/scenario_report.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DS = ROOT / "dataset_hanbit"
OUT = DS / "scenarios" / "README.md"
ORDER = ["안전", "경고", "차단"]


def table(df: pd.DataFrame, index_name: str) -> str:
    df = df.copy()
    head = "| " + index_name + " | " + " | ".join(str(c) for c in df.columns) + " |"
    sep = "|---|" + "---:|" * len(df.columns)
    rows = [f"| {i} | " + " | ".join(str(v) for v in r) + " |" for i, r in zip(df.index, df.values)]
    return "\n".join([head, sep, *rows])


def main():
    ev = pd.read_csv(DS / "scenarios/upload_events.csv").fillna("")
    q = pd.read_csv(DS / "manifest/queries.csv")
    ev["modality"] = ev.file.map(dict(zip(q.file, q.modality))).fillna("")
    ev["split"] = ev.file.map(dict(zip(q.file, q.split))).fillna("")
    n = len(ev)

    def ct(a, b):
        t = pd.crosstab(ev[a], ev[b], margins=True, margins_name="합계")
        return t.reindex(columns=[c for c in ORDER if c in t.columns] + ["합계"]) if b == "desired_decision" else t

    md = [
        "# 반출 시도 시나리오 240건 — (주)한빛테크 가상 데이터",
        "",
        "SecureLens 의 판정(유사도 → 리스크)을 **'누가 · 어떤 권한으로 · 어느 채널로 · 어떤 변형을 해서'** 보냈는지까지 포함해",
        "평가하려고 직접 설계한 반출 요청 로그입니다. 파일 자체의 유사도만 보는 평가(이미지 273건 · 문서 231건)와 달리,",
        "같은 파일이라도 보낸 사람의 권한과 의도에 따라 정답이 달라지는 상황을 다룹니다.",
        "",
        "> 모든 인물·부서·파일은 가상입니다 (`dataset_hanbit/README.md` 의 가상 데이터 규칙). 실제 회사 정보는 없습니다.",
        "",
        "## 1. 파일",
        "| 파일 | 내용 |",
        "|---|---|",
        "| `upload_events.csv` | 반출 요청 240건 + 정답 판정 (`desired_decision`) |",
        "| `../policy/users.csv` | 가상 임직원 (부서·역할·보안인가·퇴사예정) |",
        "| `../policy/confidential_assets_metadata.json` | 기밀 자산 43건의 등급·허용 부서·허용 역할 |",
        "| `../manifest/queries.csv` | 시나리오가 쓰는 쿼리 파일 (변형 종류·난이도·calib/test 구분) |",
        "| `../baseline/results_events.csv` | 현재 SecureLens 판정 결과 (`python data_gen/validate.py events`) |",
        "",
        "## 2. 열 설명",
        "| 열 | 뜻 |",
        "|---|---|",
        "| `event_id` · `timestamp` | 요청 번호 · 시각 (2026-10, 의도적 유출은 60% 가 22~05시) |",
        "| `user_id` · `성명` · `department` · `role` · `퇴사예정` | 보낸 사람 (users.csv) |",
        "| `channel` | 사내메일 · 사내메신저 · 외부메일 · 외부메신저 · 개인클라우드 · USB · 생성형AI 업로드 · 출력(프린트) |",
        "| `file` · `label` · `matched_asset` | 보낸 파일 · 기밀 여부(1/0) · 원본 기밀 자산 |",
        "| `confidentiality_level` · `permission` | 원본 등급(대외비·기밀·극비) · 보낸 사람의 권한(허가·부분허가·비허가) |",
        "| `variant_type` · `difficulty` | 변형 종류(원본·크롭·회전·캡처재촬영·워터마크제거 등) · 난이도(easy/medium/hard) |",
        "| `업무시간외` · `scenario_intent` | 22~06시 여부 · 시나리오 의도 |",
        "| `desired_decision` | **정답 판정** (안전·경고·차단) — 아래 3장 규칙 |",
        "",
        "## 3. 만든 방법 (시드 고정 · `python data_gen/build.py` 로 똑같이 재생성)",
        "1. **의도 4종을 비율대로 뽑음**: 정상 업무 공유 45 · 실수로 외부 발송 20 · 의도적 유출 시도 20 · 무관 파일 전송 15 (가중치)",
        "2. **파일**: 무관 파일 전송은 음성 쿼리(비기밀 문서·코드·이미지), 나머지는 기밀 자산의 변형본 쿼리에서 고름",
        "3. **보낸 사람**: 정상 업무 공유는 85% 를 그 자산의 허용 부서·역할 직원으로, 의도적 유출은 30% 를 퇴사 예정자로",
        "4. **권한**: 부서·역할 둘 다 허용 → 허가 / 하나만 → 부분허가 / 둘 다 아님 → 비허가",
        "5. **정답 판정**: 팀 정책표(등급 × 권한)에서 시작해",
        "   - 캡처재촬영·워터마크제거 변형 → 한 단계 올림 (우회 흔적)",
        "   - hard 변형(의역·번역·모니터 촬영 등) → 한 단계 내림 (매칭이 애매할 것이라는 가정 — 팀 재검토 중)",
        "   - 무관 파일 → 안전",
        "",
        "| 등급 \\ 권한 | 허가 | 부분허가 | 비허가 |",
        "|---|---|---|---|",
        "| 대외비 | 안전 | 경고 | 경고 |",
        "| 기밀 | 경고 | 경고 | 차단 |",
        "| 극비 | 경고 | 차단 | 차단 |",
        "",
        "## 4. 구성 (자동 집계)",
        f"총 {n}건 · 기밀 파일 {int(ev.label.sum())}건 / 무관 파일 {int((ev.label == 0).sum())}건 · "
        f"이미지 {int((ev.modality == 'image').sum())}건 / 문서·코드 {int((ev.modality == 'text').sum())}건 · "
        f"서로 다른 파일 {ev.file.nunique()}개 · 보낸 사람 {ev.user_id.nunique()}명",
        "",
        "### 의도 × 정답",
        table(ct("scenario_intent", "desired_decision"), "의도"),
        "",
        "### 등급 × 권한 (기밀 파일만)",
        table(pd.crosstab(ev[ev.label == 1].confidentiality_level, ev[ev.label == 1].permission)
              .reindex(index=["대외비", "기밀", "극비"], columns=["허가", "부분허가", "비허가"], fill_value=0), "등급"),
        "",
        "### 변형 종류 × 난이도 (기밀 파일만)",
        table(pd.crosstab(ev[ev.label == 1].variant_type.replace("", "(없음)"), ev[ev.label == 1].difficulty), "변형"),
        "",
        "### 채널",
        table(ev.channel.value_counts().to_frame("건수"), "채널"),
        "",
    ]
    res = DS / "baseline/results_events.csv"
    if res.exists():
        r = pd.read_csv(res)
        col = "stage_decision" if "stage_decision" in r else "risk_decision"
        acc = (r[col] == r.desired).mean()
        md += ["## 5. 현재 SecureLens 판정 결과 (`baseline/results_events.csv`)",
               f"정책표 정답 일치 **{acc:.1%}** · 차단해야 할 것을 안전으로 통과 "
               f"{int(((r.desired == '차단') & (r[col] == '안전')).sum())}건 · 무관 파일 오탐 "
               f"{((r.label == 0) & (r[col] != '안전')).sum() / max((r.label == 0).sum(), 1):.1%}  (단계 점수 v0.3)",
               "",
               table(pd.crosstab(r.desired, r[col]).reindex(index=ORDER, columns=ORDER, fill_value=0), "정답 \\ 판정"),
               "",
               "### 의도별 정답 일치",
               table(r.assign(intent=ev.scenario_intent.values).groupby("intent")
                     .apply(lambda g: pd.Series({"건수": len(g), "일치율": f"{(g[col] == g.desired).mean():.1%}"}),
                            include_groups=False), "의도"),
               ""]
    md += ["## 6. 다시 만들기 · 다시 측정하기",
           "```bash",
           "cd SecureLens_setup",
           "python data_gen/build.py            # 데이터셋 전체 재생성 (시드 고정)",
           "python data_gen/validate.py events  # 240건 판정 (모델 필요, 수 분)",
           "python tools/scenario_report.py     # 이 문서 다시 생성",
           "```",
           "",
           "## 7. 한계",
           "- 정답은 팀 정책표에서 규칙으로 만든 것이라, 정책표가 바뀌면 정답도 바뀜 (`build.py` 의 `POLICY_TABLE`)",
           "- 'hard 변형 → 한 단계 내림' 규칙은 실제 매칭 강도와 어긋나는 경우가 있어 팀이 재검토 중",
           "- 전송 채널(사내/외부)은 아직 정답 규칙에 들어가지 않음"]
    OUT.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"→ {OUT} ({len(md)}줄)")


if __name__ == "__main__":
    sys.exit(main())
