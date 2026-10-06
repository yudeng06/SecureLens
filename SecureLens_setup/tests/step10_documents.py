"""
10단계: 문서 파일(Word / 소스코드) 텍스트 탐지 통합 테스트
- 원본 docx·py 를 기밀로 등록 → dataset 의 변형본 + 직접 만든 우회 사례 + 무관 문서로 탐지
- 결과는 tests/results_documents.csv 로 저장
실행: python tests/step10_documents.py
"""
import _path  # noqa: F401

import pandas as pd

import config
from ai.document_parser import extract_text
from backend.pipeline import detect_file, register_file

DS = config.DATASET_DIR

# ── 1) 원본 등록 ──
ORIGINALS = [
    ("CONF-002", "3분기 내부업무보고서", "1급 기밀", "CONF-002_original.docx"),
    ("CONF-003", "스마트 재고관리 시스템 기술 사양서", "2급 기밀", "CONF-003_original.docx"),
    ("CONF-004", "팀 회의록", "2급 기밀", "CONF-004_original.docx"),
    ("CONF-005", "재고관리 로직 소스코드", "3급 기밀", "CONF-005_original.py"),
]
for doc_id, name, level, fn in ORIGINALS:
    r = register_file((DS / fn).read_bytes(), doc_id, name, level, fn)
    print(f"[등록] {doc_id} {r['file_type']:8s} {r['text_chars']:4d}자  {r['elapsed_sec']:.1f}s")

# ── 2) 양성: dataset 변형본 ──
cases = []  # (구분, 정답 문서, 설명, 파일명, 바이트)
VARIANTS = {"changevalue": "수치 변경", "partial": "일부만 발췌", "rewrite": "행/내용 재배치",
            "changefunction": "함수 수정", "delete": "코드 일부 삭제", "original": "원본 그대로"}
for doc_id, _, _, orig_fn in ORIGINALS:
    ext = orig_fn.rsplit(".", 1)[1]
    for f in sorted(DS.glob(f"{doc_id}_*.{ext}")):
        kind = f.stem.split("_", 1)[1]
        cases.append(("양성", doc_id, VARIANTS.get(kind, kind), f.name, f.read_bytes()))

# ── 3) 양성: 직원이 본문 일부를 복사·의역해서 새 파일로 만든 경우 ──
paraphrase = """3분기 부서 실적 정리 (내부용)
영업1팀은 지난 분기보다 매출이 8% 늘었고 거래처를 4곳 새로 확보했습니다.
고객지원팀은 CS 평균 응답 시간을 12% 줄였고 상담 인력 2명을 더 뽑았습니다.
총무팀은 2층 사무실 리모델링을 끝냈으며 예산을 3% 아꼈습니다.
협력업체 납기가 늦어져 재고가 부족한 문제가 있었고, 그룹웨어 서버는 이중화를 검토 중입니다."""
excerpt = DS / "CONF-003_original.docx"
excerpt_text = extract_text(excerpt.read_bytes(), excerpt.name)
excerpt_text = excerpt_text[len(excerpt_text) // 3: len(excerpt_text) // 3 + 200]
code_snippet = "\n".join((DS / "CONF-005_original.py").read_text(encoding="utf-8").splitlines()[20:45])
cases += [
    ("양성", "CONF-002", "의역해서 새로 작성", "paraphrase.txt", paraphrase.encode()),
    ("양성", "CONF-003", "본문 200자만 복사", "excerpt.txt", excerpt_text.encode()),
    ("양성", "CONF-005", "함수 25줄만 복사", "snippet.py", code_snippet.encode()),
]

# ── 4) 음성: 기밀과 무관한 문서 ──
negatives = {
    "점심 메뉴 공지.txt": "사내 식당 10월 점심 메뉴 안내\n월: 김치찌개, 화: 돈까스\n수: 비빔밥, 목: 짜장면, 금: 카레\n문의: 총무팀 내선 1234",
    "휴가 신청 안내.txt": "연차 휴가 신청은 그룹웨어 전자결재에서 3일 전까지 상신해 주세요. "
                     "반차는 오전·오후로 구분하며 팀장 승인 후 인사팀에서 최종 확인합니다.",
    "무관한 코드.py": "def fibonacci(n):\n    a, b = 0, 1\n    for _ in range(n):\n        a, b = b, a + b\n    return a\n\n"
                  "if __name__ == '__main__':\n    print([fibonacci(i) for i in range(10)])\n",
}
cases += [("음성", "-", "무관 문서", fn, t.encode()) for fn, t in negatives.items()]

# ── 5) 탐지 ──
rows = []
for kind, answer, desc, fn, data in cases:
    r = detect_file(data, fn)
    d = r["doc_detail"]
    matched = r["matched_metadata"]["document_id"] if r["matched"] else "-"
    rows.append({
        "구분": kind, "정답": answer, "테스트": desc, "파일": fn, "매칭": matched,
        "임베딩": round(d["embedding"], 3) if d else None,
        "n-gram": round(d["ngram"], 3) if d else None,
        "문서유사도": round(r["doc_similarity"], 3), "판정": r["similarity_decision"],
    })
    print(rows[-1])

df = pd.DataFrame(rows)
out = config.BASE_DIR / "tests" / "results_documents.csv"
df.to_csv(out, index=False, encoding="utf-8-sig")

pos, neg = df[df["구분"] == "양성"], df[df["구분"] == "음성"]
print(f"\n양성 {len(pos)}건: BLOCK {sum(pos['판정'] == 'BLOCK')} / WARNING {sum(pos['판정'] == 'WARNING')} / "
      f"미탐(ALLOW) {sum(pos['판정'] == 'ALLOW')} · 원본 매칭 정확 {sum(pos['정답'] == pos['매칭'])}/{len(pos)}")
print(f"음성 {len(neg)}건: ALLOW {sum(neg['판정'] == 'ALLOW')} / 오탐 {sum(neg['판정'] != 'ALLOW')}")
print(f"저장: {out}")
