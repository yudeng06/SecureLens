"""13단계: 7주차 남은 미탐 개선 테스트 — 모니터 촬영 원근 보정 · 개인정보 1건 발췌(식별값 일치)
실행: python tests/step13_week7_misses.py
- 모델·DB 없이 실행 (OpenCV·정규식만 사용). 데이터셋 파일은 읽기만 한다.
"""
import _path  # noqa: F401

from pathlib import Path

import numpy as np
from PIL import Image

import config
from ai import rectify
from backend import similarity

DS = Path(config.BASE_DIR) / "dataset_hanbit"
results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(f"{'✅' if ok else '❌'} {name}" + (f"   ({detail})" if detail else ""))


# ── 1. 원근 보정 ──────────────────────────
photo = Image.open(DS / "queries/positive/BP-01/BP-01__photo_of_screen.jpg").convert("RGB")
r = rectify.rectify(photo)
check("모니터 촬영본 → 문서 영역 보정", r is not None, f"{photo.size} → {r.size if r else None}")
if r is not None:
    border = np.asarray(r.convert("L"))[:10].mean()
    check("보정본 가장자리에 어두운 배경이 남지 않음", border > 150, f"윗줄 평균 밝기 {border:.0f}")
check("빈 흰 이미지 → 보정 안 함", rectify.rectify(Image.new("RGB", (800, 1000), "white")) is None)
page = Image.new("RGB", (800, 1000), (40, 40, 40))
page.paste(Image.new("RGB", (790, 990), "white"), (5, 5))
check("거의 전체가 문서인 캡처 → 보정 안 함", rectify.rectify(page) is None)

# ── 2. 식별값 추출 ──────────────────────────
t = ("회원ID hbm101099, 생년월일 2003-05-05, 휴대폰 010-0784-8915, 이메일 user0157@mail.example, "
     "주민등록번호 810723-2071265, 계좌 961-337484-89-952, 사업자 299-24-86422, 접수번호 CS-2609-0071")
ids = similarity.identifiers(t)
check("회원ID·전화·이메일·주민번호·계좌·사업자·접수번호 추출",
      {"hbm101099", "010-0784-8915", "user0157@mail.example", "810723-2071265", "961-337484-89-952",
       "299-24-86422", "cs-2609-0071"} <= ids, f"{len(ids)}개")
check("날짜는 식별값으로 보지 않음", "2003-05-05" not in ids)
check("한글 라벨이 붙지 않음 (이메일user… 아님)", not any(i.startswith("이메일") for i in ids))

# ── 3. 식별값 일치 ──────────────────────────
docs = {"CM-02": "회원ID,휴대폰,이메일\nhbm101099,010-0784-8915,user0157@mail.example\nhbm100001,010-0000-0001,a@b.example",
        "WR-06": "접수번호,회원ID,연락처\nCS-2609-0071,hbm101099,010-0784-8915",
        "AP-01": "대표 010-5555-1234", "AP-02": "대표 010-5555-1234", "AP-03": "대표 010-5555-1234"}
m = similarity.identifier_match("회원ID hbm101099, 휴대폰 010-0784-8915, 이메일 user0157@mail.example", docs)
check("고객 1명 발췌 → 고객 명부(CM-02) 매칭 (2개 문서에 있는 값도 셈)", m and m["document_id"] == "CM-02"
      and len(m["matched"]) == 3, str(m))
m = similarity.identifier_match("접수번호 CS-2609-0071 회원ID hbm101099 연락처 010-0784-8915", docs)
check("CS 접수 1건 발췌 → CS 대장(WR-06) 매칭", m and m["document_id"] == "WR-06", str(m))
check("3개 이상 문서에 있는 흔한 값(대표번호)은 무시",
      similarity.identifier_match("문의 010-5555-1234, 메일 nobody@x.example", docs) is None)
check("식별값 없는 문장 → 없음", similarity.identifier_match("성명 정도윤, 경력 14년", docs) is None)

print(f"\n{sum(results)}/{len(results)} 통과")
raise SystemExit(0 if all(results) else 1)
