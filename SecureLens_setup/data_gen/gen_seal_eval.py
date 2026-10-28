"""
인감 평가 세트 생성 (9주차, 2026-10-27) — 7주차 피드백 "한문 인감·문서 안에 박힌 인감도 잡는가"

dataset_hanbit/seal_eval/
  registry/AP-11_corporate_seal_hanja.png   한문 법인 인감 (株式會社 / 韓光技術 / 代表理事印) — 이 평가에서만 추가 등록
  queries/*.png                             문서 속 인감 · 인감 단독 변형 · 음성
  manifest.csv                              query_id, file, label, original_id, kind, split

- 한빛테크의 한문 등록 상호는 가상의 '韓光技術' (config.COMPANY_NAMES 에 함께 등록)
- 타사: 새론전자 / 新論電子 (가상)
- 문서는 공개용 일반 서식(거래 확인서·위임장 등)을 그려 서명란 '(인)' 위에 인감을 찍는다 (곱하기 합성 → 글자 위에 겹침)
- split: 인감 종류·문서 서식 단위로 calib / test 를 나눔 (같은 서식이 양쪽에 섞이지 않게)
실행: python data_gen/gen_seal_eval.py   (시드 고정, 항상 같은 결과)
"""
from __future__ import annotations

import csv
import io
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import font  # noqa: E402
from gen_images import ap05_seal  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dataset_hanbit" / "seal_eval"
HANJA_FONT = "/System/Library/Fonts/Supplemental/AppleMyungjo.ttf"   # macOS 기본 (한자 포함)
RED = (205, 30, 30)
GRAY = (110, 110, 110)


