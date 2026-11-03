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
from datetime import date, datetime, timedelta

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


FLAGGED = ("BLOCK", "WARNING")


def report(rows: list[dict] | None = None, since: str | None = None, top: int = 10,
           until: str | None = None) -> dict:
    """
    보안팀 현황 리포트 (8주차): 감사 로그를 부서·자산·사용자·채널·날짜별로 집계.
    since/until: 'YYYY-MM-DD' (양끝 포함) 기간 기록만. 표는 [{"key", "BLOCK", "WARNING", "ALLOW", "total"}] (차단·경고 많은 순).
    """
    rows = read() if rows is None else rows
    if since:
        rows = [r for r in rows if r["time"][:10] >= since]
    if until:
        rows = [r for r in rows if r["time"][:10] <= until]

    def group(key, limit=top) -> list[dict]:
        acc: dict[str, dict] = {}
        for r in rows:
            k = key(r) or "미식별"
            g = acc.setdefault(k, {"key": k, "BLOCK": 0, "WARNING": 0, "ALLOW": 0, "total": 0})
            g[r["decision"]] += 1
            g["total"] += 1
        out = sorted(acc.values(), key=lambda g: (g["BLOCK"], g["WARNING"], g["total"]), reverse=True)
        return out[:limit] if limit else out

    flagged = [r for r in rows if r["decision"] in FLAGGED]
    # 같은 사용자가 같은 파일(해시)을 차단·경고 후 다시 보내려 한 경우 = 반복 시도 (우회 의심)
    seen: dict[tuple, int] = {}
    for r in flagged:
        if r.get("sha256"):
            k = (r["user_id"], r["sha256"])
            seen[k] = seen.get(k, 0) + 1
    repeats = [{"user_id": u, "sha256": h[:12], "count": c} for (u, h), c in seen.items() if c >= 2]
    asset_names = {r["asset_id"]: r.get("asset_name") for r in rows if r.get("asset_id")}
    return {
        "period": [rows[-1]["time"][:10], rows[0]["time"][:10]] if rows else None,   # read() 는 최신순
        "total": len(rows),
        "counts": {d: sum(r["decision"] == d for r in rows) for d in ("BLOCK", "WARNING", "ALLOW")},
        "by_department": group(lambda r: r.get("department")),
        "by_asset": [{**g, "name": asset_names.get(g["key"])}
                     for g in group(lambda r: r.get("asset_id") if r["decision"] in FLAGGED else None)
                     if g["key"] != "미식별"],
        "by_user": [g for g in group(lambda r: r["user_id"]) if g["BLOCK"] + g["WARNING"] > 0],
        "by_channel": group(lambda r: r.get("channel")),
        "by_day": sorted(group(lambda r: r["time"][:10], limit=None), key=lambda g: g["key"]),
        "overrides": sorted({r["override"] for r in flagged if r.get("override")}),
        "repeat_attempts": sorted(repeats, key=lambda x: -x["count"]),
    }


def _delta_rows(cur: list[dict], prev: list[dict]) -> list[dict]:
    """같은 key 끼리 이번 기간 vs 지난 기간 차단·경고 건수 비교 (증가 큰 순)."""
    p = {g["key"]: g for g in prev}
    keys = {g["key"] for g in cur} | set(p)
    c = {g["key"]: g for g in cur}
    out = []
    for k in keys:
        now = c.get(k, {}).get("BLOCK", 0) + c.get(k, {}).get("WARNING", 0)
        before = p.get(k, {}).get("BLOCK", 0) + p.get(k, {}).get("WARNING", 0)
        if now or before:
            out.append({"key": k, "name": (c.get(k) or p.get(k) or {}).get("name"),
                        "now": now, "before": before, "delta": now - before})
    return sorted(out, key=lambda g: (-g["delta"], -g["now"], g["key"]))


def weekly_report(end: str | None = None, days: int = 7, rows: list[dict] | None = None, top: int = 10) -> dict:
    """
    주간 리포트 (10주차): end 날짜까지 days 일(이번 기간)과 그 직전 같은 길이(지난 기간)를 비교.
    - 판정별 건수 증감, 차단·경고 비율 변화
    - 부서·자산·사용자별 차단·경고 증감 (새로 등장 / 급증한 곳을 보안팀이 먼저 보도록)
    """
    rows = read() if rows is None else rows
    end_d = date.fromisoformat(end) if end else date.today()
    start_d = end_d - timedelta(days=days - 1)
    prev_end, prev_start = start_d - timedelta(days=1), start_d - timedelta(days=days)
    cur = report(rows, since=start_d.isoformat(), until=end_d.isoformat(), top=None)
    prev = report(rows, since=prev_start.isoformat(), until=prev_end.isoformat(), top=None)

    def rate(rep):
        return round((rep["counts"]["BLOCK"] + rep["counts"]["WARNING"]) / rep["total"], 4) if rep["total"] else None

    cur_rate, prev_rate = rate(cur), rate(prev)
    return {
        "range": [start_d.isoformat(), end_d.isoformat()],
        "prev_range": [prev_start.isoformat(), prev_end.isoformat()],
        "current": cur, "previous": prev,
        "delta": {d: cur["counts"][d] - prev["counts"][d] for d in ("BLOCK", "WARNING", "ALLOW")}
                 | {"total": cur["total"] - prev["total"]},
        "flag_rate": [cur_rate, prev_rate],
        "by_department": _delta_rows(cur["by_department"], prev["by_department"])[:top],
        "by_asset": _delta_rows(cur["by_asset"], prev["by_asset"])[:top],
        "by_user": _delta_rows(cur["by_user"], prev["by_user"])[:top],
        "new_assets": sorted({g["key"] for g in cur["by_asset"]} - {g["key"] for g in prev["by_asset"]}),
    }


