"""
문서 속 인감 검출 (9주차, 2026-10-27) — 7주차 피드백 "문서 안에 박힌 인감·한문 인감도 잡는가"

인감은 문서 전체에서 차지하는 면적이 작아서, 문서 전체 이미지끼리 비교(CLIP)하면 인감 유출을 놓친다.
→ 붉은 잉크(HSV 빨강) 영역 중 정사각형에 가까운 덩어리를 인감 후보로 잘라 낸다.
→ 잘라낸 인감은 '붉은 잉크만 남긴 흑백 그림'으로 정규화한다. 아래 깔린 검은 글자·바탕색이 빠져서,
   등록 인감(흰 바탕 단독 이미지)과 같은 조건에서 비교된다.
→ 인감 안 글자는 한글·한문 모두 읽도록 kor+chi_tra 로 OCR (회사명 일치 확인용).
"""
from __future__ import annotations

import cv2
import numpy as np
import pytesseract
from PIL import Image

import config


def red_mask(image: Image.Image, min_sat: int | None = None) -> np.ndarray:
    """붉은 잉크 픽셀 (HSV: 빨강 색상 · 채도·밝기 기준 이상)."""
    hsv = cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    return ((h <= 10) | (h >= 165)) & (s >= (min_sat or config.SEAL_MIN_SAT)) & (v >= 60)


