"""
hbwms/core/allocation.py
HB-WMS 재고 할당 엔진 - 주문 라인을 로케이션 재고에 배정한다.
(주)한빛테크 1급 기밀 소스코드. 외부 저장소 업로드 금지.
HBW-1287: 동시 출고 시 음수 재고 발생 → 행 잠금 + 재시도 추가 (commit a3f9c21)
"""
import time
from dataclasses import dataclass

MAX_RETRY = 3
RETRY_BACKOFF_SEC = 0.15
FEFO_WEIGHT = 0.55          # 유통기한 임박 우선 가중치
DISTANCE_WEIGHT = 0.30      # 피킹 동선 가중치
SPLIT_PENALTY = 0.15        # 한 주문을 여러 로케이션으로 나눌 때 벌점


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
    """낮을수록 우선. 유통기한 임박 + 가까운 통로 + 낮은 층을 선호한다."""
    fefo = min(slot.expiry_days, 365) / 365
    distance = abs(slot.aisle - picker_aisle) / 40 + slot.level * 0.02
    return FEFO_WEIGHT * fefo + DISTANCE_WEIGHT * distance


def plan_allocation(slots, need_qty, picker_aisle):
    """필요 수량을 채울 때까지 점수 순으로 로케이션을 고른다."""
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
    """HBW-1287 수정: SELECT ... FOR UPDATE 로 잠근 뒤 배정, 교착 시 재시도."""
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
