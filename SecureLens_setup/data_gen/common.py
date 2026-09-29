"""
(주)한빛테크 가상 데이터셋 생성기 - 공통 모듈
- 회사 설정(세계관), 가상 개인정보 생성 규칙, 문서 렌더러(docx/pdf/txt/png)를 모아 둔다.
- 모든 값은 가상이며, 실존 인물·기업·계좌와 겹치지 않도록 아래 규칙을 따른다.
    * 휴대폰: 010-0XXX-XXXX (국번 첫자리 0 → 실제로 개통되지 않는 대역)
    * 주민등록번호: 형식만 맞추고 검증번호(마지막 자리)를 일부러 틀리게 생성
    * 사업자등록번호: 형식만 맞추고 검증번호를 일부러 틀리게 생성
    * 은행: 가상 은행명(새빛은행·한결은행·누리은행) 사용
    * 이메일/도메인: 예약 도메인 .example 사용
"""
from __future__ import annotations

import platform
import random
import re
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

# ──────────────────────────────────────────────
# 경로 / 시드
# ──────────────────────────────────────────────
ROOT = Path(__file__).resolve().parent.parent          # SecureLens_setup/
OUT = ROOT / "dataset_hanbit"
REGISTRY = OUT / "registry"          # 기밀 원본 (벡터 스토어 사전 등록 대상)
QUERIES = OUT / "queries"            # 업로드 테스트 (변형본=양성, 무관/공개=음성)
POLICY = OUT / "policy"              # 사용자·보안등급·채널 정책 데이터
SCENARIOS = OUT / "scenarios"        # 리스크 스코어링용 반출 요청 로그
MANIFEST = OUT / "manifest"
LEGACY_DATASET = ROOT / "dataset"    # 1~5주차 데이터 (CONF-001~005)

SEED = 20260929

# 폰트: macOS / Windows 자동 선택 (폰트가 다르면 이미지 픽셀이 조금 달라지지만 내용·수치는 동일)
IS_WINDOWS = platform.system() == "Windows"
if IS_WINDOWS:
    FONT_KR, FONT_KR_BOLD = r"C:\Windows\Fonts\malgun.ttf", r"C:\Windows\Fonts\malgunbd.ttf"
    FONT_CODE = r"C:\Windows\Fonts\consola.ttf"
    FONT_PDF = r"C:\Windows\Fonts\malgun.ttf"
else:
    FONT_KR = FONT_KR_BOLD = "/System/Library/Fonts/AppleSDGothicNeo.ttc"   # index 0 Regular / 6 Bold
    FONT_CODE = str(Path.home() / "Library/Fonts/D2Coding-Ver1.3.2-20180524-all.ttc")
    FONT_PDF = "/Library/Fonts/Arial Unicode.ttf"                           # reportlab 은 TrueType 필요


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    if IS_WINDOWS:
        return ImageFont.truetype(FONT_KR_BOLD if bold else FONT_KR, size)
    return ImageFont.truetype(FONT_KR, size, index=6 if bold else 0)


