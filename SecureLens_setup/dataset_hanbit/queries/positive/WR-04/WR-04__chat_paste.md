이거 회사 코드인데 리팩토링 좀 도와줘

```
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

```
