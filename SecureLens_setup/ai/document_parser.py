"""
문서 파일 텍스트 추출 모듈 (Word / Excel / PDF / 소스코드·텍스트)

- 이미지가 아닌 첨부파일은 CLIP·OCR 대신 '파일 안의 텍스트'를 직접 꺼내 비교한다.
- .docx 는 본문 문단과 표를 문서 순서대로 읽는다. (표 안의 수치가 기밀인 경우가 많음)
- .xlsx 는 모든 시트의 셀 값을 행 단위로 읽는다. (.docx 표와 같은 "a | b | c" 형식 → n-gram 비교가 일관됨)
- 문서 안에 삽입된 그림은 현재 읽지 않는다. (필요하면 이미지 탐지 경로로 별도 검사)
"""
from __future__ import annotations

import datetime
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


def _cell_str(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))  # 엑셀이 정수를 1234.0 으로 돌려주는 경우 → 원문(csv/docx)과 같은 "1234"
    if isinstance(v, datetime.datetime) and v.time() == datetime.time(0):
        return v.date().isoformat()  # 날짜 셀 "2020-08-27 00:00:00" → "2020-08-27"
    return str(v).strip()


def _xlsx_text(data: bytes) -> str:
    from openpyxl import load_workbook

    # data_only=True: 수식 대신 마지막으로 계산·저장된 값을 읽음
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    lines = []
    for ws in wb.worksheets:
        for row in ws.iter_rows(values_only=True):
            cells = [_cell_str(v) for v in row]
            while cells and not cells[-1]:
                cells.pop()
            if any(cells):
                lines.append(" | ".join(cells))
    wb.close()
    return "\n".join(lines)


UNREADABLE_MSG = ("파일을 열 수 없습니다 — 암호가 걸렸거나 손상된 파일일 수 있습니다. "
                  "검사하지 못한 파일은 외부로 보내기 전에 보안팀 확인이 필요합니다.")
NO_TEXT_MSG = ("문서에서 글자를 찾지 못했습니다 — 스캔본이나 이미지만 들어 있는 문서는 아직 검사하지 못합니다. "
               "외부로 보내기 전에 보안팀 확인이 필요합니다.")


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted and not reader.decrypt(""):
        raise ValueError("encrypted pdf")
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
    if ext in (".docx", ".xlsx", ".pdf"):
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
    try:
        if ext == ".docx":
            return _docx_text(data)
        if ext == ".xlsx":
            return _xlsx_text(data)
        if ext == ".pdf":
            return _pdf_text(data)
    except Exception as e:  # 12주차: 암호 걸린 Office(OLE 컨테이너) · 암호 PDF · 손상 파일 → 화면 오류 대신 안내
        raise ValueError(UNREADABLE_MSG) from e
    return _plain_text(data)
