"""
도면 일부 대조 (14주차, 2026-12-02) — 기말 피드백 "기업은 인감보다 도면 유출에 더 민감, 도면을 잘 잡는 기능 필요"

문제: 도면의 모서리·일부만 잘라 내보내면 CLIP(그림 전체 분위기)과 OCR(도면은 글자가 적음)이 모두 약해진다.
     (11-10 이미지 평가: 도면 변형 64건 중 유일한 미탐 = PCB 배치도 모서리 25% 크롭, 점수 0.67 → 통과)
방법: 선 위주인 도면에 강한 SIFT 특징점(선 교차점·모서리)을 등록 도면과 짝지은 뒤,
     RANSAC 으로 '하나의 자연스러운 위치 변환'으로 설명되는 짝(인라이어)만 남긴다.
주의: 같은 회사 도면은 테두리·표제란 양식이 같아서 다른 도면끼리도 짝이 많이 생긴다
     → ① 등록 도면끼리 서로 맞는 특징점(공통 양식)은 미리 빼고 (문서 n-gram 의 '흔한 조각 가중치↓'와 같은 생각)
       ② 짝이 업로드 이미지 곳곳(격자 칸)에 고르게 퍼져 있고 ③ 변환이 '잘라내기·확대·회전' 수준일 때만 인정
       (같은 제목 글자 한 줄만 겹치는 공개 안내도는 짝이 한 줄에 몰려 있어 걸러진다)
"""
from __future__ import annotations

import re

import cv2
import numpy as np
from PIL import Image

import config

_sift = None
_bf = None


def _tools():
    global _sift, _bf
    if _sift is None:
        _sift = cv2.SIFT_create(nfeatures=config.DRAWING_FEATURES)
        _bf = cv2.BFMatcher(cv2.NORM_L2)
    return _sift, _bf


def is_drawing(name: str) -> bool:
    """등록 이름으로 도면 자산인지 판단 (도면·배치도·실장도·설계도·회로도·조립도·구성도·DWG)."""
    return bool(re.search(config.DRAWING_NAME_PATTERN, name or ""))


def _gray(image: Image.Image) -> np.ndarray:
    im = image.convert("L")
    w, h = im.size
    s = min(1.0, config.DRAWING_MAX_SIDE / max(w, h))
    if s < 1:
        im = im.resize((int(w * s), int(h * s)))
    return np.asarray(im)


def features(image: Image.Image) -> dict:
    g = _gray(image)
    kp, des = _tools()[0].detectAndCompute(g, None)
    return {"kp": list(kp), "des": des, "shape": g.shape}


def _ransac(fq: dict, fr: dict):
    """비율 검사(0.75) + RANSAC 호모그래피. 반환: (인라이어 매치 목록, H) 또는 ([], None)"""
    kq, dq, kr, dr = fq["kp"], fq["des"], fr["kp"], fr["des"]
    if dq is None or dr is None or len(kq) < 8 or len(kr) < 8:
        return [], None
    pairs = _tools()[1].knnMatch(dq, dr, k=2)
    good = [p[0] for p in pairs if len(p) == 2 and p[0].distance < 0.75 * p[1].distance]
    if len(good) < 8:
        return [], None
    src = np.float32([kq[m.queryIdx].pt for m in good])
    dst = np.float32([kr[m.trainIdx].pt for m in good])
    H, mask = cv2.findHomography(src, dst, cv2.RANSAC, 5.0)
    if H is None or mask is None:
        return [], None
    return [m for m, k in zip(good, mask.ravel()) if k], H


def remove_common(refs: dict[str, dict]) -> dict[str, dict]:
    """등록 도면끼리 서로 맞는 특징점(공통 테두리·표제란 양식)을 각 도면에서 뺀다."""
    out = {}
    for a, fa in refs.items():
        common = set()
        for b, fb in refs.items():
            if a != b:
                common |= {m.queryIdx for m in _ransac(fa, fb)[0]}
        keep = [i for i in range(len(fa["kp"])) if i not in common]
        out[a] = {"kp": [fa["kp"][i] for i in keep],
                  "des": fa["des"][keep] if fa["des"] is not None and keep else None,
                  "shape": fa["shape"], "n_all": len(fa["kp"]), "n_common": len(common)}
    return out


def match(fq: dict, fr: dict) -> dict:
    """업로드 1장 vs 등록 도면 1장. cells = 인라이어가 2개 이상 있는 격자 칸 수, plausible = 자연스러운 변환인가"""
    inl, H = _ransac(fq, fr)
    if not inl:
        return {"inliers": 0, "cells": 0, "plausible": False}
    h, w = fq["shape"]
    g = config.DRAWING_GRID
    cells = np.zeros((g, g), int)
    for m in inl:
        x, y = fq["kp"][m.queryIdx].pt
        cells[min(int(y / h * g), g - 1), min(int(x / w * g), g - 1)] += 1
    A = H[:2, :2]
    sv = np.linalg.svd(A, compute_uv=False)
    plausible = bool(np.linalg.det(A) > 0 and sv[1] > 0 and sv[0] / sv[1] < config.DRAWING_MAX_ANISO
                     and abs(H[2, 0]) + abs(H[2, 1]) < config.DRAWING_MAX_PERSPECTIVE)
    return {"inliers": len(inl), "cells": int((cells >= 2).sum()), "plausible": plausible}


def best_match(image: Image.Image, refs: dict[str, dict]) -> tuple[str | None, dict]:
    """등록 도면 중 가장 잘 맞는 것 (자연스러운 변환인 것 중 퍼진 칸 수 → 인라이어 수 순)."""
    if not refs:
        return None, {"inliers": 0, "cells": 0, "plausible": False}
    fq = features(image)
    res = {aid: match(fq, fr) for aid, fr in refs.items()}
    aid = max(res, key=lambda k: (res[k]["plausible"], res[k]["cells"], res[k]["inliers"]))
    return aid, res[aid]
