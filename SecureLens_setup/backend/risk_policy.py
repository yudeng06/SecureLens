"""
위험도 정책 모듈
임계값은 config.py 의 BLOCK_THRESHOLD / WARNING_THRESHOLD 만 바꾸면 된다.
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
