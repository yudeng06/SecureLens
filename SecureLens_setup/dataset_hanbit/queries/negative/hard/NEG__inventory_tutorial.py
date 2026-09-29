class Inventory:
    """A simple inventory example from a Python tutorial."""

    def __init__(self):
        self.stock = {}

    def add(self, name, count):
        self.stock[name] = self.stock.get(name, 0) + count

    def remove(self, name, count):
        if self.stock.get(name, 0) < count:
            raise ValueError("not enough items")
        self.stock[name] -= count

    def report(self):
        for name, count in sorted(self.stock.items()):
            print(f"{name}: {count}")


inv = Inventory()
inv.add("apple", 10)
inv.remove("apple", 3)
inv.report()
