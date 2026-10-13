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


def text_quality(text: str) -> float:
    """
    문자(한글·영문) 중 단어처럼 이어진 글자(한글 2자+, 영문 4자+)의 비율 (0~1). 쓰레기 OCR 판별용.
    숫자는 제외: 잘못된 각도에서 "131013 13807" 같은 숫자 잡음이 많이 읽히기 때문.
    """
    letters = len(re.findall(r"[가-힣A-Za-z]", text))
    if letters == 0:
        return 0.0
    good = sum(len(m) for m in re.findall(r"[가-힣]{2,}|[A-Za-z]{4,}", text))
    return good / letters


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
    quality = text_quality(text)
    # eff: 각도 선택 기준. 쓰레기 글자가 많이 읽힌 각도보다 제대로 된 단어가 읽힌 각도를 고른다.
    return {"text": text, "score": score, "chars": _meaningful_len(text), "quality": quality,
            "eff": score * quality}


_executor = None


def _pool():
    global _executor
    if _executor is None:
        from concurrent.futures import ThreadPoolExecutor
        _executor = ThreadPoolExecutor(max_workers=config.OCR_WORKERS)
    return _executor


def extract_text(image: Image.Image, try_rotations: bool = True, rectified: Image.Image | None = None) -> dict:
    """
    반환: {"text": 정리된 텍스트, "angle": 채택된 보정 각도, "chars": 유효 글자 수,
           "quality": 글자 품질(0~1), "mirror": 좌우 반전을 되돌렸는지, "rectified": 원근 보정본을 읽었는지}
    rectified: 원근 보정한 이미지(ai/rectify.py). 원본이 잘 안 읽힐 때 회전 재시도보다 먼저 읽어 본다.
    """
    base = _prepare(image)
    best = {**_ocr_once(base), "angle": 0, "gamma": 1.0, "mirror": False, "rectified": False}
    weak = best["score"] < config.OCR_MIN_CHARS or best["quality"] < config.OCR_MIN_QUALITY

    if weak and rectified is not None:
        # 모니터 촬영: 보정본이 제대로 읽히면 원본의 회전·반전 재시도는 생략 (정확도·속도 모두 개선)
        r = {**extract_text(rectified, try_rotations), "rectified": True}
        if r["eff"] > best["eff"]:
            best = r
        if best["score"] >= config.OCR_MIN_CHARS and best["quality"] >= config.OCR_MIN_QUALITY:
            try_rotations = False

    if try_rotations and (best["score"] < config.OCR_MIN_CHARS or best["quality"] < config.OCR_MIN_QUALITY):
        # 재시도 후보: ① 밝기 과다로 글자가 흐려진 경우 → 감마 보정으로 어둡게
        #             ② 좌우 반전된 경우 → 다시 뒤집기
        #             ③ 회전된 경우 → 여러 각도로 되돌리기
        g = config.OCR_RETRY_GAMMA
        retries = ([(0, g, False)] + ([(0, 1.0, True)] if config.OCR_TRY_MIRROR else [])
                   + [(a, 1.0, False) for a in config.OCR_RETRY_ANGLES])
        def variant(angle, gamma, mirror):
            img = base if gamma == 1.0 else base.point(lambda p: int(255 * (p / 255) ** gamma))
            if mirror:
                img = ImageOps.mirror(img)
            if angle:
                img = img.rotate(angle, expand=True, fillcolor=255)
            return img

        # 속도 개선(7주차): 재시도를 OCR_WORKERS 개씩 동시에 실행 (Tesseract 는 별도 프로세스라 코어를 나눠 씀).
        # 결과는 순서대로 비교하고 조기 종료 지점도 같으므로, 한 개씩 돌릴 때와 같은 결과가 나온다.
        k = max(1, config.OCR_WORKERS)
        done = False
        for i in range(0, len(retries), k):
            chunk = retries[i:i + k]
            if k == 1:
                outs = [_ocr_once(variant(*chunk[0]))]
            else:
                outs = list(_pool().map(lambda c: _ocr_once(variant(*c)), chunk))
            for (angle, gamma, mirror), r in zip(chunk, outs):
                if r["eff"] > best["eff"]:
                    best = {**r, "angle": angle, "gamma": gamma, "mirror": mirror, "rectified": False}
                # 충분히 (제대로 된 단어로) 읽혔으면 조기 종료
                if best["eff"] >= config.OCR_MIN_CHARS * 3 and best["quality"] >= config.OCR_MIN_QUALITY:
                    done = True
                    break
            if done:
                break

    if best["chars"] < config.OCR_EMPTY_THRESHOLD:
        best["text"] = ""  # 사실상 OCR 결과 없음 → CLIP 단독 판단 대상
    return best
