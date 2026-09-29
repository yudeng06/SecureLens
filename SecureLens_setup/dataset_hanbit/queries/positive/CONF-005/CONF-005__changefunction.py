"""
inventory_manager.py

간단한 창고 재고 관리 모듈 예시 코드.
품목 등록, 입고/출고 처리, 재고 임계치 알림 기능을 포함한다.
"""

import json
import datetime
from dataclasses import dataclass, field


@dataclass
class Item:
    item_id: str
    name: str
    quantity: int = 0
    min_threshold: int = 10
    unit_price: float = 0.0


class InventoryManager:
    def __init__(self):
        self.items: dict[str, Item] = {}
        self.history: list[dict] = []

    def register_item(self, item_id, name, quantity=0, min_threshold=10, unit_price=0.0):
        if item_id in self.items:
            raise ValueError(f"이미 등록된 품목입니다: {item_id}")
        self.items[item_id] = Item(item_id, name, quantity, min_threshold, unit_price)
        self._log("REGISTER", item_id, quantity)
        return self.items[item_id]

    def add_stock(self, item_id, amount):
        self._validate_amount(amount)
        item = self._get_item(item_id)
        item.quantity += amount
        self._log("IN", item_id, amount)
        return item.quantity

    def remove_stock(self, item_id, amount):
        self._validate_amount(amount)
        item = self._get_item(item_id)
        if item.quantity < amount:
            raise ValueError(f"재고 부족: {item.name} (현재 {item.quantity}, 요청 {amount})")
        item.quantity -= amount
        self._log("OUT", item_id, amount)
        if item.quantity <= item.min_threshold:
            self._notify_low_stock(item)
        return item.quantity

    def get_item(self, item_id):
        return self._get_item(item_id)

    def list_low_stock(self):
        return [i for i in self.items.values() if i.quantity <= i.min_threshold]

    def total_inventory_value(self):
        return sum(i.quantity * i.unit_price for i in self.items.values())

    def export_history(self, path):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.history, f, ensure_ascii=False, indent=2)

    def _get_item(self, item_id):
        if item_id not in self.items:
            raise KeyError(f"존재하지 않는 품목입니다: {item_id}")
        return self.items[item_id]

    def _validate_amount(self, amount):
        if amount <= 0:
            raise ValueError("수량은 0보다 커야 합니다.")

    def _notify_low_stock(self, item):
        print(f"[알림] '{item.name}' 재고가 임계치 이하입니다. 현재 수량: {item.quantity}")

    def _log(self, action, item_id, amount):
        self.history.append({
            "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
            "action": action,
            "item_id": item_id,
            "amount": amount,
        })


def demo():
    mgr = InventoryManager()
    mgr.register_item("A001", "무선 마우스", quantity=50, min_threshold=10, unit_price=15000)
    mgr.register_item("A002", "기계식 키보드", quantity=30, min_threshold=5, unit_price=45000)

    mgr.stock_in("A001", 20)
    mgr.stock_out("A002", 27)

    print("현재 재고 목록:")
    for item in mgr.items.values():
        print(f" - {item.name}: {item.quantity}개")

    print("재고 부족 품목:", [i.name for i in mgr.list_low_stock()])
    print("총 재고 자산 가치:", mgr.total_inventory_value())


if __name__ == "__main__":
    demo()
