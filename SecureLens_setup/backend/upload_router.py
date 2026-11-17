"""
12주차: 업로드 창 하나로 통합 — 파일 이름(확장자)만 보고 이미지 검사 / 문서 검사로 자동 분류한다.

직원은 "이미지인지 문서인지" 고르지 않는다. 업로드 창 하나에 무엇이든 올리면 여기서 갈라 준다.
- image    → pipeline.detect()      (CLIP + OCR + 인감 대조)
- document → pipeline.detect_file() (텍스트 추출 → 문장·표 칸·n-gram 비교)
- None     → 지원하지 않는 형식 (압축·암호·hwp·pptx 등은 v1.0 범위 밖 → 별첨 '추가 제안')
모델을 불러오지 않는 가벼운 모듈이라 화면·테스트 어디서든 import 해도 된다.
"""
from pathlib import Path

import config

IMAGE_EXTS = ["png", "jpg", "jpeg", "bmp", "webp"]
DOCUMENT_EXTS = list(config.DOC_UPLOAD_TYPES)
ALL_EXTS = IMAGE_EXTS + [e for e in DOCUMENT_EXTS if e not in IMAGE_EXTS]

# 지금 처리하지 않는 형식 — 화면 안내 문구와 발표 별첨에 같은 목록을 쓴다
OUT_OF_SCOPE = {
    "zip": "압축 파일", "7z": "압축 파일", "rar": "압축 파일", "egg": "압축 파일",
    "hwp": "한글 문서", "hwpx": "한글 문서", "pptx": "파워포인트", "ppt": "파워포인트",
    "doc": "구형 Word", "xls": "구형 Excel", "heic": "아이폰 사진(HEIC)", "gif": "GIF",
}


def kind_of(file_name: str) -> str | None:
    ext = Path(file_name or "").suffix.lower().lstrip(".")
    if ext in IMAGE_EXTS:
        return "image"
    if ext in DOCUMENT_EXTS:
        return "document"
    return None


def overall_decision(decisions: list[str | None]) -> str | None:
    """여러 파일을 한 번에 올렸을 때 전체 판정 (신호등).
    하나라도 차단 → 차단 / 차단 없이 경고가 있으면 → 경고 / 모두 안전 → 안전.
    검사하지 못한 파일(None: 열 수 없음·글자 없음·지원 안 함)은 '안전'으로 넘기지 않고 경고로 본다."""
    if not decisions:
        return None
    if "BLOCK" in decisions:
        return "BLOCK"
    if any(d != "ALLOW" for d in decisions):
        return "WARNING"
    return "ALLOW"


def label(kind: str | None) -> str:
    return {"image": "이미지 검사 (CLIP + OCR + 인감)", "document": "문서 검사 (텍스트 추출 → 비교)"}.get(
        kind, "지원하지 않는 형식")
