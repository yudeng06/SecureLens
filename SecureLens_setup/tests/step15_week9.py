"""15단계: 9주차 기능 테스트 — 문서 속 인감 검출 · 인감 대조(한글·한문) · 임계값 근거 · 시나리오 설명서
실행: python tests/step15_week9.py
- 모델·DB 없이 실행 (OpenCV·Tesseract 없이도 되는 부분만). 데이터셋 파일은 읽기만 한다.
- 인감 평가 세트가 없으면 먼저: python data_gen/gen_seal_eval.py
"""
import _path  # noqa: F401

import sys
from pathlib import Path

from PIL import Image

import config
from ai import seal

DS = Path(config.BASE_DIR) / "dataset_hanbit"
SE = DS / "seal_eval"
results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(f"{'✅' if ok else '❌'} {name}" + (f"   ({detail})" if detail else ""))


def mask_of(path):
    s = seal.find_seals(Image.open(path))
    return seal.ink_mask(s[0]["norm"]) if s else None


# ── 1. 인감 검출 ──────────────────────────
found = {k: [len(seal.find_seals(Image.open(SE / f"queries/doc_{k}_{i}.png"))) for i in range(1, 7)]
         for k in ("ours_hangul", "ours_hanja", "other_hangul", "noseal", "redtext")}
check("문서 속 인감 (한글·한문·타사) 모두 1개씩 찾음",
      all(n == [1] * 6 for k, n in found.items() if k not in ("noseal", "redtext")), str(found))
check("인감 없는 서식 → 0개", found["noseal"] == [0] * 6)
check("붉은 제목·붉은 테두리 상자만 있는 서식 → 인감으로 오인 안 함", found["redtext"] == [0] * 6)
s = seal.find_seals(Image.open(DS / "registry/4_approval/AP-05_corporate_seal.png"))
check("등록 인감 이미지 → 인감 자산으로 인식 (면적 비율 ≥ SEAL_ASSET_MIN_AREA)",
      s and s[0]["area_ratio"] >= config.SEAL_ASSET_MIN_AREA, f"{s[0]['area_ratio']:.2f}" if s else "")
check("통장 사본의 작은 예금주 도장 → 인감 자산 아님",
      all(x["area_ratio"] < config.SEAL_ASSET_MIN_AREA for x in seal.find_seals(Image.open(DS / "registry/4_approval/AP-04_vendor_passbook_copy.png"))))

# ── 2. 인감 대조 ──────────────────────────
ap05, ap11 = mask_of(DS / "registry/4_approval/AP-05_corporate_seal.png"), mask_of(SE / "registry/AP-11_corporate_seal_hanja.png")
th = config.SEAL_MATCH_TH
ours = [seal.impression_score(mask_of(SE / f"queries/doc_ours_hangul_{i}.png"), ap05) for i in range(1, 7)]
other = [seal.impression_score(mask_of(SE / f"queries/doc_other_hangul_{i}.png"), ap05) for i in range(1, 7)]
check(f"문서 속 우리 한글 인감 6건 → 인감 대조 ≥ {th}", min(ours) >= th, f"최소 {min(ours):.3f}")
check(f"문서 속 타사 한글 인감 6건(모양 같음, 회사명만 다름) → < {th}", max(other) < th, f"최대 {max(other):.3f}")
alone = seal.impression_score(mask_of(DS / "queries/negative/hard/neg_other_company_seal.png"), ap05)
check("타사 인감 단독 이미지 → 기준 미만", alone < th, f"{alone:.3f}")
rot90 = seal.impression_score(mask_of(DS / "queries/positive/AP-05/AP-05__rotation_90.png"), ap05)
check("90° 돌린 우리 인감 → 기준 이상 (360° 회전 탐색)", rot90 >= th, f"{rot90:.3f}")
flip = seal.impression_score(mask_of(DS / "queries/positive/AP-05/AP-05__flip_h.png"), ap05)
check("좌우 반전된 우리 인감 → 기준 이상", flip >= th, f"{flip:.3f}")
hj = seal.impression_score(mask_of(SE / "queries/hanja_seal__rotation_15.png"), ap11)
hj_other = seal.impression_score(mask_of(SE / "queries/other_hanja_seal__rotation_15.png"), ap11)
check("한문 인감: 우리 것 ≥ 기준, 타사(新論電子) < 기준", hj >= th > hj_other, f"{hj:.3f} / {hj_other:.3f}")
check("한글 인감과 한문 인감은 서로 다른 인감", seal.impression_score(ap11, ap05) < th)

# ── 3. 임계값 근거 (단계 점수 경계는 정책표에서 유일) ──────────────────────────
sys.path.insert(0, str(Path(config.BASE_DIR) / "tools"))
import threshold_evidence as te  # noqa: E402

check("정책표 9칸을 모두 맞추는 정수 (경고, 차단) 기준 = (2, 4) 하나뿐", te.part_a([]) == [(2, 4)])

# ── 4. 시나리오 설명서 ──────────────────────────
readme = (DS / "scenarios/README.md")
check("반출 시나리오 설명서 존재 (tools/scenario_report.py)", readme.exists())
if readme.exists():
    t = readme.read_text(encoding="utf-8")
    check("설명서에 생성 방법·열 설명·정답 규칙·구성 표", all(k in t for k in ("## 3. 만든 방법", "## 2. 열 설명", "정책표", "### 의도 × 정답")))

print(f"\n{sum(results)}/{len(results)} 통과")
