"""
메신저·화면 캡처 안에 들어 있는 이미지 영역 잘라내기 (8주차, 2026-10-27)

메신저로 기밀 이미지를 보내고 그 대화창을 캡처하면, 원본은 캡처의 일부(사각형)로만 남고
주변은 대화방 배경·말풍선·이름·시각 같은 글자로 채워진다.
→ 전체 이미지로 비교하면 CLIP 점수가 낮아지고, 대화 글자 때문에 '고유 내용 일치' 비율도 떨어져 놓친다.
→ 단색 배경 위에 놓인 가장 큰 사각형 영역(공유된 이미지)을 찾아 따로 잘라 비교에 추가한다.
찾지 못하거나 영역이 너무 작거나·전체에 가까우면 None (기존 흐름 그대로).
"""
from __future__ import annotations

import cv2
import numpy as np
from PIL import Image

import config


def find_box(image: Image.Image) -> tuple[int, int, int, int] | None:
    """배경과 다른 가장 큰 사각형 영역 (left, top, right, bottom, 원본 좌표). 없으면 None."""
    a = np.asarray(image.convert("RGB")).astype(np.int16)
    h, w = a.shape[:2]
    scale = min(600 / max(h, w), 1.0)
    small = cv2.resize(a.astype(np.uint8), (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA).astype(np.int16)
    sh, sw = small.shape[:2]
    border = np.concatenate([small[:3].reshape(-1, 3), small[-3:].reshape(-1, 3),
                             small[:, :3].reshape(-1, 3), small[:, -3:].reshape(-1, 3)])
    bg = np.median(border, axis=0)
    # 배경이 단색(대화방·바탕화면)일 때만: 테두리 픽셀 대부분이 배경색과 같아야 함
    if (np.abs(border - bg).max(1) <= config.EMBED_BG_TOL).mean() < config.EMBED_BG_UNIFORM:
        return None
    mask = (np.abs(small - bg).max(2) > config.EMBED_BG_TOL).astype(np.uint8) * 255
    # 작은 틈만 메움 (크게 메우면 바로 위 말풍선과 붙어 사각형이 아니게 됨)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    for c in contours:
        x, y, bw, bh = cv2.boundingRect(c)
        ratio = bw * bh / (sw * sh)
        solid = cv2.contourArea(c) / max(bw * bh, 1)      # 사각형에 가까운가 (글자 덩어리는 낮음)
        if config.EMBED_MIN_AREA <= ratio <= config.EMBED_MAX_AREA and solid >= config.EMBED_MIN_SOLID:
            boxes.append((bw * bh, x, y, bw, bh))
    if not boxes:
        return None
    _, x, y, bw, bh = max(boxes)
    return int(x / scale), int(y / scale), int((x + bw) / scale), int((y + bh) / scale)


def crop(image: Image.Image) -> Image.Image | None:
    """캡처 안의 이미지 영역. 찾지 못하면 None."""
    box = find_box(image)
    if box is None:
        return None
    l, t, r, b = box
    if r - l < 200 or b - t < 150:
        return None
    return image.crop(box)
