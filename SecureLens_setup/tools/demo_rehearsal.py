"""
시연 리허설 (10주차, 시연 중심 발표 준비) — 실제 앱 DB(database/chroma_db)로 시연 파일을 미리 판정해 예상 결과표를 만든다.

- 앱에는 시연 전용 화면을 두지 않는다 (7주차 시연 탭은 10-13 삭제). 발표 때는 관리자 '이미지 업로드'·'문서 업로드'에서
  '검사 대상 사용자'를 바꿔 가며 같은 파일을 올리면 이 표와 같은 결과가 나와야 한다.
- 판정은 실제 모델이 계산한 값이며, 감사 로그는 임시 파일에 남겨 실제 감사 로그를 건드리지 않는다.
- 같은 파일의 두 번째 사용자부터는 pipeline.reassess (유사도는 그대로, 리스크만 다시 계산) — 앱의 결과 캐시와 같은 동작.

실행: python tools/demo_rehearsal.py [--out 결과.md]   (먼저 python tools/demo_setup.py 로 DB 준비)
"""
from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import config  # noqa: E402

config.AUDIT_LOG_PATH = Path(tempfile.mkdtemp(prefix="securelens_rehearsal_")) / "audit_log.jsonl"

from backend import pipeline, risk_engine  # noqa: E402
from database import chroma_manager as db  # noqa: E402

DS = ROOT / "dataset_hanbit"
IMG_EXT = (".png", ".jpg", ".jpeg", ".bmp", ".webp")
LABEL = {"BLOCK": "차단", "WARNING": "경고", "ALLOW": "안전"}

# (제목, 파일, 원본 자산, 권한 종류들, 한 줄 설명)
SCENARIOS = [
    ("① 같은 파일, 다른 사람", "queries/positive/CM-01/CM-01__format_xlsx.xlsx", "CM-01", ["허가", "부분허가", "비허가"],
     "극비 인사 명부를 엑셀로 변환. 유사도는 같아도 권한에 따라 판정이 달라짐"),
    ("①-2 같은 명부를 화면 캡처", "queries/positive/CM-01/CM-01__screenshot.png", "CM-01", ["허가", "비허가"],
     "v0.3: 문서를 이미지로 바꾼 것 자체가 우회 흔적(E) → 허가자도 차단"),
    ("② 90° 회전", "queries/positive/AP-10/AP-10__rotation_90.png", "AP-10", ["비허가"], "회전해도 원본을 찾음"),
    ("③ 메신저 대화창 캡처", "queries/positive/AP-06/AP-06__messenger_capture.png", "AP-06", ["부분허가", "비허가"],
     "8주차: 캡처 안 이미지 영역을 잘라 비교"),
    ("④ 문서 속 한글 인감", "seal_eval/queries/doc_ours_hangul_1.png", "AP-05", ["비허가"], "9주차: 문서에 찍힌 우리 인감"),
    ("⑤ 문서 속 한문 인감 (스캔 흐림)", "seal_eval/queries/doc_ours_hanja_6.png", "AP-11", ["비허가"],
     "10주차: 흐린 한문 인감 획 보정"),
    ("⑥ 다른 회사 한문 인감이 찍힌 문서", "seal_eval/queries/doc_other_hanja_1.png", None, ["비허가"], "오탐 방지: 인영 불일치"),
    ("⑦ 엑셀로 형식 변환", "queries/positive/AP-08/AP-08__format_xlsx.xlsx", "AP-08", ["비허가"], "형식을 바꿔도 글자 조각으로 탐지"),
    ("⑧ 주석 지운 코드", "queries/positive/PR-05/PR-05__strip_comments.java", "PR-05", ["허가", "비허가"],
     "담당 개발자 vs 타 부서"),
    ("⑨ 회사 표준 빈 양식", "queries/negative/hard/NEG__proposal_template_blank_screenshot.png", None, ["비허가"],
     "공개 양식 화이트리스트"),
    ("⑩ 무관 파일 (주차 안내문)", "queries/negative/easy/NEG__parking_notice.txt", None, ["비허가"], "그대로 통과"),
]


