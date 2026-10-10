"""
tune_weights.py — 팀이 합의한 정책표에 맞춰 가중치(w)와 임계값(30/50)을 격자 탐색
사용법: 아래 BASE(등급×권한 판정표)와 bump 규칙을 팀 합의대로 고친 뒤 실행
    python tune_weights.py                                   # 가상 조합 216개 (등급 4 × 권한 3 × 변형 6 × M 3단계)
    python tune_weights.py --events <results_events.csv>     # 실측 240건 (validate.py events 결과), 정답 = csv 의 desired
    python tune_weights.py --events <csv> --by-match         # 정답의 '애매한 매칭 하향'을 난이도(hard)가 아니라 실제 M 으로
    python tune_weights.py --permitted-max-warn              # RiskConfig.permitted_max_warn 을 켠 상태로 탐색
판정 코드: 0=안전, 1=경고, 2=차단
계수(L·P·T)와 강제 규칙은 risk_scorer.RiskConfig 를 그대로 쓴다 (v0.1 은 강제 규칙 없이 점수만 비교했음).
"""
import argparse
import csv

import numpy as np

from risk_scorer import RiskConfig

CFG = RiskConfig()
LEVEL, PERM, VAR = CFG.level_coef, CFG.perm_coef, CFG.variant_coef
MS = [0.5, 0.75, 0.95]                       # 애매 / 보통 / 강한 매칭
NAMES = ["안전", "경고", "차단"]

# ▼ 팀 합의로 고칠 부분: 강한 매칭·원본 기준 판정 (허가, 부분허가, 비허가)
BASE = {"일반": [0, 0, 0], "대외비": [0, 1, 1], "기밀": [1, 1, 2], "극비": [1, 2, 2]}

def desired(lv, pi, v, m):
    d = BASE[lv][pi]
    if lv != "일반" and VAR.get(v, 0.0) >= 0.6: d = min(2, d + 1)   # 우회 흔적 → 한 단계 상향 (표에 없는 변형은 0)
    if m <= 0.5: d = max(0, d - 1)                          # 애매한 매칭 → 한 단계 하향
    return d

def load_grid():
    grid = [(lv, p, v, m) for lv in LEVEL for p in PERM for v in VAR for m in MS]
    Y = np.array([desired(lv, list(PERM).index(p), v, m) for lv, p, v, m in grid])
    L = np.array([LEVEL[g[0]] for g in grid]); P = np.array([PERM[g[1]] for g in grid])
    T = np.array([VAR[g[2]] for g in grid]);   M = np.array([g[3] for g in grid])
    return [f"{g[0]}, {g[1]}, {g[2]}, M={g[3]}" for g in grid], Y, M, L, P, T

def load_events(path, by_match):
    """validate.py events 결과. 유사도 단계에서 후보가 없던 건(M 빈칸)은 공식 입력이 없으므로 M=0 으로 둔다."""
    rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
    num = lambda r, k: float(r[k]) if r[k] else 0.0
    M = np.array([num(r, "M") for r in rows]); L = np.array([num(r, "L") for r in rows])
    P = np.array([num(r, "P") for r in rows]); T = np.array([num(r, "T") for r in rows])
    Y = np.array([NAMES.index(r["desired"]) for r in rows])
    if by_match:                             # 난이도 대신 실제 매칭 확신도로 하향 (검토 정리 3장 (가))
        for i, r in enumerate(rows):
            if r["label"] == "1" and r["M"]:
                Y[i] = desired(r["confidentiality_level"], list(PERM).index(r["permission"]),
                               r["variant_type"] or "원본", M[i])
    return [f"{r['event_id']} {r['matched_asset']} {r['confidentiality_level']}, {r['permission']}, M={r['M'] or '없음'}"
            for r in rows], Y, M, L, P, T

def predict(M, L, P, T, wl, wp, wt, t1, t2, cfg):
    """risk_scorer.judge 와 같은 순서의 판정 (벡터 계산)."""
    zero = (M < cfg.min_match) | (L == 0)
    R = np.where(zero, 0, 100 * M * (wl * L + wp * P + wt * T))
    pred = np.where(R >= t2, 2, np.where(R >= t1, 1, 0))
    soft = cfg.permitted_max_warn & (P <= PERM["허가"]) & (T < cfg.permitted_evasion_T)
    top = ~zero & (L >= LEVEL["극비"]) & (M >= cfg.topsecret_block_M) & ~soft
    pred = np.where(top, 2, pred)
    pred = np.where(~zero & ~top & (L >= LEVEL["기밀"]) & (T >= cfg.evasion_warn_T), np.maximum(pred, 1), pred)
    return np.where(~zero & ~top & soft, np.minimum(pred, 1), pred)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--events", help="results_events.csv 경로 (없으면 가상 조합 216개)")
    ap.add_argument("--by-match", action="store_true", help="--events 의 정답을 실제 M 기준으로 다시 계산")
    ap.add_argument("--permitted-max-warn", action="store_true", help="허가 사용자 + 우회 흔적 없음 → 최대 경고")
    a = ap.parse_args()
    CFG.permitted_max_warn = a.permitted_max_warn
    labels, Y, M, L, P, T = load_events(a.events, a.by_match) if a.events else load_grid()

    now = predict(M, L, P, T, CFG.w_level, CFG.w_perm, CFG.w_evasion, CFG.th_warn, CFG.th_block, CFG)
    print(f"현재: w_level={CFG.w_level}, w_perm={CFG.w_perm}, w_evasion={CFG.w_evasion}, "
          f"경고≥{CFG.th_warn:.0f}, 차단≥{CFG.th_block:.0f}  → 일치율 {(now == Y).mean():.1%} ({len(Y)}건)")

    best = (0, None, None)
    for wl in np.arange(0.20, 0.80, 0.05):
        for wp in np.arange(0.10, 0.80, 0.05):
            wt = 1 - wl - wp
            if wt < 0.05: continue
            for t1 in range(20, 55, 5):
                for t2 in range(t1 + 5, 85, 5):
                    pred = predict(M, L, P, T, wl, wp, wt, t1, t2, CFG)
                    acc = (pred == Y).mean()
                    if acc > best[0]:
                        best = (acc, (round(wl, 2), round(wp, 2), round(wt, 2), t1, t2), pred)

    acc, (wl, wp, wt, t1, t2), pred = best
    print(f"최적: w_level={wl}, w_perm={wp}, w_evasion={wt}, 경고≥{t1}, 차단≥{t2}  → 일치율 {acc:.1%}")
    print("\n불일치 사례 (→ 원하는 판정 / 공식 판정):")
    for g, y, p in zip(labels, Y, pred):
        if y != p: print(f"  {g} → {NAMES[y]} / {NAMES[p]}")

if __name__ == "__main__":
    main()
