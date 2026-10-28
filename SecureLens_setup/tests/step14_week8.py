"""14단계: 8주차 기능 테스트 — 캡처 안 이미지 영역 · 글자 겹침 후보 · 표 칸 일치 · 결과 캐시 · 보안팀 현황 리포트
실행: python tests/step14_week8.py
- 모델·DB 없이 실행 (OpenCV·정규식·가상의 로그만 사용). 데이터셋 파일은 읽기만 하고, 감사 로그는 임시 폴더에 만든다.
"""
import _path  # noqa: F401

import json
import tempfile
from pathlib import Path

from PIL import Image

import config

_tmp = Path(tempfile.mkdtemp(prefix="securelens_step14_"))
config.AUDIT_LOG_PATH = _tmp / "audit_log.jsonl"

from ai import embedded  # noqa: E402
from backend import audit_log, pipeline, similarity  # noqa: E402

DS = Path(config.BASE_DIR) / "dataset_hanbit"
results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(f"{'✅' if ok else '❌'} {name}" + (f"   ({detail})" if detail else ""))


# ── 1. 메신저 캡처 안 이미지 영역 ──────────────────────────
for aid in ("BP-06", "PR-09", "BP-04"):
    cap = Image.open(DS / f"queries/positive/{aid}/{aid}__messenger_capture.png").convert("RGB")
    box = embedded.find_box(cap)
    check(f"{aid} 메신저 캡처 → 공유 이미지 영역 찾음 (말풍선과 분리)",
          box is not None and box[1] > 150 and (box[2] - box[0]) * (box[3] - box[1]) < 0.85 * cap.size[0] * cap.size[1],
          str(box))
check("원본 이미지(전체가 내용) → 자르지 않음",
      embedded.crop(Image.open(DS / "registry/1_business_plan/BP-06_hbvision_concept_art.png").convert("RGB")) is None)
check("빈 단색 이미지 → 자르지 않음", embedded.crop(Image.new("RGB", (1200, 900), (186, 206, 224))) is None)
from ai import rectify  # noqa: E402
check("모니터 촬영본 → 원근 보정이 맡음 (파이프라인은 보정 영역이 있으면 잘라내기 생략)",
      rectify.rectify(Image.open(DS / "queries/positive/BP-01/BP-01__photo_of_screen.jpg").convert("RGB")) is not None)

# ── 2. 글자 겹침 후보 ──────────────────────────
texts = {"PR-07": "3. 실험 결과 데이터 건수 정확도 재현율 이천센터 A동 실운영 184,220 97.2% 95.8% 야간 저조도 21,470",
         "BP-07": "사업 계획 개요 매출 목표 2027년 시장 점유율",
         "WR-06": "접수번호 회원ID 연락처"}
q = '데이터,건수,정확도,재현율\n이천센터 A동 실운영,"184,220",97.2%,95.8%'
check("숫자 표 발췌 → 원본(PR-07)을 후보에 추가",
      similarity.ngram_candidates(q, texts, strip=similarity.DOC_STRIP)[:1] == ["PR-07"])
check("겹치는 글자가 없는 문서는 후보에 안 넣음",
      similarity.ngram_candidates("완전히 다른 내용의 회의록 초안입니다 참석자", texts) == [])

# ── 3. 표 칸 일치 ──────────────────────────
staff = ("성명,소속,직급\n윤은원,플랫폼개발팀,대리\n정도윤,플랫폼개발팀,팀장\n한소영,재무회계팀,과장\n"
         "권영훈,물류운영팀,차장\n위유나,플랫폼개발팀,사원\n조승현,하드웨어설계팀,대리")
docs = {"PR-08": staff, "BP-03": "윤은원 정도윤 조직도", "WR-01": "윤은원 주간보고", "CM-02": "고객 명부"}
m = similarity.cell_match("성명\n윤은원\n정도윤\n한소영\n권영훈\n위유나\n조승현", docs)
check("이름 열만 발췌 → PR-08 칸 5개 이상 일치 (3개 문서에 있는 이름은 제외)",
      m and m["document_id"] == "PR-08" and m["matched"] == 5, str(m))
