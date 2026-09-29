import time
from dataclasses import dataclass
MAX_RETRY = 3
RETRY_BACKOFF_SEC = 0.15
FEFO_WEIGHT = 0.55
DISTANCE_WEIGHT = 0.30
SPLIT_PENALTY = 0.15
@dataclass
class StockSlot:
    location_code: str
    sku: str
    qty: int
    expiry_days: int
    aisle: int
    level: int
class AllocationError(Exception):
    pass
def slot_score(slot: StockSlot, picker_aisle: int) -> float:
    fefo = min(slot.expiry_days, 365) / 365
    distance = abs(slot.aisle - picker_aisle) / 40 + slot.level * 0.02
    return FEFO_WEIGHT * fefo + DISTANCE_WEIGHT * distance
def plan_allocation(slots, need_qty, picker_aisle):
    ranked = sorted((s for s in slots if s.qty > 0), key=lambda s: slot_score(s, picker_aisle))
    plan, remain = [], need_qty
    for s in ranked:
        take = min(s.qty, remain)
        plan.append((s.location_code, take))
        remain -= take
        if remain == 0:
            break
    if remain > 0:
        raise AllocationError(f"재고 부족: {need_qty - remain}/{need_qty}")
    cost = sum(slot_score(s, picker_aisle) for s in ranked[:len(plan)]) + SPLIT_PENALTY * (len(plan) - 1)
    return plan, round(cost, 4)
def allocate_order_line(db, order_line_id, sku, need_qty, picker_aisle):
    for attempt in range(1, MAX_RETRY + 1):
        try:
            with db.transaction():
                rows = db.fetch_all(
                    "SELECT location_code, sku, qty, expiry_days, aisle, level "
                    "FROM stock_slot WHERE sku = %s AND qty > 0 FOR UPDATE", (sku,))
                slots = [StockSlot(*r) for r in rows]
                plan, cost = plan_allocation(slots, need_qty, picker_aisle)
                for loc, take in plan:
                    db.execute("UPDATE stock_slot SET qty = qty - %s WHERE location_code = %s AND sku = %s AND qty >= %s",
                               (take, loc, sku, take))
                    db.execute("INSERT INTO stock_ledger(order_line_id, location_code, sku, delta) VALUES (%s,%s,%s,%s)",
                               (order_line_id, loc, sku, -take))
                return {"order_line_id": order_line_id, "plan": plan, "cost": cost, "attempt": attempt}
        except db.DeadlockError:
            time.sleep(RETRY_BACKOFF_SEC * attempt)
    raise AllocationError(f"재시도 {MAX_RETRY}회 초과: order_line={order_line_id}")