def pick_user(asset_id: str | None, perm: str) -> str | None:
    """자산의 허용 부서·역할 기준으로 권한이 perm 인 직원 1명 (관리자 부서 제외). 무관 파일이면 첫 직원."""
    users = {k: u for k, u in risk_engine.users().items() if u["department"] not in config.ADMIN_DEPARTMENTS}
    meta = risk_engine._asset_meta().get(asset_id or "")
    if not meta:
        return next(iter(users), None)
    for uid, u in users.items():
        dept_ok = u["department"] in meta["allowed_departments"] or u["department"] == meta["department"]
        role_ok = u["role"] in meta["allowed_roles"]
        p = "허가" if dept_ok and role_ok else ("부분허가" if dept_ok or role_ok else "비허가")
        if p == perm:
            return uid
    return None


def run() -> list[dict]:
    rows = []
    for title, f, asset, perms, point in SCENARIOS:
        p = DS / f
        if not p.exists():
            rows.append({"title": title, "file": f, "error": "파일 없음"})
            continue
        data = p.read_bytes()
        first = None
        for perm in perms:
            uid = pick_user(asset, perm)
            t0 = time.perf_counter()
            if first is None:
                first = (pipeline.detect(Image.open(p).convert("RGB"), user_id=uid, file_name=p.name, data=data, channel="리허설")
                         if p.suffix.lower() in IMG_EXT else pipeline.detect_file(data, p.name, user_id=uid, channel="리허설"))
                r = first
            else:
                r = pipeline.reassess(first, uid, p.name, data, "리허설")
            u = risk_engine.users().get(uid or "", {})
            top = (r.get("matched_metadata") or {}).get("document_id", "").split("#")[0]
            rows.append({"title": title, "file": f, "point": point, "perm": perm, "user": uid,
                         "who": f"{u.get('성명', '미식별')} · {u.get('department', '-')} · {u.get('role', '-')}",
                         "decision": r["decision"], "R": (r.get("risk") or {}).get("risk"), "top": top or "-",
                         "expect_asset": asset, "sim": r.get("final_similarity"),
                         "rule": (r.get("score_method") or "")[:60], "sec": time.perf_counter() - t0})
            print(f"{title:28s} {perm:4s} {LABEL[r['decision']]:2s} R={rows[-1]['R']} 매칭 {top or '-'} "
                  f"({rows[-1]['sec']:.1f}s)", flush=True)
    return rows


def markdown(rows: list[dict]) -> str:
    lines = [f"| 시나리오 | 파일 | 검사 대상 사용자 (권한) | 판정 | R | 매칭 자산 | 시간 |", "|---|---|---|---|---:|---|---:|"]
    for r in rows:
        if "error" in r:
            lines.append(f"| {r['title']} | `{r['file']}` | - | {r['error']} | | | |")
            continue
        ok = "" if r["expect_asset"] in (None, r["top"]) or r["decision"] == "ALLOW" else " ⚠ 다른 자산"
        lines.append(f"| {r['title']} | `{Path(r['file']).name}` | {r['who']} ({r['perm']}) | **{LABEL[r['decision']]}** | "
                     f"{'-' if r['R'] is None else round(r['R'], 1)} | {r['top']}{ok} | {r['sec']:.1f}s |")
    return "\n".join(lines)


def main():
    if not db.list_documents():
        sys.exit("등록된 기밀 자산이 없습니다 → 먼저 python tools/demo_setup.py")
    rows = run()
    md = markdown(rows)
    print("\n" + md)
    if "--out" in sys.argv:
        out = Path(sys.argv[sys.argv.index("--out") + 1])
        out.write_text(md + "\n", encoding="utf-8")
        print(f"\n저장: {out}")


if __name__ == "__main__":
    main()
