import numpy as np

LEVEL = {"일반": 0.0, "대외비": 0.4, "기밀": 0.7, "극비": 1.0}
PERM = {"허가": 0.0, "부분허가": 0.5, "비허가": 1.0}
VAR = {"원본": 0.0, "크롭": 0.3, "밝기색상보정": 0.3, "회전": 0.4, "캡처재촬영": 0.6, "워터마크제거": 1.0}
MS = [0.5, 0.75, 0.95]
BASE = {"일반": [0, 0, 0], "대외비": [0, 1, 1], "기밀": [1, 1, 2], "극비": [1, 2, 2]}

def desired(lv, pi, v, m):
    d = BASE[lv][pi]
    if lv != "일반" and VAR[v] >= 0.6: d = min(2, d + 1)
    if m <= 0.5: d = max(0, d - 1)
    return d

grid = [(lv, pi, p, v, m) for lv in LEVEL for pi, p in enumerate(PERM) for v in VAR for m in MS]
Y = np.array([desired(*g[:2], g[3], g[4]) for g in grid])
L = np.array([LEVEL[g[0]] for g in grid]); P = np.array([PERM[g[2]] for g in grid])
T = np.array([VAR[g[3]] for g in grid]); M = np.array([g[4] for g in grid])
names = ["안전", "경고", "차단"]

def predict(wl, wp, wt, t1, t2):
    R = np.where(L == 0, 0, 100 * M * (wl * L + wp * P + wt * T))
    return np.where(R >= t2, 2, np.where(R >= t1, 1, 0))

def search(with_perm):
    best = (0, None, None)
    for wl in np.arange(0.20, 0.96, 0.05):
        wps = np.arange(0.10, 0.80, 0.05) if with_perm else [0.0]
        for wp in wps:
            wt = 1 - wl - wp
            if wt < 0.05: continue
            for t1 in range(20, 55, 5):
                for t2 in range(t1 + 5, 85, 5):
                    pred = predict(wl, wp, wt, t1, t2)
                    acc = (pred == Y).mean()
                    if acc > best[0]:
                        best = (acc, (round(wl, 2), round(wp, 2), round(wt, 2), t1, t2), pred)
    return best

print(f"격자 케이스 수: {len(grid)}")
cur = predict(0.50, 0.25, 0.25, 30, 50)
print(f"[현재 설정] 0.50/0.25/0.25, 30/50 → {(cur == Y).mean():.1%}")
for label, wp in [("P 포함 최적", True), ("P 제거 최적", False)]:
    acc, prm, pred = search(wp)
    print(f"[{label}] w_level={prm[0]}, w_perm={prm[1]}, w_evasion={prm[2]}, 경고≥{prm[3]}, 차단≥{prm[4]} → {acc:.1%}")
    if not wp:
        nop = pred

# 권한 축별 일치율 (P 제거 최적)
print("\n권한별 일치율 (현재 설정 / P 제거 최적)")
for pi, p in enumerate(PERM):
    mask = np.array([g[1] == pi for g in grid]) & (L > 0)
    print(f"  {p}: {(cur[mask] == Y[mask]).mean():.1%} / {(nop[mask] == Y[mask]).mean():.1%}")

# 대표 예시: 기밀/극비, 원본, M=0.95
print("\n대표 예시 (원본, M=0.95): 원하는 판정 / 현재 / P 제거")
for lv in ["대외비", "기밀", "극비"]:
    for pi, p in enumerate(PERM):
        i = next(k for k, g in enumerate(grid) if g[0] == lv and g[1] == pi and g[3] == "원본" and g[4] == 0.95)
        print(f"  {lv} {p}: {names[Y[i]]} / {names[cur[i]]} / {names[nop[i]]}")