def code_font(size: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(FONT_CODE, size)
    except OSError:
        return font(size)


# ──────────────────────────────────────────────
# 회사 세계관 (모든 문서가 같은 수치를 참조하도록 한 곳에 모음)
# ──────────────────────────────────────────────
COMPANY = {
    "name": "(주)한빛테크",
    "name_en": "Hanbit Tech Co., Ltd.",
    "ceo": "박한결",
    "founded": "2015-03-02",
    "hq": "서울특별시 금천구 가산디지털1로 000 한빛타워 8~10층 (가상 주소)",
    "center": "경기도 이천시 마장면 물류로 000 한빛 이천 풀필먼트센터 (가상 주소)",
    "domain": "hanbittech.example",
    "biz_no": "000-81-12340",
    "employees": 128,
    "revenue_2025": 412,        # 억원
    "revenue_2026e": 486,
    "business": [
        "한빛몰: 생활가전·리빙 카테고리 온라인 쇼핑몰 (회원 42만 명)",
        "한빛 풀필먼트: 이천 물류센터 기반 3PL 물류 대행 (입점사 63곳)",
        "HB-WMS: 스마트 재고관리 시스템 (SaaS / 온프레미스, 고객사 27곳)",
        "HBS-320: 무선 핸드헬드 바코드 스캐너 (자체 설계, 사출·조립 외주)",
    ],
    "secret_project": "프로젝트 새벽별(DAWNSTAR): AI 비전 입고 검수 솔루션 HB-Vision",
}

DEPARTMENTS = {
    "전략기획실": "STR", "경영지원팀": "MGT", "재무회계팀": "FIN", "총무팀": "GA",
    "영업1팀": "SL1", "영업2팀": "SL2", "마케팅팀": "MKT", "고객지원팀": "CS",
    "물류운영팀": "LOG", "플랫폼개발팀": "DEV", "하드웨어설계팀": "HW", "정보보호팀": "SEC",
}
RANKS = ["사원", "주임", "대리", "과장", "차장", "부장", "이사"]

# 가상 외부 기업 (실존 기업과 무관)
COMPETITORS = ["로지웨이브", "스마트큐브물류", "넥스트WMS"]
CLIENTS_B2B = ["(주)미래로지스", "대성푸드유통(주)", "청담뷰티(주)", "그린마트(주)", "(주)온누리제약",
               "해오름가구(주)", "(주)바른키즈", "동방스포츠(주)", "(주)새론전자", "한울농산(주)"]
VENDORS = ["(주)세진정밀", "코어서버시스템(주)", "(주)다온네트웍스", "(주)이음소프트", "한성광학(주)"]
BANKS = ["새빛은행", "한결은행", "누리은행"]

LEVEL_NAME = {1: "1급 기밀", 2: "2급 기밀", 3: "3급 기밀", 0: "공개"}

# ──────────────────────────────────────────────
# 가상 개인정보 생성
# ──────────────────────────────────────────────
SURNAMES = list("김이박최정강조윤장임한오서신권황안송류전홍고문양손배백허유남심노하곽성차주우구민진나지엄채원천방공현함변염여추도소석선설마길연위표명기반왕금옥육인맹제모탁국어은편용")
GIVEN = ["민준", "서연", "지호", "하은", "도현", "수아", "예준", "지우", "시우", "서윤", "주원", "지민", "건우",
         "채원", "현우", "다은", "우진", "은서", "선우", "예린", "연우", "수빈", "정우", "지아", "승현", "유나",
         "태윤", "소율", "재원", "하린", "동하", "나연", "시후", "가은", "준서", "윤아", "은호", "세아", "태민",
         "다인", "성민", "혜원", "영훈", "미정", "상철", "경희", "진수", "보람", "명숙", "기현"]
STREETS = ["가상로", "샘플대로", "테스트길", "예시로", "모의대로"]
CITIES = ["서울특별시 관악구", "서울특별시 성북구", "경기도 성남시 분당구", "경기도 이천시", "인천광역시 연수구",
          "경기도 수원시 영통구", "서울특별시 마포구", "경기도 용인시 수지구", "서울특별시 송파구", "경기도 고양시 일산동구"]


class Fake:
    """시드 고정 가상 데이터 생성기. 같은 시드면 항상 같은 결과."""

    def __init__(self, seed: int = SEED):
        self.r = random.Random(seed)
        self._names: set[str] = set()

    def name(self) -> str:
        for _ in range(1000):
            n = self.r.choice(SURNAMES) + self.r.choice(GIVEN)
            if n not in self._names:
                self._names.add(n)
                return n
        return self.r.choice(SURNAMES) + self.r.choice(GIVEN)

    def phone(self) -> str:
        return f"010-0{self.r.randint(100, 999)}-{self.r.randint(0, 9999):04d}"

    def office_phone(self) -> str:
        return f"02-0{self.r.randint(100, 999)}-{self.r.randint(0, 9999):04d}"

    def rrn(self, year: int | None = None, male: bool | None = None) -> str:
        """주민등록번호 '형식'만 맞춘 가상 번호. 검증번호를 의도적으로 틀리게 만든다."""
        year = year or self.r.randint(1968, 2003)
        male = self.r.random() < 0.5 if male is None else male
        m, d = self.r.randint(1, 12), self.r.randint(1, 28)
        g = (1 if male else 2) if year < 2000 else (3 if male else 4)
        body = f"{year % 100:02d}{m:02d}{d:02d}{g}{self.r.randint(0, 99999):05d}"
        w = [2, 3, 4, 5, 6, 7, 8, 9, 2, 3, 4, 5]
        valid = (11 - sum(int(c) * k for c, k in zip(body, w)) % 11) % 10
        check = (valid + 1 + self.r.randint(0, 8)) % 10   # 올바른 값과 반드시 다름
        return f"{body[:6]}-{body[6:]}{check}"

    def biz_no(self) -> str:
        """사업자등록번호 형식 가상 번호 (검증번호 불일치)."""
        a, b, c = self.r.randint(100, 899), self.r.randint(10, 99), self.r.randint(0, 9999)
        digits = f"{a:03d}{b:02d}{c:04d}"
        w = [1, 3, 7, 1, 3, 7, 1, 3, 5]
        s = sum(int(x) * k for x, k in zip(digits, w)) + (int(digits[8]) * 5) // 10
        valid = (10 - s % 10) % 10
        return f"{a:03d}-{b:02d}-{c:04d}{(valid + 3) % 10}"

    def account(self) -> tuple[str, str]:
        bank = self.r.choice(BANKS)
        return bank, f"9{self.r.randint(10, 99)}-{self.r.randint(100000, 999999)}-{self.r.randint(10, 99)}-{self.r.randint(100, 999)}"

    def address(self) -> str:
        return (f"{self.r.choice(CITIES)} {self.r.choice(STREETS)} {self.r.randint(1, 300)}, "
                f"{self.r.randint(101, 120)}동 {self.r.randint(1, 25)}{self.r.randint(1, 4):02d}호")

    def email(self, local: str, domain: str = COMPANY["domain"]) -> str:
        return f"{local}@{domain}"

    def date(self, y0: int, y1: int) -> str:
        return f"{self.r.randint(y0, y1)}-{self.r.randint(1, 12):02d}-{self.r.randint(1, 28):02d}"


def romanize_id(n: int, prefix: str) -> str:
    return f"{prefix}{n:04d}"


# ──────────────────────────────────────────────
# 문서 블록 모델: 한 번 정의 → docx / pdf / txt / png 로 렌더링
#   ("title", str) ("meta", str) ("h1", str) ("p", str) ("bullets", [str])
#   ("table", [[str, ...], ...])  첫 행은 머리글
# ──────────────────────────────────────────────
Block = tuple


@dataclass
class Doc:
    title: str
    level: int                      # 1/2/3 급, 0 = 공개
    blocks: list[Block] = field(default_factory=list)
    footer: str = ""

    def banner(self) -> str:
        if self.level == 0:
            return "공개 (PUBLIC)"
        return f"{LEVEL_NAME[self.level]} · 대외비 (CONFIDENTIAL) — 사외 반출 금지"


def doc_text(doc: Doc) -> str:
    lines = [doc.banner(), doc.title]
    for kind, val in doc.blocks:
        if kind == "bullets":
            lines += [f"• {v}" for v in val]
        elif kind == "table":
            lines += [" | ".join(r) for r in val]
        else:
            lines.append(val)
    if doc.footer:
        lines.append(doc.footer)
    return "\n".join(lines) + "\n"


def to_docx(doc: Doc, path: Path) -> None:
    import docx
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    d = docx.Document()
    st = d.styles["Normal"]
    st.font.name = "Malgun Gothic"
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "맑은 고딕")
    st.font.size = Pt(10)

    sec = d.sections[0]
    hp = sec.header.paragraphs[0]
    hp.text = f"{COMPANY['name']}  |  {doc.banner()}"
    hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    if doc.level:
        for r in hp.runs:
            r.font.color.rgb = RGBColor(0xB0, 0x1E, 0x1E)
    fp = sec.footer.paragraphs[0]
    fp.text = doc.footer or f"본 문서는 {COMPANY['name']}의 자산이며 무단 복제·유출을 금합니다. (가상 데이터)"

    t = d.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = t.add_run(doc.title)
    run.bold = True
    run.font.size = Pt(18)

    for kind, val in doc.blocks:
        if kind == "meta":
            p = d.add_paragraph(val)
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif kind == "h1":
            d.add_heading(val, level=2)
        elif kind == "p":
            d.add_paragraph(val)
        elif kind == "bullets":
            for v in val:
                d.add_paragraph(v, style="List Bullet")
        elif kind == "table":
            tb = d.add_table(rows=len(val), cols=len(val[0]))
            tb.style = "Table Grid"
            for i, row in enumerate(val):
                for j, cell in enumerate(row):
                    tb.cell(i, j).text = str(cell)
                    if i == 0:
                        for r in tb.cell(i, j).paragraphs[0].runs:
                            r.bold = True
            d.add_paragraph()
    path.parent.mkdir(parents=True, exist_ok=True)
    d.save(str(path))


