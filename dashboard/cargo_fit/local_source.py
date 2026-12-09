"""Read-only data source backed by a seed JSON file (same shape as backend/data/mock-data.json).

Used for the standalone public demo: no Strapi, no database, nothing writable.
"""

from __future__ import annotations

import json
from pathlib import Path

from .packing import Item, Truck, parse_rotations
from .strapi_client import Option, StrapiError


class LocalDataSource:
    def __init__(self, path: str | Path) -> None:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        self._trucks = {t["ref"]: t for t in data["trucks"]}
        self._customers = {c["ref"]: c for c in data["customers"]}
        self._items = {i["ref"]: i for c in data["customers"] for i in c["items"]}

    def trucks(self) -> list[Option]:
        return [Option(t["ref"], t.get("name")) for t in self._trucks.values()]

    def customers(self) -> list[Option]:
        return [Option(c["ref"], c.get("name")) for c in self._customers.values()]

    def customer_items(self, customer_ref: str) -> list[Option]:
        if customer_ref not in self._customers:
            raise StrapiError(f"Customer {customer_ref!r} not found")
        items = self._customers[customer_ref]["items"]
        return sorted((Option(i["ref"], i.get("name")) for i in items), key=lambda o: o.ref)

    def truck(self, ref: str, margins: tuple[float, float, float]) -> Truck:
        if ref not in self._trucks:
            raise StrapiError(f"Truck {ref!r} not found")
        t = self._trucks[ref]
        return Truck(t["ref"], float(t["length"]), float(t["width"]), float(t["height"]), margins)

    def items(self, quantities: dict[str, int]) -> list[Item]:
        missing = [ref for ref in quantities if ref not in self._items]
        if missing:
            raise StrapiError(f"Items not found: {', '.join(missing)}")
        result: list[Item] = []
        for ref, qty in quantities.items():
            r = self._items[ref]
            item = Item(ref, float(r["length"]), float(r["width"]), float(r["height"]), parse_rotations(r.get("orientation")))
            result.extend([item] * qty)
        return result
