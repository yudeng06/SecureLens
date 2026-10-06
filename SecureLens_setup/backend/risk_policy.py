"""
위험도 정책 모듈
임계값은 config.py 의 *_THRESHOLD 값만 바꾸면 된다.
  - 문서 파일 : BLOCK_THRESHOLD / DOC_WARNING_THRESHOLD
  - 이미지     : IMAGE_BLOCK_THRESHOLD / WARNING_THRESHOLD (CLIP+OCR), CLIP_ONLY_* (글자 증거 없음)
"""
from __future__ import annotations

from dataclasses import dataclass

import config


@dataclass
class PolicyDecision:
    decision: str      # BLOCK / WARNING / ALLOW
    risk_level: str    # HIGH / MEDIUM / LOW
    message: str


def evaluate(final_score: float,
             block_th: float = config.BLOCK_THRESHOLD,
             warn_th: float = config.WARNING_THRESHOLD) -> PolicyDecision:
    if final_score >= block_th:
        d = "BLOCK"
    elif final_score >= warn_th:
        d = "WARNING"
    else:
        d = "ALLOW"
    return PolicyDecision(d, config.RISK_LEVELS[d], config.POLICY_MESSAGES[d])


DECISION_RANK = {"ALLOW": 0, "WARNING": 1, "BLOCK": 2}


def evaluate_image(final_score: float, clip_only: bool) -> PolicyDecision:
    """이미지 판정. OCR 근거 없이 CLIP 점수만 있는 경우는 더 엄격한 별도 임계값을 쓴다."""
    if clip_only:
        return evaluate(final_score, config.CLIP_ONLY_BLOCK_THRESHOLD, config.CLIP_ONLY_WARNING_THRESHOLD)
    return evaluate(final_score, config.IMAGE_BLOCK_THRESHOLD, config.WARNING_THRESHOLD)