m = similarity.cell_match("성명,부서\n설유나,구매팀\n박하은,생산팀\n위수아,생산팀", docs)
check("다른 회사 명부 → 일치 없음", m is None, str(m))
check("머리글·1글자·짧은 숫자 칸은 비교 안 함",
      similarity.table_cells("성명,점수,등급\n홍길동,95,A\n") == ["홍길동"])

# ── 4. 같은 파일 결과 캐시 ──────────────────────────
pipeline.db.registry_version = lambda: ("v1",)
k1 = pipeline._cache_key("file", b"abc", ".csv")
check("같은 파일·같은 등록 상태 → 같은 키", k1 == pipeline._cache_key("file", b"abc", ".csv"))
check("다른 파일 → 다른 키", k1 != pipeline._cache_key("file", b"abd", ".csv"))
check("원본 바이트 없음 → 캐시 안 함", pipeline._cache_key("image", None, True) is None)
pipeline.db.registry_version = lambda: ("v2",)
check("기밀 등록이 바뀜 → 다른 키 (캐시 무효)", k1 != pipeline._cache_key("file", b"abc", ".csv"))

# ── 5. 보안팀 현황 리포트 ──────────────────────────
rows = [
    ("2026-10-26T09:00:00", "HB01", "전략기획실", "BLOCK", "BP-01", "aa", "외부메신저"),
    ("2026-10-26T09:05:00", "HB01", "전략기획실", "BLOCK", "BP-01", "aa", "외부메신저"),
    ("2026-10-26T10:00:00", "HB02", "물류운영팀", "WARNING", "PR-07", "bb", "사내메일"),
    ("2026-10-27T11:00:00", "HB03", "물류운영팀", "ALLOW", None, "cc", "사내메일"),
    ("2026-10-27T12:00:00", "HB04", "재무회계팀", "BLOCK", "AP-04", "dd", "USB"),
]
with open(config.AUDIT_LOG_PATH, "w", encoding="utf-8") as f:
    for t, u, d, dec, a, h, ch in rows:
        f.write(json.dumps({"log_id": t[-8:], "time": t, "user_id": u, "department": d, "decision": dec,
                            "asset_id": a, "asset_name": a and f"{a} 자산", "sha256": h * 32, "channel": ch,
                            "override": "극비×비허가 → 차단" if a == "AP-04" else None}, ensure_ascii=False) + "\n")
rep = audit_log.report()
check("전체·판정별 건수", rep["total"] == 5 and rep["counts"] == {"BLOCK": 3, "WARNING": 1, "ALLOW": 1}, str(rep["counts"]))
check("기간 = 가장 이른 날 ~ 가장 늦은 날", rep["period"] == ["2026-10-26", "2026-10-27"], str(rep["period"]))
check("부서별: 차단 많은 부서가 위", rep["by_department"][0]["key"] == "전략기획실"
      and rep["by_department"][0]["BLOCK"] == 2, str(rep["by_department"][:2]))
check("자산별: 차단·경고 건만 (안전 건의 빈 자산 제외)", [g["key"] for g in rep["by_asset"]] == ["BP-01", "AP-04", "PR-07"],
      str([g["key"] for g in rep["by_asset"]]))
check("같은 사용자가 같은 파일을 2번 → 반복 시도", rep["repeat_attempts"] == [{"user_id": "HB01", "sha256": "a" * 12, "count": 2}],
      str(rep["repeat_attempts"]))
check("날짜별 추이 (오래된 날부터)", [g["key"] for g in rep["by_day"]] == ["2026-10-26", "2026-10-27"])
check("since 이후만 집계", audit_log.report(since="2026-10-27")["total"] == 2)
md = audit_log.report_markdown(rep)
check("Markdown 리포트에 부서·자산 표와 강제 규칙", "## 부서별" in md and "| BP-01 | BP-01 자산 | 2 |" in md
      and "극비×비허가" in md)
check("리포트에 파일 해시 전체·원문이 없음 (앞 12자리만)", "a" * 13 not in md)

print(f"\n{sum(results)}/{len(results)} 통과")
