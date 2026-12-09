"""Convert truck / package spreadsheets into a cargo-fit seed file.

The output has the same shape as backend/data/mock-data.json and should be written somewhere that
git ignores (default: private/data/seed.json). Only the columns listed below are read, so other
columns in the sheets (e.g. personal data) are never copied.

Usage:
    python tools/xlsx_to_seed.py --trucks TRUCKS.xlsx --packages PACKAGES.xlsx [-o private/data/seed.json]

Truck sheet columns:   License, Size, Car type, Width, Height, Long   (metres)
Package sheet columns: CustomNo, CustomName, ItemNo1, ItemName1, Width, Height, Long   (metres)
Header names are matched on their first line, so "Width\\n(M)" matches "Width".
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from openpyxl import load_workbook


def read_sheet(path: Path, sheet: str | int) -> list[dict]:
    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb.worksheets[sheet] if isinstance(sheet, int) else wb[sheet]
    rows = ws.iter_rows(values_only=True)
    header = [str(h).split("\n")[0].strip() if h is not None else "" for h in next(rows)]
    return [dict(zip(header, row)) for row in rows]


def require(rows: list[dict], columns: list[str], what: str) -> None:
    present = set(rows[0]) if rows else set()
    missing = [c for c in columns if c not in present]
    if missing:
        raise SystemExit(f"{what}: missing columns {missing}; found {sorted(c for c in present if c)}")


def text(value) -> str:
    return "" if value is None else str(value).strip()


def dims(row: dict, max_dim: float) -> tuple[float, float, float] | None:
    try:
        length, width, height = (float(row[c]) for c in ("Long", "Width", "Height"))
    except (TypeError, ValueError):
        return None
    if not all(0 < d <= max_dim for d in (length, width, height)):
        return None
    return round(length, 4), round(width, 4), round(height, 4)


def convert_trucks(rows: list[dict], max_dim: float, stats: Counter) -> list[dict]:
    require(rows, ["License", "Size", "Car type", "Width", "Height", "Long"], "truck sheet")
    trucks: dict[str, dict] = {}
    for row in rows:
        ref = text(row["License"])
        d = dims(row, max_dim)
        if not ref or d is None:
            stats["trucks skipped (no plate or invalid dimensions)"] += 1
            continue
        if ref in trucks:
            stats["trucks duplicated (last row wins)"] += 1
        name = " ".join(filter(None, (text(row["Size"]), text(row["Car type"]))))
        trucks[ref] = {"ref": ref, "name": name or None, "length": d[0], "width": d[1], "height": d[2]}
    return sorted(trucks.values(), key=lambda t: t["ref"])


def convert_packages(rows: list[dict], max_dim: float, stats: Counter) -> list[dict]:
    require(rows, ["CustomNo", "CustomName", "ItemNo1", "ItemName1", "Width", "Height", "Long"], "package sheet")
    items: dict[str, dict] = {}
    customer_names: dict[str, str] = {}
    customer_items: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        customer, ref = text(row["CustomNo"]), text(row["ItemNo1"])
        d = dims(row, max_dim)
        if not customer or not ref or d is None:
            stats["package rows skipped (missing code or invalid dimensions)"] += 1
            continue
        item = {"ref": ref, "name": text(row["ItemName1"]) or None, "length": d[0], "width": d[1], "height": d[2]}
        if ref in items and (items[ref]["length"], items[ref]["width"], items[ref]["height"]) != d:
            stats["items with conflicting dimensions (first row wins)"] += 1
        items.setdefault(ref, item)
        customer_names.setdefault(customer, text(row["CustomName"]))
        customer_items[customer].add(ref)
    return [
        {"ref": c, "name": customer_names[c] or None, "items": [items[r] for r in sorted(customer_items[c])]}
        for c in sorted(customer_items)
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--trucks", type=Path, required=True)
    parser.add_argument("--packages", type=Path, required=True)
    parser.add_argument("--truck-sheet", default="0", help="sheet name or 0-based index (default 0)")
    parser.add_argument("--package-sheet", default="0", help="sheet name or 0-based index (default 0)")
    parser.add_argument("--max-truck-dim", type=float, default=20.0, help="metres; larger values are treated as errors")
    parser.add_argument("--max-item-dim", type=float, default=3.0, help="metres; larger values are treated as errors")
    parser.add_argument("-o", "--output", type=Path, default=Path("private/data/seed.json"))
    args = parser.parse_args()

    sheet = lambda s: int(s) if s.isdigit() else s  # noqa: E731
    stats: Counter = Counter()
    trucks = convert_trucks(read_sheet(args.trucks, sheet(args.truck_sheet)), args.max_truck_dim, stats)
    customers = convert_packages(read_sheet(args.packages, sheet(args.package_sheet)), args.max_item_dim, stats)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    seed = {"_comment": "Generated by tools/xlsx_to_seed.py. Contains real business data: do not commit.",
            "trucks": trucks, "customers": customers}
    args.output.write_text(json.dumps(seed, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    n_items = len({i["ref"] for c in customers for i in c["items"]})
    print(f"wrote {args.output}: {len(trucks)} trucks, {len(customers)} customers, {n_items} items")
    for key, n in sorted(stats.items()):
        print(f"  {key}: {n}")


if __name__ == "__main__":
    main()
