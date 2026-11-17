"""18단계: 12주차 테스트 — 업로드 창 통합 (확장자 자동 분류)
실행: python tests/step18_week12.py          (분류 규칙 + 화면 구조, 모델 없이 수 초)
      python tests/step18_week12.py --full   (+ 실제 검사: 분류된 경로로 등록 원본을 검사하면 비허가자는 차단, 모델 로딩 필요)
- 실제 감사 로그를 더럽히지 않도록 --full 은 임시 로그 경로를 쓴다.
"""
import _path  # noqa: F401

import ast
import sys
import tempfile
from pathlib import Path

import config
from backend import upload_router as ur

ROOT = Path(config.BASE_DIR)
results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(f"{'✅' if ok else '❌'} {name}" + (f"   ({detail})" if detail else ""))


# ── 1. 분류 규칙 ──
check("png → image", ur.kind_of("캡처.PNG") == "image")
check("jpeg → image", ur.kind_of("a.b.jpeg") == "image")
check("docx → document", ur.kind_of("품의서.docx") == "document")
check("xlsx · pdf · py · csv → document", all(ur.kind_of(f"x.{e}") == "document" for e in ("xlsx", "pdf", "py", "csv")))
check("zip · hwp · pptx → 지원 안 함", all(ur.kind_of(f"x.{e}") is None for e in ("zip", "hwp", "pptx")))
check("확장자 없음 · 빈 이름 → 지원 안 함", ur.kind_of("README") is None and ur.kind_of("") is None)
check("이미지·문서 확장자가 겹치지 않음", not set(ur.IMAGE_EXTS) & set(ur.DOCUMENT_EXTS))
check("통합 창이 기존 두 창의 형식을 모두 받음",
      set(ur.ALL_EXTS) == set(ur.IMAGE_EXTS) | set(config.DOC_UPLOAD_TYPES), f"{len(ur.ALL_EXTS)}종")
check("범위 밖 형식은 통합 창이 받지 않음", not set(ur.OUT_OF_SCOPE) & set(ur.ALL_EXTS),
      ", ".join(sorted(ur.OUT_OF_SCOPE)))

# ── 2. 화면 구조 (app.py 정적 점검) ──
src = (ROOT / "frontend" / "app.py").read_text(encoding="utf-8")
funcs = {n.name for n in ast.walk(ast.parse(src)) if isinstance(n, ast.FunctionDef)}
check("page_upload 하나로 통합, 옛 이미지/문서 업로드 함수 없음",
      "page_upload" in funcs and not {"page_upload_image", "page_upload_file"} & funcs)
check("직원·관리자 메뉴에 '파일 업로드' 하나", src.count('title="파일 업로드"') == 2
      and 'title="이미지 업로드"' not in src and 'title="문서 업로드"' not in src)

check("업로드 창이 여러 파일을 한 번에 받음", "accept_multiple_files=True" in src)

# ── 2-1. 여러 파일 전체 판정 (신호등) ──
od = ur.overall_decision
check("하나라도 차단 → 차단", od(["ALLOW", "BLOCK", "WARNING"]) == "BLOCK" and od(["BLOCK"]) == "BLOCK")
check("차단 없이 경고 있음 → 경고", od(["ALLOW", "WARNING", "ALLOW"]) == "WARNING")
check("모두 안전 → 안전", od(["ALLOW", "ALLOW"]) == "ALLOW")
check("검사 못 한 파일은 안전으로 넘기지 않음 → 경고", od(["ALLOW", None]) == "WARNING" and od([None, "BLOCK"]) == "BLOCK")
check("파일 없음 → 판정 없음", od([]) is None)

# ── 3. 열 수 없는 문서 → 화면 오류 대신 안내 (ValueError) ──
import io  # noqa: E402

from pypdf import PdfWriter  # noqa: E402

from ai import document_parser as dp  # noqa: E402


def pdf_bytes(password=None):
    w = PdfWriter()
    w.add_blank_page(width=200, height=200)
    if password:
        w.encrypt(password)
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


def raises_msg(data, name, msg):
    try:
        dp.extract_text(data, name)
    except ValueError as e:
        return str(e) == msg
    return False


check("암호 걸린 Office 문서(OLE 컨테이너) → 안내", raises_msg(b"\xd0\xcf\x11\xe0" + b"0" * 600, "급여.docx", dp.UNREADABLE_MSG))
check("손상된 엑셀 → 안내", raises_msg(b"not a zip", "명부.xlsx", dp.UNREADABLE_MSG))
check("암호 걸린 PDF → 안내", raises_msg(pdf_bytes("pw1234"), "견적서.pdf", dp.UNREADABLE_MSG))
check("글자 없는 PDF(스캔본 가정)는 텍스트 빈 값", dp.extract_text(pdf_bytes(), "scan.pdf").strip() == "")

# ── 4. 실제 검사 (선택) ──
if "--full" in sys.argv:
    import io

    from PIL import Image

    from backend import pipeline

    config.AUDIT_LOG_PATH = Path(tempfile.mkdtemp()) / "audit_log.jsonl"  # 실제 감사 로그 보호
    reg = ROOT / "dataset_hanbit" / "registry"
    samples = [reg / "_page_images" / "AP-01.png", reg / "4_approval" / "AP-01_HBS-320_2차_양산_금형_및_사출_외주_계약_품의서.docx"]
    for f in samples:
        data, kind = f.read_bytes(), ur.kind_of(f.name)
        if kind == "image":
            res = pipeline.detect(Image.open(io.BytesIO(data)).convert("RGB"), user_id="HB2017002", file_name=f.name, data=data)
        else:
            res = pipeline.detect_file(data, f.name, user_id="HB2017002")
        check(f"{f.suffix} → {kind} 경로로 검사, 등록 원본이라 차단", res["decision"] == "BLOCK", res["decision"])
    try:
        pipeline.detect_file(pdf_bytes(), "scan.pdf", user_id="HB2017002")
        check("글자 없는 PDF → '안전'으로 통과시키지 않고 안내", False, "판정이 나옴")
    except ValueError as e:
        check("글자 없는 PDF → '안전'으로 통과시키지 않고 안내", str(e) == dp.NO_TEXT_MSG)

print(f"\n{sum(results)}/{len(results)} 통과")
sys.exit(0 if all(results) else 1)
