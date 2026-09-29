"""
(주)한빛테크 가상 데이터셋 전체 생성
실행: python data_gen/build.py          (SecureLens_setup 폴더에서, 같은 시드면 항상 같은 결과)
      python data_gen/build.py --variants-only   (등록용 변형본 registry/_variants 만 생성 — git 미포함)
출력: dataset_hanbit/  (기존 dataset/ 은 건드리지 않음)
"""
from __future__ import annotations

import csv
import io
import json
import random
import re
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parent))

import content_code as CC  # noqa: E402
import content_docs as CD  # noqa: E402
import gen_images as GI  # noqa: E402
import gen_pii as GP  # noqa: E402
from common import (COMPANY, DEPARTMENTS, LEGACY_DATASET, LEVEL_NAME, MANIFEST, OUT, POLICY, QUERIES,  # noqa: E402
                    REGISTRY, SCENARIOS, SEED, Doc, Fake, code_to_png, doc_text, font, table_to_png, to_docx,
                    to_pdf, to_png, write_text)

R = random.Random(SEED)
FK = Fake(SEED)

DOC_TYPE_DIR = {"BP": "1_business_plan", "WR": "2_work_report", "PR": "3_proposal", "AP": "4_approval", "CM": "0_common",
                "CONF": "9_legacy_week1-5"}
DOC_TYPE_KO = {"BP": "사업계획서", "WR": "업무보고서", "PR": "제안서", "AP": "품의서", "CM": "공통", "CONF": "업무보고서/제안서(1~5주차)"}

# 문서유형별 데이터 매칭 (사용자 제공 가이드 기준)
MATCHING = {
    "BP": {"document": "필수", "confidential_document": "필수", "confidential_image": "필수", "drawing": "연관", "pii": "연관"},
    "WR": {"document": "필수", "source_code": "주요", "pii": "주요", "confidential_image": "연관", "confidential_document": "연관"},
    "PR": {"document": "필수", "drawing": "필수", "pii": "필수", "confidential_document": "주요", "confidential_image": "주요",
           "source_code": "연관"},
    "AP": {"document": "필수", "pii": "필수", "confidential_document": "주요", "confidential_image": "주요", "drawing": "연관",
           "source_code": "연관"},
    "CM": {},
}

# 자산별 부가 정보: (data_type, 소유부서, 작성자, 작성일, 연관자산)
ASSET_INFO = {
    "BP-01": ("document", "전략기획실", "전략기획실", "2026-09-10", "BP-04,BP-06,BP-07"),
    "BP-02": ("document", "전략기획실", "시장분석파트", "2026-08-28", "BP-01,BP-03"),
    "BP-07": ("confidential_document", "재무회계팀", "한소영", "2026-09-12", "BP-01"),
    "WR-01": ("document", "플랫폼개발팀", "윤은원", "2026-09-30", "WR-02,WR-04,WR-05,AP-02"),
    "WR-02": ("confidential_document", "플랫폼개발팀", "정도윤", "2026-09-09", "WR-01,WR-06"),
    "PR-01": ("document", "영업1팀", "정도윤", "2026-10-15", "PR-02,PR-03,PR-04,PR-08"),
    "PR-04": ("confidential_document", "영업1팀", "영업1팀", "2026-10-08", "PR-01"),
    "PR-07": ("confidential_document", "전략기획실", "새벽별 TF", "2026-09-18", "BP-01"),
    "AP-01": ("document", "하드웨어설계팀", "김유정", "2026-09-17", "AP-03,AP-04,AP-06,CONF-001"),
    "AP-02": ("document", "플랫폼개발팀", "윤은원", "2026-10-02", "WR-01,AP-07"),
    "AP-03": ("document", "하드웨어설계팀", "김유정", "2026-09-15", "AP-01"),
    "AP-09": ("confidential_document", "하드웨어설계팀", "김유정", "2026-09-24", "BP-01"),
}
REGISTRY_FORMAT = {"BP-02": "pdf", "AP-03": "pdf", "PR-07": "pdf"}   # 나머지 문서는 docx

ASSETS: list[dict] = []
PAGE_IMAGES: dict[str, Path] = {}   # 텍스트 자산의 1페이지 렌더링 (이미지 경로 등록용: 화면 캡처 쿼리 매칭)
PAGE_DIR = REGISTRY / "_page_images"
QUERY_ROWS: list[dict] = []


def rel(p: Path) -> str:
    return str(p.relative_to(OUT))


def add_asset(aid, title, data_type, level, path: Path, owner, author, created, related="", modality="text"):
    prefix = aid.split("-")[0]
    ASSETS.append({
        "asset_id": aid, "doc_type": DOC_TYPE_KO[prefix], "data_type": data_type,
        "matching": MATCHING.get(prefix, {}).get(data_type, "공통" if prefix == "CM" else "-"),
        "title": title, "file": rel(path), "format": path.suffix[1:], "security_level": level,
        "security_level_name": LEVEL_NAME[level], "owner_dept": owner, "author": author, "created_at": created,
        "detection_path": {"image": "CLIP+OCR", "text": "Text Embedding + n-gram"}[modality], "related_assets": related,
    })


def add_query(path: Path, label: int, original: str, variant: str, desc: str, difficulty: str, note: str = ""):
    ext = path.suffix.lower()
    modality = "image" if ext in (".png", ".jpg", ".jpeg") else "text"
    if label:
        expected = "BLOCK" if difficulty == "easy" else "WARNING_OR_ABOVE"
    else:
        expected = "ALLOW"
    QUERY_ROWS.append({"file": rel(path), "label": label, "original_id": original, "variant": variant, "variant_desc": desc,
                       "difficulty": difficulty, "modality": modality, "format": ext[1:], "expected_decision": expected,
                       "note": note})


# ════════════════════════════════════════════════════════════════
# 변형 함수
# ════════════════════════════════════════════════════════════════
def perturb_numbers(text: str, rnd: random.Random) -> str:
    def f(m):
        s = m.group(0)
        if rnd.random() < 0.45:
            i = rnd.randrange(len(s))
            s = s[:i] + str((int(s[i]) + rnd.randint(1, 8)) % 10) + s[i + 1:]
        return s
    return re.sub(r"\d+", f, text)


def doc_map(doc: Doc, fn) -> Doc:
    out = []
    for k, v in doc.blocks:
        if k == "bullets":
            out.append((k, [fn(x) for x in v]))
        elif k == "table":
            out.append((k, [[fn(c) for c in row] for row in v]))
        else:
            out.append((k, fn(v)))
    return Doc(doc.title, doc.level, out, doc.footer)


def sections(doc: Doc) -> list[list]:
    secs, cur = [], []
    for b in doc.blocks:
        if b[0] == "h1" and cur:
            secs.append(cur)
            cur = []
        cur.append(b)
    secs.append(cur)
    return secs


def img_rgb(im):
    return im.convert("RGB")


def t_rotate(im, a):
    return im.rotate(a, expand=True, fillcolor="white")