_PDF_FONT_OK = False


def to_pdf(doc: Doc, path: Path) -> None:
    """텍스트 레이어가 있는 PDF (pypdf 로 추출 가능)."""
    global _PDF_FONT_OK
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    if not _PDF_FONT_OK:
        pdfmetrics.registerFont(TTFont("KR", FONT_PDF))
        _PDF_FONT_OK = True
    esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")  # noqa: E731
    base = ParagraphStyle("b", fontName="KR", fontSize=9.5, leading=14, wordWrap="CJK")
    title = ParagraphStyle("t", parent=base, fontSize=17, leading=24, alignment=1, spaceAfter=6)
    h1 = ParagraphStyle("h", parent=base, fontSize=12, leading=18, spaceBefore=8, spaceAfter=3,
                        textColor=colors.HexColor("#1F3A68"))
    ban = ParagraphStyle("x", parent=base, textColor=colors.HexColor("#B01E1E"), alignment=2)
    story = [Paragraph(esc(doc.banner()), ban), Paragraph(esc(doc.title), title)]
    for kind, val in doc.blocks:
        if kind == "meta":
            story.append(Paragraph(esc(val), ParagraphStyle("m", parent=base, alignment=1)))
        elif kind == "h1":
            story.append(Paragraph(esc(val), h1))
        elif kind == "p":
            story.append(Paragraph(esc(val), base))
        elif kind == "bullets":
            story += [Paragraph("• " + esc(v), base) for v in val]
        elif kind == "table":
            data = [[Paragraph(esc(str(c)), base) for c in r] for r in val]
            tb = Table(data, repeatRows=1)
            tb.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EEF7")),
                                    ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            story += [Spacer(1, 3), tb, Spacer(1, 6)]
    path.parent.mkdir(parents=True, exist_ok=True)
    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=50, rightMargin=50,
                      topMargin=45, bottomMargin=45, title=doc.title).build(story)


