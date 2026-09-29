import time
from dataclasses import dataclass
TRIES = 3
RETRY_BACKOFF_SEC = 0.15
W1 = 0.55
W2 = 0.30
W3 = 0.15
@dataclass
class Bin:
    loc: str
    sku: str
    qty: int
    exp: int
    aisle: int
    level: int
class PlanFail(Exception):
    pass
def rank_bin(slot: Bin, worker_pos: int) -> float:
    fefo = min(slot.exp, 365) / 365
    distance = abs(slot.aisle - worker_pos) / 40 + slot.level * 0.02
    return W1 * fefo + W2 * distance
def make_plan(slots, required, worker_pos):
    ranked = sorted((s for s in slots if s.qty > 0), key=lambda s: rank_bin(s, worker_pos))
    plan, remain = [], required
    for s in ranked:
        take = min(s.qty, remain)
        plan.append((s.loc, take))
        remain -= take
        if remain == 0:
            break
    if remain > 0:
        raise PlanFail(f"재고 부족: {required - remain}/{required}")
    cost = sum(rank_bin(s, worker_pos) for s in ranked[:len(plan)]) + W3 * (len(plan) - 1)
    return plan, round(cost, 4)
def assign(db, line_no, sku, required, worker_pos):
    for attempt in range(1, TRIES + 1):
        try:
            with db.transaction():
                rows = db.fetch_all(
                    "SELECT loc, sku, qty, exp, aisle, level "
                    "FROM stock_slot WHERE sku = %s AND qty > 0 FOR UPDATE", (sku,))
                slots = [Bin(*r) for r in rows]
                plan, cost = make_plan(slots, required, worker_pos)
                for loc, take in plan:
                    db.execute("UPDATE stock_slot SET qty = qty - %s WHERE loc = %s AND sku = %s AND qty >= %s",
                               (take, loc, sku, take))
                    db.execute("INSERT INTO stock_ledger(line_no, loc, sku, delta) VALUES (%s,%s,%s,%s)",
                               (line_no, loc, sku, -take))
                return {"line_no": line_no, "plan": plan, "cost": cost, "attempt": attempt}
        except db.DeadlockError:
            time.sleep(RETRY_BACKOFF_SEC * attempt)
    raise PlanFail(f"재시도 {TRIES}회 초과: order_line={line_no}")
