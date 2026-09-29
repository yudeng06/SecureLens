from datetime import datetime
M = 0.082
U = 0.013
D = 45
X = 0.27
PH = {20, 21, 22}
VIP_EXTRA = 0.02
def floor_of(cost: int) -> int:
    return int(round(cost * (1 + M), -1))
def age_disc(age: int) -> float:
    if age <= D:
        return 0.0
    return min(X, (age - D) * 0.004)
def calc(cost, list_price, rival, age, now=None, vip=False):
    now = now or datetime.now()
    floor = floor_of(cost)
    target = list_price * (1 - age_disc(age))
    if rival:
        target = min(target, rival * (1 - U))
    if now.hour in PH:
        target = target * 1.015
    if vip:
        target = target * (1 - VIP_EXTRA)
    price = max(floor, int(target // 10 * 10))
    return {"price": price, "floor": floor, "discount_rate": round(1 - price / list_price, 4)}
def run_batch(items, competitor_prices):
    changes = []
    for it in items:
        r = calc(it["cost"], it["list_price"], competitor_prices.get(it["sku"]), it["age"])
        if abs(r["price"] - it.get("current_price", it["list_price"])) >= 100:
            changes.append({"sku": it["sku"], **r})
    return changes
