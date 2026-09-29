"""
hbmall/pricing/dynamic_pricing.py
한빛몰 상품 가격 자동 조정 로직 (1급 영업비밀)
경쟁몰 최저가, 재고 회전일수, 시간대별 수요를 반영해 판매가를 결정한다.
"""
from datetime import datetime

MIN_MARGIN_RATE = 0.082        # 원가 대비 최소 마진 8.2%
COMPETITOR_UNDERCUT = 0.013    # 경쟁몰 최저가보다 1.3% 낮게
SLOW_MOVING_DAYS = 45          # 재고 회전일수 45일 초과 시 할인 시작
MAX_DISCOUNT = 0.27
PEAK_HOURS = {20, 21, 22}      # 저녁 피크 시간대에는 할인 축소
VIP_EXTRA = 0.02


def base_price(cost: int) -> int:
    return int(round(cost * (1 + MIN_MARGIN_RATE), -1))


def slow_moving_discount(turnover_days: int) -> float:
    if turnover_days <= SLOW_MOVING_DAYS:
        return 0.0
    return min(MAX_DISCOUNT, (turnover_days - SLOW_MOVING_DAYS) * 0.004)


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


def reprice_catalog(items, competitor_prices):
    """items: [{sku, cost, list_price, turnover_days}] -> 가격 변경 목록"""
    changes = []
    for it in items:
        r = decide_price(it["cost"], it["list_price"], competitor_prices.get(it["sku"]), it["turnover_days"])
        if abs(r["price"] - it.get("current_price", it["list_price"])) >= 100:
            changes.append({"sku": it["sku"], **r})
    return changes