def _wrap(draw: ImageDraw.ImageDraw, text: str, f, width: int) -> list[str]:
    out, cur = [], ""
    for ch in text:
        if draw.textlength(cur + ch, font=f) > width:
            out.append(cur)
            cur = ch.lstrip() if ch == " " else ch
        else:
            cur += ch
    if cur:
        out.append(cur)
    return out or [""]


def to_png(doc: Doc, path: Path | None = None, width: int = 1240, max_pages: int = 1) -> Image.Image:
    """문서 1페이지를 화면 캡처처럼 렌더링 (OCR 경로 테스트용). 넘치는 내용은 잘린다."""
    H = int(width * 1.414)
    img = Image.new("RGB", (width, H), "white")
    dr = ImageDraw.Draw(img)
    m = 70
    y = 50
    fb, ft, fh, fp = font(18), font(34, True), font(24, True), font(20)
    color_ban = (176, 30, 30) if doc.level else (60, 60, 60)
    dr.text((width - m - dr.textlength(doc.banner(), font=fb), y), doc.banner(), font=fb, fill=color_ban)
    y += 45
    tw = dr.textlength(doc.title, font=ft)
    dr.text(((width - tw) / 2, y), doc.title, font=ft, fill="black")
    y += 70
    for kind, val in doc.blocks:
        if y > H - 80:
            break
        if kind == "h1":
            y += 10
            dr.text((m, y), val, font=fh, fill=(31, 58, 104))
            y += 40
        elif kind in ("p", "meta"):
            for ln in _wrap(dr, val, fp, width - 2 * m):
                dr.text((m, y), ln, font=fp, fill="black")
                y += 31
            y += 6
        elif kind == "bullets":
            for v in val:
                for i, ln in enumerate(_wrap(dr, v, fp, width - 2 * m - 30)):
                    dr.text((m + (0 if i == 0 else 30), y), ("• " if i == 0 else "") + ln, font=fp, fill="black")
                    y += 31
        elif kind == "table":
            ncol = len(val[0])
            cw = (width - 2 * m) // ncol
            for ri, row in enumerate(val):
                cells = [_wrap(dr, str(c), fp, cw - 16) for c in row]
                rh = max(len(c) for c in cells) * 29 + 14
                if y + rh > H - 60:
                    break
                if ri == 0:
                    dr.rectangle([m, y, m + cw * ncol, y + rh], fill=(232, 238, 247))
                for ci, lines in enumerate(cells):
                    x0 = m + ci * cw
                    dr.rectangle([x0, y, x0 + cw, y + rh], outline=(120, 120, 120))
                    for li, ln in enumerate(lines):
                        dr.text((x0 + 8, y + 7 + li * 29), ln, font=fp, fill="black")
                y += rh
            y += 16
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        img.save(path)
    return img


