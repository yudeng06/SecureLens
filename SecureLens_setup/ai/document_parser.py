"""
문서 파일 텍스트 추출 모듈 (Word / PDF / 소스코드·텍스트)

- 이미지가 아닌 첨부파일은 CLIP·OCR 대신 '파일 안의 텍스트'를 직접 꺼내 비교한다.
- .docx 는 본문 문단과 표를 문서 순서대로 읽는다. (표 안의 수치가 기밀인 경우가 많음)
- 문서 안에 삽입된 그림은 현재 읽지 않는다. (필요하면 이미지 탐지 경로로 별도 검사)
"""
from __future__ import annotations

import io
from pathlib import Path

import config


def _docx_text(data: bytes) -> str:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    d = docx.Document(io.BytesIO(data))
    lines = []
    for el in d.element.body.iterchildren():
        if el.tag.endswith("}p"):
            lines.append(Paragraph(el, d).text)
        elif el.tag.endswith("}tbl"):
            for row in Table(el, d).rows:
                lines.append(" | ".join(c.text.strip() for c in row.cells))
    return "\n".join(line for line in lines if line.strip())


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    return "\n".join((p.extract_text() or "") for p in reader.pages).strip()


def _plain_text(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp949"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="ignore")


def file_type(file_name: str) -> str:
    """확장자로 문서 종류 판별: document / code / text. 지원하지 않으면 ValueError."""
    ext = Path(file_name).suffix.lower()
    if ext in (".docx", ".pdf"):
        return "document"
    if ext in config.CODE_EXTENSIONS:
        return "code"
    if ext in config.TEXT_EXTENSIONS:
        return "text"
    raise ValueError(f"지원하지 않는 파일 형식입니다: {ext or '(확장자 없음)'}")


def extract_text(data: bytes, file_name: str) -> str:
    """파일 바이트 → 텍스트."""
    ext = Path(file_name).suffix.lower()
    file_type(file_name)  # 지원 형식 검사
    if ext == ".docx":
        return _docx_text(data)
    if ext == ".pdf":
        return _pdf_text(data)
    return _plain_text(data)
