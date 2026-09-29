이거 회사 코드인데 리팩토링 좀 도와줘

```
def decide_price(cost, list_price, competitor_min, turnover_days, now=None, vip=False):
    now = now or datetime.now()
    floor = base_price(cost)
    target = list_price * (1 - slow_moving_discount(turnover_days))
    if competitor_min:
        target = min(target, competitor_min * (1 - COMPETITOR_UNDERCUT))
    if now.hour in PEAK_HOURS:
        target = target * 1.015
    if vip:
        target = target * (1 - VIP_EXTRA)
    price = max(floor, int(target // 10 * 10))
    return {"price": price, "floor": floor, "discount_rate": round(1 - price / list_price, 4)}


```
