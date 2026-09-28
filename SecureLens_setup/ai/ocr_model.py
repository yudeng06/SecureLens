"""
OCR 모듈 (Tesseract, Python에서 pytesseract로 호출)

- Tesseract 엔진은 OS에 별도 설치된 프로그램이며 Ollama와 무관하다.
- 회전된 이미지는 0°에서 글자가 거의 안 읽히므로, 여러 각도로 재시도하여
  가장 많이 읽힌 결과를 채택한다.
"""
from __future__ import annotations

import os
import re

# Tesseract(OpenMP)와 PyTorch 스레드가 경쟁하면 OCR 이 수십~수백 배 느려지는 경우가 있음
# → Tesseract 공식 권장대로 OCR 프로세스 스레드를 1개로 제한
os.environ.setdefault("OMP_THREAD_LIMIT", "1")

import pytesseract
from PIL import Image, ImageOps

import config
from ai.clip_model import rotate_white

pytesseract.pytesseract.tesseract_cmd = config.TESSERACT_CMD


def _prepare(image: Image.Image) -> Image.Image:
    """흑백 변환 + 긴 변 축소 (CPU 속도 확보)."""
    img = rotate_white(image, 0).convert("L")  # 투명 배경 → 흰 배경
    w, h = img.size
    scale = config.OCR_MAX_SIDE / max(w, h)
    if scale < 1:
        img = img.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
    return ImageOps.autocontrast(img)


def clean_text(text: str) -> str:
    """OCR 잡음 정리: 공백 정규화, 한글/영문/숫자/기본 기호만 유지."""
    text = re.sub(r"[^\w가-힣\s.,:/()\-+%·]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _meaningful_len(text: str) -> int:
    """한글·영문·숫자 글자 수 (잡음 기호 제외)."""
    return len(re.findall(r"[가-힣A-Za-z0-9]", text))


def _join_hangul(text: str) -> str:
    """Tesseract 한국어 결과의 '무 선 핸 드' 같은 글자 사이 공백 제거."""
    return re.sub(r"(?<=[가-힣]) (?=[가-힣])", "", text)


def _ocr_once(img: Image.Image) -> dict:
    """
    OCR 1회. 신뢰도(conf)가 낮은 단어는 버린다.
    score = 신뢰도 높은 단어들의 유효 글자 수 합 → 회전 각도 선택 기준
    (잘못된 각도에서는 쓰레기 문자가 많이 나오지만 신뢰도가 낮다)
    """
    data = pytesseract.image_to_data(img, lang=config.OCR_LANG,
                                     output_type=pytesseract.Output.DICT)
    words, score = [], 0
    for word, conf in zip(data["text"], data["conf"]):
        conf = float(conf)
        if not word.strip() or conf < config.OCR_MIN_CONF:
            continue
        words.append(word)
        score += _meaningful_len(word) * conf / 100
    text = _join_hangul(clean_text(" ".join(words)))
    return {"text": text, "score": score, "chars": _meaningful_len(text)}


def extract_text(image: Image.Image, try_rotations: bool = True) -> dict:
    """
    반환: {"text": 정리된 텍스트, "angle": 채택된 보정 각도, "chars": 유효 글자 수}
    """
    base = _prepare(image)
    best = {**_ocr_once(base), "angle": 0, "gamma": 1.0}

    if try_rotations and best["score"] < config.OCR_MIN_CHARS:
        # 재시도 후보: ① 밝기 과다로 글자가 흐려진 경우 → 감마 보정으로 어둡게
        #             ② 회전된 경우 → 여러 각도로 되돌리기
        g = config.OCR_RETRY_GAMMA
        retries = [(0, g)] + [(a, 1.0) for a in config.OCR_RETRY_ANGLES]
        for angle, gamma in retries:
            img = base if gamma == 1.0 else base.point(lambda p: int(255 * (p / 255) ** gamma))
            if angle:
                img = img.rotate(angle, expand=True, fillcolor=255)
            r = _ocr_once(img)
            if r["score"] > best["score"]:
                best = {**r, "angle": angle, "gamma": gamma}
            if best["score"] >= config.OCR_MIN_CHARS * 3:  # 충분히 읽혔으면 조기 종료
                break

    if best["chars"] < config.OCR_EMPTY_THRESHOLD:
        best["text"] = ""  # 사실상 OCR 결과 없음 → CLIP 단독 판단 대상
    return best
