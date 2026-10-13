"""
모니터·종이 촬영 사진의 원근 보정 (8주차 계획이던 7주차 과제, 2026-10-13)

휴대폰으로 모니터를 찍으면 문서가 사다리꼴로 기울고, 바깥에 어두운 배경(책상·베젤)이 생긴다.
→ 밝은 문서 영역의 네 꼭짓점을 찾아 직사각형으로 펴고, 블러를 줄이기 위해 선명화한다.
문서 영역을 못 찾거나 이미 사진 전체가 문서면(일반 캡처) None 을 돌려 기존 흐름을 그대로 쓴다.
"""
from __future__ import annotations

import cv2
import numpy as np
from PIL import Image, ImageFilter

import config


def _order(pts: np.ndarray) -> np.ndarray:
    """꼭짓점 4개를 좌상·우상·우하·좌하 순서로."""
    s, d = pts.sum(1), np.diff(pts, axis=1).ravel()
    return np.float32([pts[s.argmin()], pts[d.argmin()], pts[s.argmax()], pts[d.argmax()]])


def find_quad(image: Image.Image) -> np.ndarray | None:
    """밝은 문서 영역의 꼭짓점 4개 (원본 좌표). 찾지 못하면 None."""
    a = np.asarray(image.convert("L"))
    h, w = a.shape
    scale = 800 / max(h, w)
    small = cv2.resize(a, (int(w * scale), int(h * scale))) if scale < 1 else a.copy()
    scale = min(scale, 1.0)
    blur = cv2.GaussianBlur(small, (5, 5), 0)
    _, mask = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    c = max(contours, key=cv2.contourArea)
    ratio = cv2.contourArea(c) / (small.shape[0] * small.shape[1])
    if not (config.RECTIFY_MIN_AREA <= ratio <= config.RECTIFY_MAX_AREA):
        return None  # 너무 작으면 문서가 아님, 거의 전체면 이미 반듯한 캡처
    approx = cv2.approxPolyDP(c, 0.02 * cv2.arcLength(c, True), True)
    if len(approx) != 4:
        approx = cv2.boxPoints(cv2.minAreaRect(c))
    return _order(np.asarray(approx, np.float32).reshape(4, 2) / scale)


def rectify(image: Image.Image) -> Image.Image | None:
    """원근 보정 + 선명화된 문서 이미지. 보정이 필요 없거나 실패하면 None."""
    quad = find_quad(image)
    if quad is None:
        return None
    tl, tr, br, bl = quad
    w = int(max(np.linalg.norm(tr - tl), np.linalg.norm(br - bl)))
    h = int(max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr)))
    if w < 200 or h < 200:
        return None
    m = cv2.getPerspectiveTransform(quad, np.float32([[0, 0], [w, 0], [w, h], [0, h]]))
    out = cv2.warpPerspective(np.asarray(image.convert("RGB")), m, (w, h), flags=cv2.INTER_CUBIC)
    return Image.fromarray(out).filter(ImageFilter.UnsharpMask(radius=2, percent=160, threshold=2))