def hfont(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(HANJA_FONT, size)


def hanja_seal(lines=("株式會社", "韓光技術", "代表理事印"), caption=True) -> Image.Image:
    """한문 법인 인감 (AP-05 와 같은 이중 원 양식, 글자만 한문)."""
    img = Image.new("RGB", (900, 900), "white")
    dr = ImageDraw.Draw(img)
    dr.ellipse([100, 100, 800, 800], outline=RED, width=26)
    dr.ellipse([170, 170, 730, 730], outline=RED, width=8)
    f = hfont(96)
    for i, t in enumerate(lines):
        dr.text((450 - dr.textlength(t, font=f) / 2, 250 + i * 125), t, font=f, fill=RED)
    img = img.filter(ImageFilter.GaussianBlur(1.2))
    if caption:
        ImageDraw.Draw(img).text((250, 830), "법인인감 이미지 · 가상 견본", font=font(34), fill=GRAY)
    return img


SEALS = {
    "ours_hangul": lambda: ap05_seal(),
    "ours_hanja": lambda: hanja_seal(),
    "other_hangul": lambda: ap05_seal("주식회사", "새론전자", "대표이사인"),
    "other_hanja": lambda: hanja_seal(("株式會社", "新論電子", "代表理事印")),
}

FORMS = {   # 공개용 일반 서식 (기밀 아님)
    "거래 확인서": ["아래 거래 내역이 사실과 다름없음을 확인합니다.", "거래 기간: 2026년 9월 1일 ~ 9월 30일",
                "품목: 사무용품 일체 (견적서 별첨)", "결제 조건: 월말 마감 후 익월 10일 지급"],
    "위임장": ["본인은 아래 사람에게 다음 사항을 위임합니다.", "위임 사항: 사업자 등록 정보 변경 신청",
            "수임인: 홍길동 (총무팀)", "위임 기간: 2026년 10월 한 달"],
    "견적 회신": ["요청하신 견적에 대해 아래와 같이 회신드립니다.", "유효 기간: 견적일로부터 30일",
              "납기: 발주 후 2주 이내", "부가세 별도, 운반비 포함"],
    "출장 확인서": ["아래 직원이 업무 협의차 당사를 방문하였음을 확인합니다.", "방문 일시: 2026년 10월 7일 14:00",
               "방문 목적: 설비 점검 일정 협의", "확인자: 시설관리팀"],
    "납품 확인서": ["아래 물품의 납품을 확인합니다.", "납품일: 2026년 10월 15일", "수량: 박스 20개 (검수 완료)",
               "비고: 파손 없음"],
    "회의 참석 확인서": ["아래 회의에 참석하였음을 확인합니다.", "회의명: 지역 상공회의소 정기 간담회",
                  "일시: 2026년 10월 20일 10:00", "장소: 상공회의소 3층 회의실"],
}
CALIB_FORMS = {"거래 확인서", "위임장", "견적 회신"}


def form_page(title: str, lines: list[str], issuer: str, red_title: bool = False) -> tuple[Image.Image, tuple[int, int]]:
    """서식 1장과 서명란 '(인)' 위치."""
    img = Image.new("RGB", (1240, 1754), "white")
    dr = ImageDraw.Draw(img)
    f = font(64, True)
    dr.text((620 - dr.textlength(title, font=f) / 2, 160), title, font=f, fill=RED if red_title else "black")
    if red_title:   # 음성: 붉은 제목·붉은 상자 (인감 아님)
        dr.rectangle([120, 300, 1120, 380], outline=RED, width=5)
        dr.text((150, 318), "※ 중요 안내: 제출 기한을 꼭 지켜 주세요", font=font(36, True), fill=RED)
    for i, t in enumerate(lines):
        dr.text((140, 460 + i * 90), t, font=font(38), fill="black")
    dr.line([140, 900, 1100, 900], fill=(200, 200, 200), width=2)
    dr.text((140, 1300), "2026년 10월   일", font=font(40), fill="black")
    dr.text((140, 1420), issuer, font=font(44, True), fill="black")
    dr.text((140, 1500), "대표이사   김  ○  ○", font=font(44), fill="black")
    dr.text((900, 1500), "(인)", font=font(44), fill="black")
    dr.text((140, 1660), "※ 가상 데이터 · 데이터셋 테스트용 견본", font=font(26), fill=GRAY)
    return img, (940, 1520)


def stamp(page: Image.Image, seal: Image.Image, center: tuple[int, int], size: int, angle: float) -> Image.Image:
    """인감을 곱하기 합성으로 찍음 (흰 바탕은 투명, 붉은 잉크만 남고 아래 글자와 겹침)."""
    s = seal.crop((80, 80, 820, 820)).resize((size, size), Image.LANCZOS).rotate(angle, fillcolor="white")
    x, y = center[0] - size // 2, center[1] - size // 2
    base = np.asarray(page, dtype=np.float32)
    region = base[y:y + size, x:x + size]
    ink = np.asarray(s, dtype=np.float32) / 255.0
    base[y:y + size, x:x + size] = region * (0.15 + 0.85 * ink)
    return Image.fromarray(base.clip(0, 255).astype(np.uint8))


def degrade(img: Image.Image, how: str, rng: random.Random) -> Image.Image:
    if how == "scan":      # 스캔: 살짝 기울고 회색 바탕·흐림
        img = img.rotate(rng.uniform(-2, 2), fillcolor=(235, 235, 235), expand=False).filter(ImageFilter.GaussianBlur(0.8))
    elif how == "jpeg":
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=35)
        img = Image.open(io.BytesIO(buf.getvalue())).convert("RGB")
    elif how == "small":   # 메신저 전송처럼 축소
        img = img.resize((img.width // 2, img.height // 2), Image.LANCZOS)
    return img


def main():
    rng = random.Random(20261027)
    (OUT / "registry").mkdir(parents=True, exist_ok=True)
    (OUT / "queries").mkdir(parents=True, exist_ok=True)
    hanja_seal().save(OUT / "registry" / "AP-11_corporate_seal_hanja.png")

    rows = []

    def add(name: str, img: Image.Image, label: int, original: str, kind: str, split: str):
        f = OUT / "queries" / name
        img.save(f)
        rows.append({"query_id": f"SEAL-{len(rows) + 1:03d}", "file": f"seal_eval/queries/{name}", "label": label,
                     "original_id": original, "kind": kind, "split": split})

    seal_imgs = {k: v() for k, v in SEALS.items()}
    issuers = ["주식회사 한빛테크", "(주)한빛테크", "주식회사 새론전자", "(주)새론전자", "주식회사 한빛테크", "(주)새론전자"]
    degrades = ["none", "scan", "jpeg", "small", "none", "scan"]
    original = {"ours_hangul": "AP-05", "ours_hanja": "AP-11", "other_hangul": "", "other_hanja": ""}
    # 1) 문서 속 인감: 인감 4종 × 서식 6종 (크기·각도·열화 다양)
    for kind, seal_img in seal_imgs.items():
        for j, (title, lines) in enumerate(FORMS.items()):
            ours = kind.startswith("ours")
            issuer = ("주식회사 한빛테크", "(주)한빛테크")[j % 2] if ours else ("주식회사 새론전자", "(주)새론전자")[j % 2]
            page, at = form_page(title, lines, issuer)
            size, angle = rng.randint(170, 260), rng.uniform(-15, 15)
            img = degrade(stamp(page, seal_img, at, size, angle), degrades[j], rng)
            add(f"doc_{kind}_{j + 1}.png", img, int(ours), original[kind], f"문서속_{kind}",
                "calib" if title in CALIB_FORMS else "test")
    # 2) 한문 인감 단독 변형 (기존 데이터셋의 한글 인감 변형과 같은 종류)
    h = seal_imgs["ours_hanja"]
    variants = {"rotation_15": h.rotate(15, fillcolor="white"),
                "crop_center60": h.crop((180, 180, 720, 720)).resize((900, 900)),
                "jpeg_q15": degrade(h, "jpeg", rng),
                "screenshot_small": h.resize((300, 300), Image.LANCZOS)}
    for i, (v, img) in enumerate(variants.items()):
        add(f"hanja_seal__{v}.png", img, 1, "AP-11", "한문인감_단독변형", "calib" if i < 2 else "test")
    o = seal_imgs["other_hanja"]
    add("other_hanja_seal__rotation_15.png", o.rotate(15, fillcolor="white"), 0, "", "타사한문인감_단독", "calib")
    add("other_hanja_seal__jpeg_q15.png", degrade(o, "jpeg", rng), 0, "", "타사한문인감_단독", "test")
    # 3) 음성: 인감 없는 서식 · 붉은 제목/상자만 있는 서식
    for j, (title, lines) in enumerate(FORMS.items()):
        split = "calib" if title in CALIB_FORMS else "test"
        add(f"doc_noseal_{j + 1}.png", form_page(title, lines, issuers[j])[0], 0, "", "인감없음", split)
        add(f"doc_redtext_{j + 1}.png", form_page(title, lines, issuers[j], red_title=True)[0], 0, "", "붉은글씨_인감아님", split)

    with open(OUT / "manifest.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"seal_eval: 등록 1건, 쿼리 {len(rows)}건 (양성 {sum(r['label'] for r in rows)}) → {OUT}")


if __name__ == "__main__":
    main()