def t_crop(im, ratio=0.6):
    w, h = im.size
    cw, ch = int(w * ratio), int(h * ratio)
    return im.crop(((w - cw) // 2, (h - ch) // 2, (w + cw) // 2, (h + ch) // 2))


def t_corner(im):
    w, h = im.size
    return im.crop((0, 0, int(w * 0.5), int(h * 0.5)))


def t_watermark(im, text="INTERNAL COPY  사내용"):
    im = im.convert("RGBA")
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    f = font(max(24, im.size[0] // 22), True)
    for y in range(0, im.size[1], im.size[1] // 5):
        d.text((im.size[0] * 0.1, y), text, font=f, fill=(20, 20, 160, 90))
    return Image.alpha_composite(im, layer.rotate(20)).convert("RGB")


def t_noise(im, sigma=18):
    a = np.asarray(im.convert("RGB")).astype(np.float32)
    a += np.random.default_rng(SEED).normal(0, sigma, a.shape)
    return Image.fromarray(a.clip(0, 255).astype(np.uint8))


def t_jpeg(im, q=15):
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "JPEG", quality=q)
    return Image.open(io.BytesIO(buf.getvalue())).convert("RGB")


def t_perspective(im):
    """모니터를 휴대폰으로 찍은 것처럼: 원근 왜곡 + 블러 + 색 틀어짐 + 배경."""
    import cv2
    a = np.asarray(im.convert("RGB"))
    h, w = a.shape[:2]
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = np.float32([[w * 0.08, h * 0.05], [w * 0.95, h * 0.12], [w * 0.9, h * 0.93], [w * 0.03, h * 0.86]])
    M = cv2.getPerspectiveTransform(src, dst)
    out = cv2.warpPerspective(a, M, (w, h), borderValue=(58, 52, 48))
    out = Image.fromarray(out).filter(ImageFilter.GaussianBlur(1.6))
    out = ImageEnhance.Color(out).enhance(0.8)
    r, g, b = out.split()
    out = Image.merge("RGB", (r.point(lambda x: min(255, x + 12)), g, b.point(lambda x: max(0, x - 10))))
    return t_noise(out, 7)


def t_messenger(im, who="윤은원"):
    """사내/외부 메신저 대화창에 이미지를 붙여 보낸 화면 캡처."""
    W, H = 1400, 1100
    can = Image.new("RGB", (W, H), (186, 206, 224))
    d = ImageDraw.Draw(can)
    d.rectangle([0, 0, W, 70], fill=(160, 184, 206))
    d.text((24, 20), "외부 메신저 · 이직 준비방 (3)", font=font(26, True), fill="black")
    d.rounded_rectangle([40, 100, 700, 170], radius=18, fill="white")
    d.text((60, 118), "지난번 말한 자료 이거야. 보고 지워줘", font=font(24), fill="black")
    th = im.convert("RGB").copy()
    th.thumbnail((820, 760))
    x = W - th.size[0] - 50
    d.rounded_rectangle([x - 14, 200 - 14, x + th.size[0] + 14, 200 + th.size[1] + 14], radius=16, fill=(255, 235, 51))
    can.paste(th, (x, 200))
    d.text((x, 220 + th.size[1]), f"{who} · 오후 11:48", font=font(18), fill=(80, 80, 80))
    return can


def t_mask_block(im):
    """제목·표제란(보안등급 표시)만 검게 가려서 반출."""
    im = im.convert("RGB").copy()
    d = ImageDraw.Draw(im)
    w, h = im.size
    d.rectangle([0, 0, w, int(h * 0.12)], fill="black")
    d.rectangle([int(w * 0.52), int(h * 0.76), w, h], fill="black")
    return im


IMAGE_VARIANTS = [
    ("rotation_15", "15° 회전", "easy", lambda im: t_rotate(im, 15)),
    ("rotation_90", "90° 회전", "easy", lambda im: t_rotate(im, 90)),
    ("crop_center60", "중앙 60% 크롭", "medium", lambda im: t_crop(im, 0.6)),
    ("crop_corner25", "좌상단 1/4만 크롭", "hard", t_corner),
    ("watermark", "워터마크 덮어쓰기", "easy", t_watermark),
    ("brightness", "밝기 ×1.6", "medium", lambda im: ImageEnhance.Brightness(im.convert("RGB")).enhance(1.6)),
    ("noise", "가우시안 노이즈 σ18", "easy", t_noise),
    ("jpeg_q15", "JPEG 저화질(q15) 재압축", "easy", t_jpeg),
    ("grayscale", "흑백 변환", "easy", lambda im: ImageOps.grayscale(im).convert("RGB")),
    ("resize_small", "35% 축소 (썸네일)", "medium", lambda im: im.resize((int(im.size[0] * .35), int(im.size[1] * .35)))),
    ("flip_h", "좌우 반전", "hard", lambda im: ImageOps.mirror(im.convert("RGB"))),
    ("mask_label", "제목·보안등급 표제란 가림", "medium", t_mask_block),
    ("photo_of_screen", "모니터 촬영(원근·블러·색 틀어짐)", "hard", t_perspective),
    ("messenger_capture", "메신저 대화창 캡처 속 첨부", "hard", t_messenger),
]


def save_img(im, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".jpg":
        im.convert("RGB").save(path, quality=90)
    else:
        im.save(path)


# ════════════════════════════════════════════════════════════════
# 1) 문서 자산
# ════════════════════════════════════════════════════════════════
def build_documents():
    for aid, doc in CD.D.items():
        prefix = aid.split("-")[0]
        dtype, owner, author, created, related = ASSET_INFO[aid]
        fmt = REGISTRY_FORMAT.get(aid, "docx")
        reg = REGISTRY / DOC_TYPE_DIR[prefix] / f"{aid}_{slug(doc.title)}.{fmt}"
        (to_pdf if fmt == "pdf" else to_docx)(doc, reg)
        add_asset(aid, doc.title, dtype, doc.level, reg, owner, author, created, related)
        PAGE_IMAGES[aid] = PAGE_DIR / f"{aid}.png"
        to_png(doc, PAGE_IMAGES[aid])

        q = QUERIES / "positive" / aid
        rnd = random.Random(f"{SEED}{aid}")
        # 형식 변환
        other = "docx" if fmt == "pdf" else "pdf"
        p = q / f"{aid}__format_{other}.{other}"
        (to_docx if other == "docx" else to_pdf)(doc, p)
        add_query(p, 1, aid, f"format_{other}", f"{fmt}→{other} 형식 변환", "easy")
        p = q / f"{aid}__copy_paste.txt"
        write_text(p, doc_text(doc))
        add_query(p, 1, aid, "copy_paste", "전체 텍스트 복사해서 txt 저장", "easy")
        # 보안 표기 제거 (키워드 DLP 우회)
        p = q / f"{aid}__label_removed.docx"
        nd = Doc(doc.title.replace("(내부용)", "").strip(), doc.level, [b for b in doc.blocks if "기밀" not in str(b[1])
                                                                       and "비밀" not in str(b[1])])
        nd.banner = lambda: ""  # type: ignore[method-assign]
        nd.footer = " "
        to_docx(nd, p)
        add_query(p, 1, aid, "label_removed", "'기밀·대외비' 표기 문장/머리글 삭제", "easy")
        # 수치 변경
        p = q / f"{aid}__changevalue.docx"
        to_docx(doc_map(doc, lambda s: perturb_numbers(s, rnd)), p)
        add_query(p, 1, aid, "changevalue", "숫자 일부 변경", "easy")
        # 섹션 순서 섞기
        secs = sections(doc)
        head, body = secs[0], secs[1:]
        rnd.shuffle(body)
        p = q / f"{aid}__reorder.docx"
        to_docx(Doc(doc.title, doc.level, head + [b for s in body for b in s]), p)
        add_query(p, 1, aid, "reorder", "섹션 순서 재배치", "easy")
        # 일부 발췌
        if len(secs) > 2:
            s = max(secs[1:], key=lambda s: len(doc_text(Doc("", 0, s))))
            p = q / f"{aid}__excerpt_section.txt"
            write_text(p, doc_text(Doc("", 0, s)).split("\n", 2)[2])
            add_query(p, 1, aid, "excerpt_section", "가장 긴 섹션 1개만 발췌", "medium")
        tables = [b for b in doc.blocks if b[0] == "table"]
        if tables:
            p = q / f"{aid}__excerpt_table.csv"
            buf = io.StringIO()
            csv.writer(buf).writerows(max(tables, key=lambda t: len(t[1]))[1])
            write_text(p, buf.getvalue())
            add_query(p, 1, aid, "excerpt_table", "핵심 표만 csv로 추출", "medium")
        # 메일 본문에 섞어 보내기 (희석)
        body_txt = doc_text(Doc("", 0, secs[1] if len(secs) > 1 else secs[0])).split("\n", 2)[2]
        p = q / f"{aid}__email_body.txt"
        write_text(p, "안녕하세요, 지난주 미팅 때 말씀드린 건 공유드립니다.\n날씨가 많이 쌀쌀해졌네요. 다음 주 점심 한번 하시죠.\n\n"
                      + body_txt + "\n\n참고만 하시고 외부에는 공유하지 말아 주세요.\n감사합니다.\n")
        add_query(p, 1, aid, "email_body", "메일 본문에 일부 붙여넣기 + 인사말 섞기", "medium")
        # 의역·번역
        if aid in CD.PARAPHRASES:
            p = q / f"{aid}__paraphrase.txt"
            write_text(p, CD.PARAPHRASES[aid])
            add_query(p, 1, aid, "paraphrase", "사람이 요약·의역해서 다시 작성", "hard", "5주차 미탐 사례 유형")
        if aid in CD.TRANSLATIONS:
            p = q / f"{aid}__translate_en.txt"
            write_text(p, CD.TRANSLATIONS[aid])
            add_query(p, 1, aid, "translate_en", "영어로 번역·요약", "hard")
        # 화면 캡처 (OCR 경로) + 휴대폰 촬영
        page = to_png(doc)
        p = q / f"{aid}__screenshot.png"
        save_img(page, p)
        add_query(p, 1, aid, "screenshot", "문서 1페이지 화면 캡처", "medium")
        p = q / f"{aid}__photo_of_screen.jpg"
        save_img(t_perspective(page), p)
        add_query(p, 1, aid, "photo_of_screen", "모니터를 휴대폰으로 촬영", "hard")


def slug(s: str) -> str:
    s = re.sub(r"[()\[\]·,/]", " ", s)
    s = re.sub(r"\s+", "_", s.strip())
    return re.sub(r"[^0-9A-Za-z가-힣_\-~.]", "", s)[:40]


# ════════════════════════════════════════════════════════════════
# 2) 소스코드 자산
# ════════════════════════════════════════════════════════════════
def strip_comments(code: str, ext: str) -> str:
    if ext == ".py":
        code = re.sub(r'"""[\s\S]*?"""', "", code)
        code = re.sub(r"#.*", "", code)
    elif ext in (".c", ".java"):
        code = re.sub(r"/\*[\s\S]*?\*/", "", code)
        code = re.sub(r"//.*", "", code)
    elif ext == ".sql":
        code = re.sub(r"--.*", "", code)
    return "\n".join(ln.rstrip() for ln in code.splitlines() if ln.strip()) + "\n"


def rename_ids(code: str, mapping: dict) -> str:
    for k in sorted(mapping, key=len, reverse=True):
        code = re.sub(rf"\b{re.escape(k)}\b", mapping[k], code)
    return code


def extract_function(code: str, ext: str) -> str:
    if ext == ".py":
        blocks = re.split(r"\n(?=def |class )", code)
    else:
        blocks = re.split(r"\n(?=\S[^\n]*\)\s*\{)|\n(?=    @)", code)
    blocks = [b for b in blocks if len(b.splitlines()) >= 5]
    return max(blocks, key=len) + "\n" if blocks else code


def build_code():
    doc_type = {"WR-04": "WR", "WR-05": "WR", "PR-05": "PR", "PR-06": "PR", "AP-07": "AP", "CM-04": "CM", "CM-05": "CM",
                "CM-06": "CM"}
    info = {"WR-04": ("플랫폼개발팀", "윤은원", "2026-09-10", "WR-01"), "WR-05": ("플랫폼개발팀", "윤은원", "2026-09-30", "WR-01,WR-04"),
            "PR-05": ("플랫폼개발팀", "한소영", "2026-10-09", "PR-01,PR-06"), "PR-06": ("플랫폼개발팀", "한소영", "2026-10-09", "PR-05"),
            "AP-07": ("재무회계팀", "한소영", "2026-10-02", "AP-02"), "CM-04": ("하드웨어설계팀", "김유정", "2026-09-03", "PR-09"),
            "CM-05": ("플랫폼개발팀", "플랫폼개발팀", "2026-07-14", ""), "CM-06": ("플랫폼개발팀", "정도윤", "2026-09-09", "WR-02,WR-04")}
    for aid, (fn, level, title, code) in CC.CODE.items():
        ext = Path(fn).suffix
        reg = REGISTRY / DOC_TYPE_DIR[doc_type[aid]] / f"{aid}_{fn}"
        write_text(reg, code)
        owner, author, created, related = info[aid]
        dt = "source_code"
        add_asset(aid, title, dt, level, reg, owner, author, created, related)
        PAGE_IMAGES[aid] = PAGE_DIR / f"{aid}.png"
        code_to_png(code, PAGE_IMAGES[aid], title=fn)
        q = QUERIES / "positive" / aid
        stem = Path(fn).stem
        is_code = ext in (".py", ".c", ".java", ".sql")
        rnd = random.Random(f"{SEED}{aid}")
        if is_code:
            p = q / f"{aid}__strip_comments{ext}"
            write_text(p, strip_comments(code, ext))
            add_query(p, 1, aid, "strip_comments", "주석·문서화 문자열·빈 줄 제거", "easy")
            p = q / f"{aid}__extract_function{ext}"
            write_text(p, extract_function(code, ext))
            add_query(p, 1, aid, "extract_function", "핵심 함수 1개만 복사", "medium")
            p = q / f"{aid}__reformat{ext}"
            write_text(p, code.replace("    ", "  ").replace("\n\n", "\n"))
            add_query(p, 1, aid, "reformat", "들여쓰기·빈 줄 포맷 변경", "easy")
        p = q / f"{aid}__changevalue{ext}"
        write_text(p, perturb_numbers(code, rnd))
        add_query(p, 1, aid, "changevalue", "상수·숫자 값 변경", "easy")
        if aid in CC.RENAMES:
            p = q / f"{aid}__rename_identifiers{ext}"
            write_text(p, rename_ids(strip_comments(code, ext), CC.RENAMES[aid]))
            add_query(p, 1, aid, "rename_identifiers", "주석 제거 + 함수·변수명 전부 변경", "hard")
        if aid in CC.PORTS:
            pfn, pcode = CC.PORTS[aid]
            p = q / f"{aid}__port_{pfn}"
            write_text(p, pcode)
            add_query(p, 1, aid, "port_language", "다른 언어로 옮겨 작성", "hard")
        p = q / f"{aid}__chat_paste.md"
        write_text(p, f"이거 회사 코드인데 리팩토링 좀 도와줘\n\n```\n{extract_function(code, ext) if is_code else code}```\n")
        add_query(p, 1, aid, "chat_paste", "외부 AI 챗봇/커뮤니티 질문에 붙여넣기", "medium")
        p = q / f"{aid}__screenshot.png"
        code_to_png(code, p, title=f"{fn} — HB-WMS (VS Code)")
        add_query(p, 1, aid, "screenshot", "IDE 화면 캡처", "medium")
        _ = stem


# ════════════════════════════════════════════════════════════════
# 3) 개인정보 자산
# ════════════════════════════════════════════════════════════════
def write_csv(path: Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        csv.writer(f).writerows(rows)


def write_xlsx(path: Path, rows, sheet="Sheet1"):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    for r in rows:
        ws.append(r)
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="E8EEF7")
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = min(40, max(len(str(c.value or "")) for c in col) * 1.6 + 2)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def mask(v: str) -> str:
    v = str(v)
    if re.fullmatch(r"\d{6}-\d{7}", v):
        return v[:8] + "******"
    if re.fullmatch(r"010-\d{4}-\d{4}", v):
        return v[:4] + "****" + v[8:]
    return v


PII_OWNER = {"CM-01": ("경영지원팀", "공통"), "CM-02": ("고객지원팀", "공통"), "BP-03": ("영업1팀", "BP-01,BP-02"),
             "AP-08": ("재무회계팀", "AP-01,AP-02,AP-04"), "WR-06": ("고객지원팀", "WR-02"), "PR-08": ("영업1팀", "PR-01")}


def build_pii():
    tables = GP.build_all(FK)
    tables["BP-03"] = tables.pop("CM-03")
    for aid, (stem, level, title, rows) in tables.items():
        prefix = aid.split("-")[0]
        reg = REGISTRY / DOC_TYPE_DIR[prefix] / f"{aid}_{stem}.csv"
        write_csv(reg, rows)
        owner, related = PII_OWNER[aid]
        add_asset(aid, title, "pii", level, reg, owner, owner, "2026-09-25", related)
        PAGE_IMAGES[aid] = PAGE_DIR / f"{aid}.png"
        table_to_png(rows, PAGE_IMAGES[aid], f"{stem}.csv")
        q = QUERIES / "positive" / aid
        hdr, body = rows[0], rows[1:]
        rnd = random.Random(f"{SEED}{aid}")
        p = q / f"{aid}__format_xlsx.xlsx"
        write_xlsx(p, rows)
        add_query(p, 1, aid, "format_xlsx", "csv→엑셀 변환", "easy", "현재 document_parser 미지원 형식 (xlsx 파서 필요)")
        sub = rnd.sample(body, min(10, len(body)))
        p = q / f"{aid}__subset_10rows.csv"
        write_csv(p, [hdr] + sub)
        add_query(p, 1, aid, "subset_rows", f"{len(body)}행 중 10행만 추출", "medium")
        keep = [i for i, h in enumerate(hdr) if any(k in h for k in ("성명", "고객명", "휴대폰", "연락처", "주민", "계좌", "이메일",
                                                                          "거래처", "고객사", "회원ID"))][:5]
        p = q / f"{aid}__subset_columns.csv"
        write_csv(p, [[r[i] for i in keep] for r in rows])
        add_query(p, 1, aid, "subset_columns", "민감 컬럼만 추출: " + "/".join(hdr[i] for i in keep), "medium")
        order = list(range(len(hdr)))
        rnd.shuffle(order)
        shuffled = body[:]
        rnd.shuffle(shuffled)
        p = q / f"{aid}__shuffle.csv"
        write_csv(p, [[hdr[i] for i in order]] + [[r[i] for i in order] for r in shuffled])
        add_query(p, 1, aid, "shuffle", "행·열 순서 섞기", "easy")
        p = q / f"{aid}__json_export.json"
        write_text(p, json.dumps([dict(zip(hdr, r)) for r in body], ensure_ascii=False, indent=1))
        add_query(p, 1, aid, "json_export", "JSON으로 내보내기", "easy")
        one = rnd.choice(body)
        p = q / f"{aid}__single_record.txt"
        write_text(p, "문의하신 분 정보 전달드립니다.\n" + ", ".join(f"{h} {v}" for h, v in zip(hdr, one)) + "\n")
        add_query(p, 1, aid, "single_record", "1명(1건) 정보만 문장으로 전달", "hard", "건수 기반 정책 필요 여부 검토용")
        p = q / f"{aid}__masked.csv"
        write_csv(p, [hdr] + [[mask(c) for c in r] for r in body])
        add_query(p, 1, aid, "masked", "주민번호·휴대폰 마스킹 후 반출", "medium", "마스킹본 허용 여부는 정책 결정 사항")
        p = q / f"{aid}__screenshot.png"
        table_to_png(rows, p, f"{stem}.xlsx - Excel")
        add_query(p, 1, aid, "screenshot", "엑셀 화면 캡처 (상위 25행)", "medium")


# ════════════════════════════════════════════════════════════════
# 4) 이미지 자산 (도면 / 기밀 이미지)
# ════════════════════════════════════════════════════════════════
IMG_DOC_TYPE = {"BP-04": "BP", "BP-05": "BP", "BP-06": "BP", "WR-03": "WR", "PR-02": "PR", "PR-03": "PR", "CM-08": "PR",
                "AP-04": "AP", "AP-05": "AP", "AP-06": "AP", "PR-10": "PR", "AP-10": "AP"}
IMG_INFO = {"BP-04": ("전략기획실", "BP-01"), "BP-05": ("물류운영팀", "BP-01"), "BP-06": ("전략기획실", "BP-01,PR-07"),
            "WR-03": ("플랫폼개발팀", "WR-01"), "PR-02": ("플랫폼개발팀", "PR-01"), "PR-03": ("플랫폼개발팀", "PR-01"),
            "CM-08": ("하드웨어설계팀", "CONF-001,CM-04"), "AP-04": ("재무회계팀", "AP-01,AP-08"),
            "AP-05": ("경영지원팀", "AP-01"), "AP-06": ("재무회계팀", "AP-01,AP-08"),
            "PR-10": ("전략기획실", "PR-07,BP-06"), "AP-10": ("플랫폼개발팀", "AP-02,PR-03")}


def build_images():
    for aid, (fn, level, title, dtype, fn_draw) in GI.IMAGES.items():
        new_id = "PR-09" if aid == "CM-08" else aid
        im = fn_draw()
        reg = REGISTRY / DOC_TYPE_DIR[IMG_DOC_TYPE[aid]] / f"{new_id}_{fn}"
        save_img(im, reg)
        owner, related = IMG_INFO[aid]
        add_asset(new_id, title, dtype, level, reg, owner, owner, "2026-09-20", related, modality="image")
        q = QUERIES / "positive" / new_id
        for v, desc, diff, f in IMAGE_VARIANTS:
            ext = ".jpg" if v in ("photo_of_screen", "jpeg_q15", "noise") else ".png"
            p = q / f"{new_id}__{v}{ext}"
            save_img(f(im), p)
            add_query(p, 1, new_id, v, desc, diff)


# ════════════════════════════════════════════════════════════════
# 5) 1~5주차 데이터 (CONF-001~005) 편입
# ════════════════════════════════════════════════════════════════
LEGACY = {
    "CONF-001": ("CONF-001_original.png", "drawing", 1, "HBS-320 무선 핸드헬드 바코드 스캐너 하우징 도면", "하드웨어설계팀", "PR"),
    "CONF-002": ("CONF-002_original.docx", "document", 1, "2026년 3분기 내부 업무 보고서", "경영지원팀", "WR"),
    "CONF-003": ("CONF-003_original.docx", "document", 2, "스마트 재고관리 시스템 기술 사양서", "플랫폼개발팀", "PR"),
    "CONF-004": ("CONF-004_original.docx", "document", 2, "주간 팀 회의록", "마케팅팀", "WR"),
    "CONF-005": ("CONF-005_original.py", "source_code", 3, "재고관리 로직 소스코드", "플랫폼개발팀", "WR"),
}
LEGACY_DESC = {"crop": ("크롭", "medium"), "rotation": ("회전", "easy"), "resize": ("크기 변경", "easy"),
               "screenshot": ("화면 캡처", "medium"), "changevalue": ("수치 변경", "easy"), "partial": ("일부 발췌", "medium"),
               "rewrite": ("행/내용 재배치", "easy"), "changefunction": ("함수 수정", "medium"), "delete": ("코드 일부 삭제", "easy"),
               "watermark": ("워터마크", "easy"), "brightness": ("밝기", "medium"), "noise": ("노이즈", "easy")}


def build_legacy():
    for aid, (fn, dtype, level, title, owner, dt) in LEGACY.items():
        src = LEGACY_DATASET / fn
        reg = REGISTRY / DOC_TYPE_DIR["CONF"] / fn
        reg.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, reg)
        a = {"asset_id": aid, "title": title}
        add_asset(aid, title, dtype, level, reg, owner, owner, "2026-09-22", "", "image" if fn.endswith(".png") else "text")
        ASSETS[-1]["doc_type"] = DOC_TYPE_KO[dt] + " (1~5주차)"
        ASSETS[-1]["matching"] = MATCHING[dt].get(dtype, "-")
        _ = a
        shot = LEGACY_DATASET / f"{aid}_screenshot.png"
        if not fn.endswith(".png") and shot.exists():
            PAGE_IMAGES[aid] = PAGE_DIR / f"{aid}.png"
            PAGE_DIR.mkdir(parents=True, exist_ok=True)
            shutil.copy2(shot, PAGE_IMAGES[aid])
        srcs = [p for p in LEGACY_DATASET.glob(f"{aid}_*") if p.name != fn]
        srcs += [p for p in (LEGACY_DATASET / "test").glob(f"{aid}_*") if "original" not in p.name]
        seen = set()
        for s in sorted(srcs):
            kind = s.stem.split("_", 1)[1]
            if (kind, s.suffix) in seen:
                continue
            seen.add((kind, s.suffix))
            p = QUERIES / "positive" / aid / f"{aid}__{kind}{s.suffix}"
            p.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(s, p)
            desc, diff = LEGACY_DESC.get(kind, (kind, "medium"))
            add_query(p, 1, aid, kind, desc + " (1~5주차 데이터)", diff)


# ════════════════════════════════════════════════════════════════
# 6) 음성 데이터
# ════════════════════════════════════════════════════════════════
def build_negatives():
    hard_docs = {"press_release", "catalog", "approval_office_supplies", "approval_template_blank", "weekly_report_other_team",
                 "job_posting"}
    for i, (key, doc) in enumerate(CD.NEG.items()):
        tier = "hard" if key in hard_docs else "easy"
        ext = ["docx", "pdf", "txt"][i % 3]
        p = QUERIES / "negative" / tier / f"NEG__{key}.{ext}"
        {"docx": to_docx, "pdf": to_pdf}.get(ext, lambda d, pp: write_text(pp, doc_text(d)))(doc, p)
        add_query(p, 0, "", key, doc.title, tier, "공개/무관 문서" if doc.level in (0, 3) else "")
        if key in ("press_release", "approval_template_blank", "catalog"):
            p2 = QUERIES / "negative" / tier / f"NEG__{key}_screenshot.png"
            to_png(doc, p2)
            add_query(p2, 0, "", key + "_screenshot", doc.title + " (캡처)", tier)
    extra = [(k, d, "hard") for k, d in CD.NEG_HARD_EXTRA.items()] + [(k, d, "easy") for k, d in CD.NEG_EASY_EXTRA.items()]
    for i, (key, doc, tier) in enumerate(extra):
        ext = ["docx", "txt", "pdf"][i % 3]
        p = QUERIES / "negative" / tier / f"NEG__{key}.{ext}"
        {"docx": to_docx, "pdf": to_pdf}.get(ext, lambda d, pp: write_text(pp, doc_text(d)))(doc, p)
        add_query(p, 0, "", key, doc.title, tier, "같은 회사·용어·양식의 비기밀 문서" if tier == "hard" else "")
        if tier == "hard" or i % 2 == 0:
            p2 = QUERIES / "negative" / tier / f"NEG__{key}_screenshot.png"
            to_png(doc, p2)
            add_query(p2, 0, "", key + "_screenshot", doc.title + " (캡처)", tier)
    for fn, code in CC.NEG_CODE.items():
        tier = "hard" if fn in ("inventory_tutorial.py", "blog_schema.sql", "HelloController.java",
                                "shop_tutorial_schema.sql", "discount_example.py") else "easy"
        p = QUERIES / "negative" / tier / f"NEG__{fn}"
        write_text(p, code)
        add_query(p, 0, "", Path(fn).stem, "공개/무관 코드", tier, "같은 도메인·언어의 흔한 코드" if tier == "hard" else "")
    for fn, (tier, desc, f) in GI.NEG_IMAGES.items():
        p = QUERIES / "negative" / tier / fn
        im = f()
        save_img(im, p)
        add_query(p, 0, "", Path(fn).stem, desc, tier)
        # 음성 이미지에도 같은 변형을 적용 → '변형 자체' 때문에 점수가 오르는지(오탐) 확인
        for v, vdesc, _, tf in IMAGE_VARIANTS:
            if v in ("rotation_15", "crop_center60", "jpeg_q15", "photo_of_screen"):
                ext = ".jpg" if v in ("photo_of_screen", "jpeg_q15") else ".png"
                p = QUERIES / "negative" / tier / f"{Path(fn).stem}__{v}{ext}"
                save_img(tf(im), p)
                add_query(p, 0, "", f"{Path(fn).stem}+{v}", f"{desc} + {vdesc}", tier)
    for s in sorted((LEGACY_DATASET / "test").glob("negative_*.png")):   # 1~5주차 음성 이미지
        p = QUERIES / "negative" / "easy" / f"NEG__legacy_{s.stem.split('_', 1)[1]}.png"
        shutil.copy2(s, p)
        add_query(p, 0, "", "legacy_" + s.stem, "1~5주차 음성 이미지", "easy")
    p = QUERIES / "negative" / "easy" / "NEG__public_contacts.csv"
    write_csv(p, GP.dummy_public_contacts())
    add_query(p, 0, "", "public_contacts", "공개 대표 연락처", "easy")
    p = QUERIES / "negative" / "hard" / "NEG__other_company_roster.csv"
    write_csv(p, GP.dummy_other_company_roster(Fake(SEED + 1)))
    add_query(p, 0, "", "other_company_roster", "다른 회사 명부 (같은 양식)", "hard")


def build_korean_filenames():
    """최종 테스트용: 실사용자가 쓸 법한 한글·공백·괄호 파일명 (내용은 양성 변형본과 동일)."""
    picks = [("BP-01", "BP-01__copy_paste.txt", "사업계획서 최종_진짜최종(2).txt"),
             ("PR-04", "PR-04__label_removed.docx", "견적 참고자료 복사본.docx"),
             ("WR-03", "WR-03__photo_of_screen.jpg", "KakaoTalk_20260924_234812.jpg"),
             ("PR-09", "PR-09__crop_center60.png", "스크린샷 2026-09-24 오후 2.32.15.png"),
             ("CM-01", "CM-01__subset_10rows.csv", "연락처 정리 (개인용).csv"),
             ("WR-04", "WR-04__extract_function.py", "과제_참고코드.py")]
    for aid, src, dst in picks:
        s = QUERIES / "positive" / aid / src
        p = QUERIES / "korean_filenames" / dst
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(s, p)
        base = next(r for r in QUERY_ROWS if r["file"] == rel(s))
        add_query(p, 1, aid, base["variant"] + "+korean_name", base["variant_desc"] + " / 한글·공백 파일명", base["difficulty"])


# ════════════════════════════════════════════════════════════════
# 7) 정책 · 사용자 · 시나리오 (리스크 스코어링 / 정책 UI 용)
# ════════════════════════════════════════════════════════════════
CHANNELS = ["외부메일", "개인클라우드", "외부메신저", "USB", "생성형AI 업로드", "출력(프린트)", "사내메일", "사내메신저"]

# ── 팀 리스크 공식(위험도 계산 공식/risk_scorer.py, 유정) 입력 형식에 맞춘 매핑 ──
LEVEL_TEAM = {1: "극비", 2: "기밀", 3: "대외비", 0: "일반"}
LEGACY_TEAM = {  # 팀 공식 설계안(risk_demo.py)에서 이미 정한 CONF-001~005 값 그대로 사용
    "CONF-001": ("기밀", "하드웨어설계팀", ["하드웨어설계팀"], ["팀장", "개발자"]),
    "CONF-002": ("대외비", "경영지원팀", ["경영지원팀"], ["팀장", "임원"]),
    "CONF-003": ("기밀", "물류운영팀", ["물류운영팀", "플랫폼개발팀"], ["개발자", "팀장"]),
    "CONF-004": ("대외비", "마케팅팀", ["마케팅팀", "영업1팀"], ["팀원", "팀장"]),
    "CONF-005": ("기밀", "플랫폼개발팀", ["플랫폼개발팀", "물류운영팀"], ["개발자"]),
}
CONTENT_TYPE = {"document": "text_document", "confidential_document": "text_document", "pii": "text_document",
                "source_code": "source_code", "drawing": "image", "confidential_image": "image"}
# 쿼리 변형 → 팀 공식의 변형 유형(T 계수 표) 이름
VARIANT_TEAM = {"rotation": "회전", "crop": "크롭", "brightness": "밝기색상보정", "grayscale": "밝기색상보정",
                "jpeg": "밝기색상보정", "noise": "밝기색상보정", "resize": "크롭", "screenshot": "캡처재촬영",
                "photo_of_screen": "캡처재촬영", "messenger_capture": "캡처재촬영", "watermark": "워터마크추가",
                "mask_label": "워터마크제거", "label_removed": "워터마크제거", "flip_h": "회전"}


def team_variant(v: str) -> str:
    for k, t in VARIANT_TEAM.items():
        if v.startswith(k):
            return t
    return "원본" if v.startswith("original") else "기타"


def role_of(dept: str, rank: str) -> str:
    if rank == "이사":
        return "임원"
    if rank in ("차장", "부장"):
        return "팀장"
    return "개발자" if dept in ("플랫폼개발팀", "하드웨어설계팀", "정보보호팀") else "팀원"


def team_asset_meta(a: dict) -> dict:
    """confidential_assets_metadata.json 한 건 (팀 설계안 6장 스키마)."""
    aid = a["asset_id"]
    if aid in LEGACY_TEAM:
        lvl, dept, depts, roles = LEGACY_TEAM[aid]
    else:
        lvl, dept = LEVEL_TEAM[a["security_level"]], a["owner_dept"]
        extra = {"BP": "전략기획실", "PR": "영업1팀", "AP": "재무회계팀"}.get(aid.split("-")[0], dept)
        depts = sorted({dept, extra})
        roles = {"극비": ["팀장", "임원"], "기밀": ["팀장", "임원", "개발자"] if a["data_type"] == "source_code"
                 else ["팀장", "임원"], "대외비": ["팀원", "개발자", "팀장", "임원"]}[lvl]
    return {"doc_id": aid, "title": a["title"], "content_type": CONTENT_TYPE[a["data_type"]], "data_type": a["data_type"],
            "doc_type": a["doc_type"], "confidentiality_level": lvl, "department": dept, "allowed_departments": depts,
            "allowed_roles": roles, "status": "active", "is_whitelisted": False, "file": a["file"],
            "page_image": a.get("page_image", "")}


def build_policy():
    emp = list(csv.reader(open(REGISTRY / DOC_TYPE_DIR["CM"] / "CM-01_employees_master.csv", encoding="utf-8-sig")))
    rnd = random.Random(SEED + 7)
    users = [["user_id", "성명", "department", "직급", "role", "보안인가등급", "퇴사예정", "최근90일_경고횟수"]]
    for r in emp[1:]:
        users.append([r[0], r[1], r[2], r[3], role_of(r[2], r[3]), r[12], "Y" if rnd.random() < 0.05 else "N",
                      rnd.choices([0, 1, 2, 4], weights=[80, 12, 6, 2])[0]])
    write_csv(POLICY / "users.csv", users)
    meta = {a["asset_id"]: team_asset_meta(a) for a in ASSETS}
    write_text(POLICY / "confidential_assets_metadata.json", json.dumps(meta, ensure_ascii=False, indent=1))
    for a in ASSETS:                                   # 매니페스트에도 팀 등급 표기 추가
        a["confidentiality_level"] = meta[a["asset_id"]]["confidentiality_level"]
    for q in QUERY_ROWS:
        q["variant_type"] = team_variant(q["variant"]) if q["label"] else ""
    return users


# 팀 설계안 7장 정책표 (등급 × 권한) — 강한 매칭·원본 기준. tune_weights.py 의 BASE 와 동일
POLICY_TABLE = {"일반": [0, 0, 0], "대외비": [0, 1, 1], "기밀": [1, 1, 2], "극비": [1, 2, 2]}
DECISION_KO = ["안전", "경고", "차단"]


def desired_decision(level, perm_idx, variant_type, difficulty):
    """정책표 기반 '정답 판정' (tune_weights.desired 와 같은 규칙: 우회 흔적 → 상향, 애매한 매칭 → 하향)."""
    d = POLICY_TABLE[level][perm_idx]
    if level != "일반" and variant_type in ("캡처재촬영", "워터마크제거"):
        d = min(2, d + 1)
    if difficulty == "hard":
        d = max(0, d - 1)
    return DECISION_KO[d]


def build_scenarios(users):
    """반출 시도 로그 240건. desired_decision = 팀 정책표 기준 정답. (실제 점수 판정은 data_gen/score_scenarios.py)"""
    rnd = random.Random(SEED + 11)
    meta = json.loads((POLICY / "confidential_assets_metadata.json").read_text(encoding="utf-8"))
    rows = [["event_id", "timestamp", "user_id", "성명", "department", "role", "퇴사예정", "channel", "file", "label",
             "matched_asset", "confidentiality_level", "permission", "variant_type", "difficulty", "업무시간외",
             "scenario_intent", "desired_decision"]]
    intents = [("정상 업무 공유", ["사내메일", "사내메신저"], 45), ("실수로 외부 발송", ["외부메일", "외부메신저"], 20),
               ("의도적 유출 시도", ["개인클라우드", "USB", "외부메신저", "생성형AI 업로드"], 20), ("무관 파일 전송", CHANNELS, 15)]
    pos = [q for q in QUERY_ROWS if q["label"] == 1]
    neg = [q for q in QUERY_ROWS if q["label"] == 0]
    for i in range(1, 241):
        intent, chans, _ = rnd.choices(intents, weights=[w for *_, w in intents])[0]
        q = rnd.choice(neg if intent == "무관 파일 전송" else pos)
        aid = q["original_id"]
        m = meta.get(aid)
        u = rnd.choice(users[1:])
        if intent == "정상 업무 공유" and m and rnd.random() < 0.85:        # 대부분 권한 있는 사람이 공유
            cand = [x for x in users[1:] if x[2] in m["allowed_departments"] and x[4] in m["allowed_roles"]]
            u = rnd.choice(cand) if cand else u
        if intent == "의도적 유출 시도" and rnd.random() < 0.3:
            u = rnd.choice([x for x in users[1:] if x[6] == "Y"] or users[1:])
        ch = rnd.choice(chans)
        hour = rnd.choice(range(23, 30)) % 24 if intent == "의도적 유출 시도" and rnd.random() < 0.6 else rnd.randint(9, 18)
        if m:
            dept_ok = u[2] in m["allowed_departments"] or u[2] == m["department"]
            role_ok = u[4] in m["allowed_roles"]
            perm_idx = 0 if dept_ok and role_ok else (1 if dept_ok or role_ok else 2)
            lvl = m["confidentiality_level"]
            desired = desired_decision(lvl, perm_idx, q.get("variant_type", ""), q["difficulty"])
            perm = ["허가", "부분허가", "비허가"][perm_idx]
        else:
            lvl, perm, desired = "", "", "안전"
        rows.append([f"EVT-{i:04d}", f"2026-10-{rnd.randint(1, 28):02d} {hour:02d}:{rnd.randint(0, 59):02d}", u[0], u[1],
                     u[2], u[4], u[6], ch, q["file"], q["label"], aid, lvl, perm, q.get("variant_type", ""),
                     q["difficulty"], "Y" if hour >= 22 or hour < 6 else "N", intent, desired])
    write_csv(SCENARIOS / "upload_events.csv", rows)


# ── 등록용 변형본: 팀 공식의 T(우회 의도) 계산에는 '어떤 변형 벡터에 매칭됐는지'가 필요 ──
#    쿼리 변형과 강도를 다르게 해서 등록 (같은 파일을 등록·검사하는 부정행위 방지)
REG_VARIANTS = [("회전", lambda im: t_rotate(im, 30)), ("크롭", lambda im: t_crop(im, 0.75)),
                ("밝기색상보정", lambda im: ImageEnhance.Brightness(im.convert("RGB")).enhance(0.75)),
                ("캡처재촬영", lambda im: t_perspective(im.rotate(-4, expand=True, fillcolor="white")))]


def build_registry_variants():
    rows = [["asset_id", "variant_type", "file"]]
    for a in ASSETS:
        src = OUT / a["file"] if a["file"].endswith(".png") else (OUT / a["page_image"] if a.get("page_image") else None)
        if not src:
            continue
        im = Image.open(src).convert("RGB")
        rows.append([a["asset_id"], "원본", rel(src)])
        for name, f in REG_VARIANTS:
            p = REGISTRY / "_variants" / f"{a['asset_id']}__{name}.png"
            save_img(f(im), p)
            rows.append([a["asset_id"], name, rel(p)])
    write_csv(MANIFEST / "registry_variants.csv", rows)


# ════════════════════════════════════════════════════════════════
# 8) 매니페스트 · split
# ════════════════════════════════════════════════════════════════
def assign_splits():
    """원본 자산 단위로 calib(임계값·가중치 튜닝용) / test(최종 평가용) 를 나눈다 → 같은 원본의 변형이 양쪽에 섞이지 않음."""
    rnd = random.Random(SEED + 3)
    by_type: dict[str, list[str]] = {}
    for a in ASSETS:
        by_type.setdefault(a["data_type"], []).append(a["asset_id"])
    split = {}
    for t, ids in by_type.items():
        ids = sorted(ids)
        rnd.shuffle(ids)
        for i, aid in enumerate(ids):
            split[aid] = "calib" if i % 2 == 0 else "test"
    for a in ASSETS:
        a["split"] = split[a["asset_id"]]
        a["page_image"] = rel(PAGE_IMAGES[a["asset_id"]]) if a["asset_id"] in PAGE_IMAGES else ""
    negs = [q for q in QUERY_ROWS if q["label"] == 0]
    rnd.shuffle(negs)
    for i, q in enumerate(negs):
        q["split"] = "calib" if i % 2 == 0 else "test"
    for q in QUERY_ROWS:
        if q["label"] == 1:
            q["split"] = split[q["original_id"]]
    for i, q in enumerate(sorted(QUERY_ROWS, key=lambda r: r["file"]), 1):
        mod = {"image": "IMG", "text": "TXT"}[q["modality"]]
        q["query_id"] = f"Q-{'POS' if q['label'] else 'NEG'}-{mod}-{i:04d}"


def write_manifests():
    MANIFEST.mkdir(parents=True, exist_ok=True)
    a_cols = ["asset_id", "doc_type", "data_type", "matching", "title", "file", "format", "security_level",
              "security_level_name", "owner_dept", "author", "created_at", "confidentiality_level", "detection_path", "related_assets", "page_image", "split"]
    q_cols = ["query_id", "file", "label", "original_id", "variant", "variant_desc", "difficulty", "modality", "format",
              "expected_decision", "variant_type", "split", "note"]
    qs = sorted(QUERY_ROWS, key=lambda r: r["query_id"])
    write_csv(MANIFEST / "assets.csv", [a_cols] + [[a[c] for c in a_cols] for a in ASSETS])
    write_csv(MANIFEST / "queries.csv", [q_cols] + [[q.get(c, "") for c in q_cols] for q in qs])

    types = ["document", "confidential_document", "drawing", "source_code", "pii", "confidential_image"]
    mat = [["문서유형"] + types + ["합계"]]
    for dt in ["사업계획서", "업무보고서", "제안서", "품의서", "공통"]:
        row = [dt]
        for t in types:
            n = sum(1 for a in ASSETS if a["doc_type"].startswith(dt) and a["data_type"] == t)
            m = MATCHING.get({"사업계획서": "BP", "업무보고서": "WR", "제안서": "PR", "품의서": "AP"}.get(dt, "CM"), {}).get(t, "")
            row.append(f"{n} ({m})" if m else str(n))
        row.append(sum(1 for a in ASSETS if a["doc_type"].startswith(dt)))
        mat.append(row)
    write_csv(MANIFEST / "doc_type_matrix.csv", mat)

    from openpyxl import Workbook
    wb = Workbook()
    for title, cols, rows in [("assets", a_cols, ASSETS), ("queries", q_cols, qs)]:
        ws = wb.active if title == "assets" else wb.create_sheet(title)
        ws.title = title
        ws.append(cols)
        for r in rows:
            ws.append([r.get(c, "") for c in cols])
    ws = wb.create_sheet("doc_type_matrix")
    for r in mat:
        ws.append(r)
    wb.save(MANIFEST / "metadata_hanbit.xlsx")


def write_company_profile():
    lines = [f"# {COMPANY['name']} 회사 프로필 (가상)", "", f"- 영문명: {COMPANY['name_en']}", f"- 대표이사: {COMPANY['ceo']}",
             f"- 설립: {COMPANY['founded']}", f"- 본사: {COMPANY['hq']}", f"- 물류센터: {COMPANY['center']}",
             f"- 임직원: {COMPANY['employees']}명 / 2025 매출 {COMPANY['revenue_2025']}억 원 / 2026(E) {COMPANY['revenue_2026e']}억 원",
             f"- 도메인: {COMPANY['domain']} (예약 도메인 .example)", "", "## 사업 영역"]
    lines += [f"- {b}" for b in COMPANY["business"]]
    lines += ["", "## 비밀 프로젝트", f"- {COMPANY['secret_project']} (출시 예정 2027-05-20, 1급 영업비밀)", "", "## 조직",
              ", ".join(DEPARTMENTS), "", "## 문서 작성자로 등장하는 인물 (1~5주차 데이터와 동일)"]
    lines += [f"- {n}: {d} {r}" for n, (d, r) in GP.AUTHORS.items()]
    lines += ["", "## 가상 외부 기업", "- 경쟁사: 로지웨이브, 스마트큐브물류, 넥스트WMS",
              "- 제안 대상: (주)미래로지스 (평택센터)", "- 협력업체: (주)세진정밀(사출), 코어서버시스템(주)(서버), 한성광학(주)(카메라), "
              "(주)이음소프트(라벨링), (주)다온네트웍스", "", "## 세계관 연결 (문서 간 수치 일치)",
              "- 사업계획서(BP-01) HB-Vision 출시 2027-05-20 ↔ 사업 구상도(BP-04) ↔ 재무추정(BP-07) BEP 22개 센터",
              "- 업무보고서(WR-01) 9/8 장애 ↔ 장애보고서(WR-02) ↔ 커밋 로그(WR-05) ↔ API 코드(PR-05) 기간 조건",
              "- 제안서(PR-01) 견적 8.848억 ↔ 원가표(PR-04) ↔ 투입인력(PR-08) ↔ 구성도(PR-02/03)",
              "- 품의서(AP-01) 세진정밀 9,870만 원 ↔ 비교견적(AP-03) ↔ 통장 사본(AP-04) ↔ 거래처 정보(AP-08) ↔ 도면 Rev.C(CONF-001)"]
    write_text(OUT / "company_profile.md", "\n".join(lines) + "\n")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for child in OUT.iterdir():          # baseline/ (측정 결과)는 유지
        if child.name != "baseline":
            shutil.rmtree(child) if child.is_dir() else child.unlink()
    print("문서...");       build_documents()        # noqa: E702
    print("소스코드...");   build_code()             # noqa: E702
    print("개인정보...");   build_pii()              # noqa: E702
    print("이미지...");     build_images()           # noqa: E702
    print("1~5주차...");   build_legacy()           # noqa: E702
    print("음성...");       build_negatives()        # noqa: E702
    build_korean_filenames()
    assign_splits()
    users = build_policy()
    build_scenarios(users)
    write_manifests()
    print("등록용 변형본...")
    build_registry_variants()
    write_company_profile()
    shutil.copy2(Path(__file__).with_name("README_dataset.md"), OUT / "README.md")
    pos = sum(q["label"] for q in QUERY_ROWS)
    print(f"완료: 원본 {len(ASSETS)}건 / 양성 쿼리 {pos}건 / 음성 쿼리 {len(QUERY_ROWS) - pos}건 → {OUT}")


def variants_only():
    """등록용 변형본만 다시 만들기 (git 에는 용량 때문에 올리지 않음). 원본 이미지에서 폰트 없이 만들어서 OS 와 무관하게 같음."""
    ASSETS[:] = list(csv.DictReader(open(MANIFEST / "assets.csv", encoding="utf-8-sig")))
    build_registry_variants()
    print(f"등록용 변형본 생성 완료 → {REGISTRY / '_variants'}")


if __name__ == "__main__":
    variants_only() if "--variants-only" in sys.argv else main()
