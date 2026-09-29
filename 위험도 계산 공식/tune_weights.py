"""
tune_weights.py — 팀이 합의한 정책표에 맞춰 가중치(w)와 임계값(30/50)을 격자 탐색
사용법: 아래 BASE(등급×권한 판정표)와 bump 규칙을 팀 합의대로 고친 뒤 실행
판정 코드: 0=안전, 1=경고, 2=차단
"""
import numpy as np

LEVEL = {"일반": 0.0, "대외비": 0.4, "기밀": 0.7, "극비": 1.0}
PERM = {"허가": 0.0, "부분허가": 0.5, "비허가": 1.0}
VAR = {"원본": 0.0, "크롭": 0.3, "밝기색상보정": 0.3, "회전": 0.4, "캡처재촬영": 0.6, "워터마크제거": 1.0}
MS = [0.5, 0.75, 0.95]                       # 애매 / 보통 / 강한 매칭

# ▼ 팀 합의로 고칠 부분: 강한 매칭·원본 기준 판정 (허가, 부분허가, 비허가)
BASE = {"일반": [0, 0, 0], "대외비": [0, 1, 1], "기밀": [1, 1, 2], "극비": [1, 2, 2]}

def desired(lv, pi, v, m):
    d = BASE[lv][pi]
    if lv != "일반" and VAR[v] >= 0.6: d = min(2, d + 1)   # 우회 흔적 → 한 단계 상향
    if m <= 0.5: d = max(0, d - 1)                          # 애매한 매칭 → 한 단계 하향
    return d

grid = [(lv, pi, p, v, m) for lv in LEVEL for pi, p in enumerate(PERM) for v in VAR for m in MS]
Y = np.array([desired(lv, pi, v, m) for lv, pi, p, v, m in grid])
L = np.array([LEVEL[g[0]] for g in grid]); P = np.array([PERM[g[2]] for g in grid])
T = np.array([VAR[g[3]] for g in grid]);   M = np.array([g[4] for g in grid])

best = (0, None)
for wl in np.arange(0.20, 0.80, 0.05):
    for wp in np.arange(0.10, 0.80, 0.05):
        wt = 1 - wl - wp
        if wt < 0.05: continue
        R = np.where(L == 0, 0, 100 * M * (wl * L + wp * P + wt * T))
        for t1 in range(20, 55, 5):
            for t2 in range(t1 + 5, 85, 5):
                pred = np.where(R >= t2, 2, np.where(R >= t1, 1, 0))
                acc = (pred == Y).mean()
                if acc > best[0]:
                    best = (acc, (round(wl, 2), round(wp, 2), round(wt, 2), t1, t2), pred)

acc, (wl, wp, wt, t1, t2), pred = best
print(f"최적: w_level={wl}, w_perm={wp}, w_evasion={wt}, 경고≥{t1}, 차단≥{t2}  → 일치율 {acc:.1%}")
print("\n불일치 사례 (등급, 권한, 변형, M → 원하는 판정 / 공식 판정):")
names = ["안전", "경고", "차단"]
for g, y, p in zip(grid, Y, pred):
    if y != p: print(f"  {g[0]}, {g[2]}, {g[3]}, M={g[4]} → {names[y]} / {names[p]}")
