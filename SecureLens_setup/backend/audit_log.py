"""
보안팀 감사 로그 (7주차) — 주제 2 요구사항 (다) "차단 안내 메시지 반환 및 로그 기록"

- 판정 1건 = JSON 1줄 (runtime/audit_log.jsonl). 차단뿐 아니라 경고·안전도 남겨 '누가 무엇을 언제 보내려 했는지' 추적
- 파일 내용·OCR 텍스트·기밀 원문은 남기지 않는다. 파일은 SHA-256 해시와 이름만 → 로그 자체가 2차 유출 경로가 되지 않도록
- 판정 근거는 리스크 공식의 분해값(M·L·P·T, 등급/권한/우회 점수, 강제 규칙)으로 남겨 사후 설명이 가능하게 함
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime

import config


def _sha256(data: bytes | None) -> str | None:
    return hashlib.sha256(data).hexdigest() if data else None


def record(result: dict, kind: str, user_id: str | None, file_name: str | None = None,
           data: bytes | None = None, channel: str | None = None) -> dict | None:
    """detect()/detect_file() 결과 1건을 감사 로그에 추가하고, 기록한 항목을 돌려준다."""
    if not config.AUDIT_LOG_ENABLED:
        return None
    risk = result.get("risk") or {}
    top = risk.get("top") or {}
    user = risk.get("user") or {}
    meta = result.get("matched_metadata") or {}
    entry = {
        "log_id": uuid.uuid4().hex[:12],
        "time": datetime.now().isoformat(timespec="seconds"),
        "user_id": user_id or "미식별",
        "department": user.get("department"),
        "role": user.get("role"),
        "channel": channel,
        "kind": kind,                                   # image / file
        "file_name": file_name,
        "sha256": _sha256(data),
        "decision": result["decision"],                 # 최종 판정 (리스크 공식)
        "similarity_decision": result.get("similarity_decision"),
        "R": risk.get("risk"),
        "asset_id": top.get("doc_id") or meta.get("document_id"),
        "asset_name": meta.get("document_name"),
        "similarity": round(float(result.get("final_similarity") or 0.0), 4),
        "M": top.get("M"), "L": top.get("L"), "P": top.get("P"), "P_reason": top.get("P_reason"),
        "T": top.get("T"), "variant": top.get("variant"),
        "breakdown": top.get("breakdown"), "override": top.get("override"),
        "rule": result.get("score_method"),
        "message": result.get("message"),
    }
    config.AUDIT_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(config.AUDIT_LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def read(limit: int | None = None, decision: str | None = None) -> list[dict]:
    """최신순 감사 로그. decision 을 주면 그 판정만."""
    if not config.AUDIT_LOG_PATH.exists():
        return []
    rows = []
    with open(config.AUDIT_LOG_PATH, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    rows.reverse()
    if decision:
        rows = [r for r in rows if r["decision"] == decision]
    return rows[:limit] if limit else rows


def clear() -> None:
    if config.AUDIT_LOG_PATH.exists():
        config.AUDIT_LOG_PATH.unlink()