def weekly_markdown(wk: dict) -> str:
    """weekly_report() 결과를 보안팀 공유용 Markdown 으로."""
    cur, prev, d = wk["current"], wk["previous"], wk["delta"]
    sign = lambda v: f"{v:+d}"
    pct = lambda v: "-" if v is None else f"{v * 100:.1f}%"
    lines = ["# SecureLens 주간 보안 리포트",
             f"- 이번 기간: {' ~ '.join(wk['range'])} / 지난 기간: {' ~ '.join(wk['prev_range'])}", "",
             "| 구분 | 이번 | 지난 | 증감 |", "|---|---:|---:|---:|"]
    for k, label in (("BLOCK", "차단"), ("WARNING", "경고"), ("ALLOW", "안전")):
        lines.append(f"| {label} | {cur['counts'][k]} | {prev['counts'][k]} | {sign(d[k])} |")
    lines.append(f"| 전체 | {cur['total']} | {prev['total']} | {sign(d['total'])} |")
    lines.append(f"| 차단·경고 비율 | {pct(wk['flag_rate'][0])} | {pct(wk['flag_rate'][1])} | |")
    lines.append("")

    def table(title, rows, label, with_name=False):
        if not rows:
            return
        lines.extend([f"## {title}", f"| {label} |{' 이름 |' if with_name else ''} 이번 | 지난 | 증감 |",
                      f"|---|{'---|' if with_name else ''}---:|---:|---:|"])
        for g in rows:
            name = f" {g.get('name') or '-'} |" if with_name else ""
            lines.append(f"| {g['key']} |{name} {g['now']} | {g['before']} | {sign(g['delta'])} |")
        lines.append("")

    table("부서별 차단·경고 증감", wk["by_department"], "부서")
    table("자산별 차단·경고 증감", wk["by_asset"], "자산", with_name=True)
    table("사용자별 차단·경고 증감", wk["by_user"], "사용자")
    if wk["new_assets"]:
        lines.append("## 이번 기간 처음 걸린 자산")
        lines.extend(f"- {a}" for a in wk["new_assets"])
        lines.append("")
    if cur["repeat_attempts"]:
        lines.append("## 같은 파일 반복 시도 (이번 기간)")
        lines.extend(f"- {r['user_id']}: 파일 {r['sha256']}… {r['count']}회" for r in cur["repeat_attempts"])
    return "\n".join(lines)


def report_markdown(rep: dict) -> str:
    """report() 결과를 보안팀 공유용 Markdown 으로 (파일 내용·원문 없이 집계만)."""
    c = rep["counts"]
    lines = ["# SecureLens 보안팀 현황 리포트",
             f"- 기간: {' ~ '.join(rep['period']) if rep['period'] else '기록 없음'}",
             f"- 전체 판정 {rep['total']}건: 차단 {c['BLOCK']} · 경고 {c['WARNING']} · 안전 {c['ALLOW']}", ""]

    def table(title, rows, label, with_name=False):
        if not rows:
            return
        lines.extend([f"## {title}", f"| {label} |{' 이름 |' if with_name else ''} 차단 | 경고 | 안전 | 합계 |",
                      f"|---|{'---|' if with_name else ''}---:|---:|---:|---:|"])
        for g in rows:
            name = f" {g.get('name') or '-'} |" if with_name else ""
            lines.append(f"| {g['key']} |{name} {g['BLOCK']} | {g['WARNING']} | {g['ALLOW']} | {g['total']} |")
        lines.append("")

    table("부서별", rep["by_department"], "부서")
    table("자산별 (차단·경고 건)", rep["by_asset"], "자산", with_name=True)
    table("사용자별 (차단·경고가 있었던 사용자)", rep["by_user"], "사용자")
    table("채널별", rep["by_channel"], "채널")
    if rep["repeat_attempts"]:
        lines.append("## 같은 파일 반복 시도 (차단·경고 후 재시도)")
        lines.extend(f"- {r['user_id']}: 파일 {r['sha256']}… {r['count']}회" for r in rep["repeat_attempts"])
        lines.append("")
    if rep["overrides"]:
        lines.append("## 적용된 강제 규칙")
        lines.extend(f"- {o}" for o in rep["overrides"])
    return "\n".join(lines)


def clear() -> None:
    if config.AUDIT_LOG_PATH.exists():
        config.AUDIT_LOG_PATH.unlink()