def code_to_png(code: str, path: Path, title: str = "editor", max_lines: int = 60) -> Image.Image:
    """소스코드를 IDE 화면 캡처처럼 렌더링 (다크 테마)."""
    lines = code.splitlines()[:max_lines]
    f = code_font(19)
    lh = 27
    W, H = 1500, 60 + lh * len(lines) + 30
    img = Image.new("RGB", (W, H), (30, 31, 34))
    dr = ImageDraw.Draw(img)
    dr.rectangle([0, 0, W, 40], fill=(43, 45, 48))
    dr.text((18, 9), title, font=font(18), fill=(200, 200, 200))
    kw = re.compile(r"\b(def|class|return|import|from|if|else|elif|for|while|in|not|and|or|public|private|"
                    r"static|void|int|const|let|function|struct|uint8_t|uint16_t|typedef|new|try|except|raise|with|as)\b")
    for i, ln in enumerate(lines):
        y = 52 + i * lh
        dr.text((12, y), f"{i + 1:>3}", font=f, fill=(110, 110, 110))
        color = (106, 153, 85) if ln.strip().startswith(("#", "//", "/*", "*", '"""')) else (220, 220, 220)
        dr.text((70, y), ln.replace("\t", "    "), font=f, fill=color)
        if color != (106, 153, 85):
            for m in kw.finditer(ln):
                x = 70 + dr.textlength(ln[:m.start()], font=f)
                dr.text((x, y), m.group(0), font=f, fill=(204, 120, 50))
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
    return img


def table_to_png(rows: list[list], path: Path, title: str, max_rows: int = 25) -> Image.Image:
    """스프레드시트 화면 캡처처럼 렌더링 (개인정보 표 스크린샷 테스트용)."""
    rows = rows[: max_rows + 1]
    f = font(17)
    ncol = len(rows[0])
    widths = [max(60, min(260, int(max(ImageDraw.Draw(Image.new("RGB", (1, 1))).textlength(str(r[c]), font=f)
                                          for r in rows)) + 20)) for c in range(ncol)]
    W = sum(widths) + 60
    rh = 30
    H = 90 + rh * len(rows) + 20
    img = Image.new("RGB", (W, H), "white")
    dr = ImageDraw.Draw(img)
    dr.rectangle([0, 0, W, 50], fill=(33, 115, 70))
    dr.text((16, 12), title, font=font(20, True), fill="white")
    y = 60
    for ri, row in enumerate(rows):
        x = 50
        dr.text((10, y + 5), str(ri + 1) if ri else "", font=font(14), fill=(120, 120, 120))
        for ci, cell in enumerate(row):
            if ri == 0:
                dr.rectangle([x, y, x + widths[ci], y + rh], fill=(242, 242, 242))
            dr.rectangle([x, y, x + widths[ci], y + rh], outline=(210, 210, 210))
            s = str(cell)
            while dr.textlength(s, font=f) > widths[ci] - 12 and len(s) > 1:
                s = s[:-1]
            dr.text((x + 6, y + 5), s, font=font(17, ri == 0) if ri == 0 else f, fill="black")
            x += widths[ci]
        y += rh
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
    return img


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
