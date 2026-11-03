"""16단계: 10주차 기능 테스트 — 주간 보안 리포트(기간 선택·전주 대비) · 흐린 인감 획 이어 붙이기
실행: python tests/step16_week10.py
- 모델·DB 없이 실행 (가상의 로그·OpenCV 만 사용). 감사 로그는 임시 폴더에 만든다.
"""
import _path  # noqa: F401

import json
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import config

_tmp = Path(tempfile.mkdtemp(prefix="securelens_step16_"))
config.AUDIT_LOG_PATH = _tmp / "audit_log.jsonl"

from ai import seal  # noqa: E402
from backend import audit_log  # noqa: E402

DS = Path(config.BASE_DIR) / "dataset_hanbit"
results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(f"{'✅' if ok else '❌'} {name}" + (f"   ({detail})" if detail else ""))


# ── 1. 주간 리포트 ──────────────────────────
# 지난 기간(10-21~10-27): 전략기획실 차단 2 · 재무회계팀 경고 1 / 이번 기간(10-28~11-03): 전략기획실 차단 1 · 연구소 차단 3
rows = [
    ("2026-10-20T09:00:00", "HB09", "인사팀", "BLOCK", "HR-01"),          # 두 기간 모두 밖
    ("2026-10-22T09:00:00", "HB01", "전략기획실", "BLOCK", "BP-01"),
    ("2026-10-23T09:00:00", "HB01", "전략기획실", "BLOCK", "BP-01"),
    ("2026-10-27T23:59:00", "HB04", "재무회계팀", "WARNING", "AP-04"),
    ("2026-10-27T10:00:00", "HB03", "물류운영팀", "ALLOW", None),
    ("2026-10-28T00:00:00", "HB01", "전략기획실", "BLOCK", "BP-01"),
    ("2026-10-30T09:00:00", "HB07", "연구소", "BLOCK", "PR-07"),
    ("2026-11-02T09:00:00", "HB07", "연구소", "BLOCK", "PR-07"),
    ("2026-11-03T18:00:00", "HB08", "연구소", "BLOCK", "PR-09"),
    ("2026-11-03T18:30:00", "HB03", "물류운영팀", "ALLOW", None),
    ("2026-11-04T09:00:00", "HB09", "인사팀", "BLOCK", "HR-01"),          # 두 기간 모두 밖
]
with open(config.AUDIT_LOG_PATH, "w", encoding="utf-8") as f:
    for i, (t, u, d, dec, a) in enumerate(rows):
        f.write(json.dumps({"log_id": f"L{i}", "time": t, "user_id": u, "department": d, "decision": dec,
                            "asset_id": a, "asset_name": a and f"{a} 자산", "sha256": f"{i:x}" * 64,
                            "channel": "메신저", "override": None}, ensure_ascii=False) + "\n")

check("report(until=) 마지막 날 포함", audit_log.report(since="2026-10-28", until="2026-11-03")["total"] == 5)
wk = audit_log.weekly_report("2026-11-03", 7)
check("이번 기간 = 10-28 ~ 11-03, 지난 기간 = 10-21 ~ 10-27",
      wk["range"] == ["2026-10-28", "2026-11-03"] and wk["prev_range"] == ["2026-10-21", "2026-10-27"],
      f"{wk['range']} / {wk['prev_range']}")
check("기간 밖 기록(10-20, 11-04)은 빠짐", wk["current"]["total"] == 5 and wk["previous"]["total"] == 4,
      f"{wk['current']['total']} / {wk['previous']['total']}")
check("판정별 증감 (차단 +2, 경고 −1)", wk["delta"]["BLOCK"] == 2 and wk["delta"]["WARNING"] == -1, str(wk["delta"]))
check("차단·경고 비율 (이번 4/5, 지난 3/4)", wk["flag_rate"] == [0.8, 0.75], str(wk["flag_rate"]))
dep = {g["key"]: g for g in wk["by_department"]}
check("부서별 증감: 연구소 +3 이 맨 위, 전략기획실 2→1", wk["by_department"][0]["key"] == "연구소"
      and dep["연구소"]["delta"] == 3 and (dep["전략기획실"]["now"], dep["전략기획실"]["before"]) == (1, 2),
      str([(g["key"], g["delta"]) for g in wk["by_department"]]))
check("지난 기간에만 있던 부서도 표에 남음 (재무회계팀 −1)", dep.get("재무회계팀", {}).get("delta") == -1)
check("안전만 있던 부서는 증감 표에서 빠짐", "물류운영팀" not in dep)
check("이번 기간 처음 걸린 자산 = PR-07, PR-09", wk["new_assets"] == ["PR-07", "PR-09"], str(wk["new_assets"]))
check("자산 이름 유지", {g["key"]: g["name"] for g in wk["by_asset"]}.get("PR-07") == "PR-07 자산")
md = audit_log.weekly_markdown(wk)
check("Markdown: 비교 표·증감 부호·새 자산", "| 차단 | 4 | 2 | +2 |" in md and "| 연구소 | 3 | 0 | +3 |" in md
      and "처음 걸린 자산" in md, md[:200])
check("리포트에 파일 해시 없음", "0" * 64 not in md and "sha256" not in md)
empty = audit_log.weekly_report("2025-01-07", 7)
check("기록 없는 기간 → 0건·비율 없음 (오류 없음)", empty["current"]["total"] == 0 and empty["flag_rate"] == [None, None])
check("14일 기간도 계산", audit_log.weekly_report("2026-11-03", 14)["range"] == ["2026-10-21", "2026-11-03"])

# ── 2. 흐린 인감 획 이어 붙이기 ──────────────────────────
img = Image.new("RGB", (200, 200), "white")
d = ImageDraw.Draw(img)
d.line([(20, 100), (100, 100)], fill=(220, 30, 30), width=4)      # 확실한 붉은 획
d.line([(100, 100), (180, 100)], fill=(225, 180, 180), width=4)   # 이어지는 연한 획 (JPEG·흐림으로 채도 떨어짐)
d.line([(20, 30), (180, 30)], fill=(225, 180, 180), width=4)      # 떨어져 있는 연한 붉은 얼룩
strong = seal.red_mask(img)
m = seal.ink(img)
check("기준 채도만: 연한 획은 빠짐", strong[100, 150] == False and strong[100, 50] == True)  # noqa: E712
check("이어 붙이기: 확실한 잉크 2px 안의 연한 픽셀은 잉크로, 멀리 뻗은 연한 획은 아님", m[100, 101] == True and m[100, 150] == False)  # noqa: E712
check("떨어져 있는 연한 붉은 얼룩은 붙지 않음", m[30, 100] == False)  # noqa: E712
config.SEAL_WEAK_SAT = 0
check("SEAL_WEAK_SAT=0 → 9주차 방식과 같음", np.array_equal(seal.ink(img), strong))
config.SEAL_WEAK_SAT = 40

se = DS / "seal_eval"
if (se / "queries/doc_ours_hanja_4.png").exists():
    reg = seal.ink_mask(seal.normalize(Image.open(se / "registry/AP-11_corporate_seal_hanja.png").convert("RGB")))
    for i, how in ((4, "축소"), (6, "스캔 흐림")):
        s = seal.find_seals(Image.open(se / f"queries/doc_ours_hanja_{i}.png").convert("RGB"))[0]
        v = seal.impression_score(seal.ink_mask(s["norm"]), reg)
        check(f"문서 속 한문 인감 ({how}) → 인영 일치도 ≥ SEAL_MATCH_TH", v >= config.SEAL_MATCH_TH, f"{v:.3f}")

print(f"\n{sum(results)}/{len(results)} 통과")