def ink(crop: Image.Image) -> np.ndarray:
    """인감 잉크 마스크 (10주차: 흐린 인감 보정). JPEG 압축·스캔 흐림·축소로 얇은 한문 획의 채도가 떨어지면
    기준 채도만으로는 획이 끊긴다 → 확실한 붉은 잉크(SEAL_MIN_SAT) 바로 옆(2px)의 연한 붉은 픽셀(SEAL_WEAK_SAT)까지
    이어 붙인다 (이력 임계값). 떨어져 있는 연한 붉은 얼룩은 붙지 않는다."""
    strong = red_mask(crop)
    if not config.SEAL_WEAK_SAT:
        return strong
    near = cv2.dilate(strong.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    return strong | (red_mask(crop, config.SEAL_WEAK_SAT) & near)


def normalize(crop: Image.Image) -> Image.Image:
    """붉은 잉크만 검게, 나머지는 흰색 (아래 글자·바탕·색 차이 제거)."""
    m = ink(crop)
    m = cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((2, 2), np.uint8)).astype(bool)
    side = max(crop.size)
    out = Image.new("L", (side, side), 255)       # 정사각형 캔버스 가운데에 (CLIP 입력 비율 통일)
    out.paste(Image.fromarray(np.where(m, 0, 255).astype(np.uint8)),
              ((side - crop.width) // 2, (side - crop.height) // 2))
    return out.convert("RGB")


def find_seals(image: Image.Image) -> list[dict]:
    """인감 후보: [{"box": (l,t,r,b), "crop": 원본 잘라낸 것, "norm": 정규화 그림, "area_ratio": 이미지 대비 면적}]."""
    img = image.convert("RGB")
    w, h = img.size
    scale = min(1600 / max(w, h), 1.0)
    small = img.resize((int(w * scale), int(h * scale))) if scale < 1 else img
    m = red_mask(small).astype(np.uint8) * 255
    # 원 테두리·글자 획 사이 틈을 메워 인감 하나를 한 덩어리로
    k = max(3, int(min(small.size) * 0.012)) | 1
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    contours, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    out = []
    for c in contours:
        x, y, bw, bh = cv2.boundingRect(c)
        side = max(bw, bh) / scale
        aspect = bw / max(bh, 1)
        fill = cv2.contourArea(c) / max(bw * bh, 1)
        if side < config.SEAL_MIN_SIDE or not (0.7 <= aspect <= 1.43) or fill < config.SEAL_MIN_FILL:
            continue   # 너무 작거나, 정사각형이 아니거나(붉은 밑줄·제목 글자), 속이 빈 상자(붉은 테두리)
        pad = int(0.06 * side)
        box = (max(int(x / scale) - pad, 0), max(int(y / scale) - pad, 0),
               min(int((x + bw) / scale) + pad, w), min(int((y + bh) / scale) + pad, h))
        crop = img.crop(box)
        out.append({"box": box, "crop": crop, "norm": normalize(crop),
                    "area_ratio": (box[2] - box[0]) * (box[3] - box[1]) / (w * h)})
    return sorted(out, key=lambda s: -s["area_ratio"])[:config.SEAL_MAX_PER_IMAGE]


# ── 인영(印影) 대조 ──────────────────────────
# 은행 인감 대조처럼, 잉크 모양을 등록 인감과 겹쳐 본다. 원 테두리는 모든 인감에 공통이라 빼고
# 회사명이 들어가는 가운데 줄(띠)만 비교 → 모양이 같은 타사 인감(새론전자)과 구별된다. 글자를 읽지 않으므로
# 한글·한문·흐린 인감 모두 같은 방식. 회전은 360° 를 2° 간격으로 돌려 가장 잘 맞는 각도를 쓴다.
_N = 300
_yy, _xx = np.mgrid[:_N, :_N]
_BAND = (np.hypot(_yy - _N / 2 + .5, _xx - _N / 2 + .5) < _N * 0.37) & (np.abs(_yy - _N / 2) < _N * 0.085)
_K = np.ones((3, 3), np.uint8)


def ink_mask(norm: Image.Image) -> np.ndarray | None:
    """정규화 그림 → 잉크 영역에 맞춰 자른 _N×_N 이진 마스크."""
    a = (np.asarray(norm.convert("L")) < 128).astype(np.uint8)
    ys, xs = np.nonzero(a)
    if len(ys) < 50:
        return None
    a = a[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    s = max(a.shape)
    c = np.zeros((s, s), np.uint8)
    c[(s - a.shape[0]) // 2:(s - a.shape[0]) // 2 + a.shape[0], (s - a.shape[1]) // 2:(s - a.shape[1]) // 2 + a.shape[1]] = a
    return cv2.resize(c * 255, (_N, _N), interpolation=cv2.INTER_AREA) > 64


def impression_score(q: np.ndarray, t: np.ndarray) -> float:
    """회전 360° + 좌우 반전(반전 캡처 우회)까지 본 인감 대조 점수."""
    return max(_impression(q, t), _impression(q[:, ::-1].copy(), t))


def _impression(q: np.ndarray, t: np.ndarray) -> float:
    """가운데 띠의 잉크 일치도 (0~1, 획 1~2px 어긋남 허용한 F1). 회전은 360° 탐색."""
    ti = t & _BAND
    ti_d = cv2.dilate(ti.astype(np.uint8), _K) > 0
    best = 0.0
    for a in range(-180, 180, 2):          # 인감은 어느 방향으로든 찍히거나 돌려서 보낼 수 있음 (90°·180° 포함)
        m = cv2.getRotationMatrix2D((_N / 2, _N / 2), a, 1)
        qi = (cv2.warpAffine(q.astype(np.uint8), m, (_N, _N)) > 0) & _BAND
        p = (qi & ti_d).sum() / max(qi.sum(), 1)
        r = (ti & (cv2.dilate(qi.astype(np.uint8), _K) > 0)).sum() / max(ti.sum(), 1)
        best = max(best, 2 * p * r / max(p + r, 1e-9))
    return float(best)


def partial_impression(image: Image.Image, t: np.ndarray) -> float | None:
    """[11주차] 잘린 인감 대조: 업로드 전체를 인감 일부로 보고, 등록 인감 마스크 t 를 가운데 기준
    여러 비율(SEAL_PARTIAL_SCALES)로 잘라 가장 잘 맞는 띠 일치도를 돌려준다. 잉크가 거의 없으면 None."""
    q = ink_mask(normalize(image))
    if q is None:
        return None
    best = 0.0
    for f in config.SEAL_PARTIAL_SCALES:
        c = int(_N * f)
        o = (_N - c) // 2
        tc = cv2.resize(t[o:o + c, o:o + c].astype(np.uint8) * 255, (_N, _N), interpolation=cv2.INTER_AREA) > 64
        best = max(best, impression_score(q, tc))
    return best


# 어느 회사 인감에나 들어가는 글자 (각도 선택 기준). 회사명으로 고르면 우리 회사 쪽으로 판정이 쏠리므로 쓰지 않는다.
COMMON_SEAL_CHARS = set("주식회사대표이사인株式會社代表理事印之")


def _ocr(img: Image.Image) -> str:
    return "".join(pytesseract.image_to_string(img, lang=config.SEAL_OCR_LANG, config="--psm 6").split())


def read_text(norm: Image.Image) -> str:
    """인감 글자 (한글·한문). 문서에 찍힌 인감은 기울어 있으므로 SEAL_OCR_ANGLES 로 돌려 읽고,
    공통 글자(주식회사·代表理事印 등)가 가장 많이 읽힌 각도를 고른다."""
    big = norm.resize((600, 600), Image.LANCZOS)
    best, best_hits = "", -1
    for a in config.SEAL_OCR_ANGLES:
        t = _ocr(big.rotate(a, fillcolor="white") if a else big)
        hits = sum(ch in COMMON_SEAL_CHARS for ch in t)
        if hits > best_hits:
            best, best_hits = t, hits
        if best_hits >= 7:      # 공통 글자 대부분이 읽힘 → 더 돌릴 필요 없음
            break
    return best
