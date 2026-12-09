"""Small read-only client for the cargo-fit Strapi 5 REST API."""

from __future__ import annotations

import os
from dataclasses import dataclass

import requests

from .packing import Item, Truck, parse_rotations


class StrapiError(RuntimeError):
    pass


@dataclass(frozen=True)
class Option:
    ref: str
    name: str | None = None

    @property
    def label(self) -> str:
        return f"{self.ref} - {self.name}" if self.name else self.ref


class StrapiClient:
    def __init__(self, base_url: str | None = None, token: str | None = None, timeout: float = 10.0) -> None:
        self.base_url = (base_url or os.environ.get("STRAPI_URL", "http://localhost:1337")).rstrip("/")
        token = token if token is not None else os.environ.get("STRAPI_TOKEN", "")
        self.timeout = timeout
        self.session = requests.Session()
        self.session.trust_env = False
        if token:
            self.session.headers["Authorization"] = f"Bearer {token}"

    def _get(self, path: str, params: dict | None = None) -> dict:
        url = f"{self.base_url}/api/{path}"
        try:
            response = self.session.get(url, params=params, timeout=self.timeout)
        except requests.RequestException as exc:
            raise StrapiError(f"Cannot reach Strapi at {self.base_url}: {exc}") from exc
        if response.status_code in (401, 403):
            raise StrapiError("Strapi rejected the API token (check STRAPI_TOKEN / DASHBOARD_API_TOKEN)")
        if not response.ok:
            raise StrapiError(f"Strapi returned HTTP {response.status_code} for {path}")
        return response.json()

    def _get_all(self, path: str, params: dict | None = None, page_size: int = 100) -> list[dict]:
        rows: list[dict] = []
        page = 1
        while True:
            query = {**(params or {}), "pagination[page]": page, "pagination[pageSize]": page_size}
            body = self._get(path, query)
            rows.extend(body.get("data", []))
            if page >= body.get("meta", {}).get("pagination", {}).get("pageCount", 1):
                return rows
            page += 1

    @staticmethod
    def _in_filter(refs: list[str]) -> dict:
        return {f"filters[ref][$in][{i}]": ref for i, ref in enumerate(refs)}

    # --- dropdown data ---------------------------------------------------------------------
    def trucks(self) -> list[Option]:
        rows = self._get_all("trucks", {"sort": "ref", "fields[0]": "ref", "fields[1]": "name"})
        return [Option(r["ref"], r.get("name")) for r in rows]

    def customers(self) -> list[Option]:
        rows = self._get_all("customers", {"sort": "ref", "fields[0]": "ref", "fields[1]": "name"})
        return [Option(r["ref"], r.get("name")) for r in rows]

    def customer_items(self, customer_ref: str) -> list[Option]:
        body = self._get(
            "customers",
            {"filters[ref][$eq]": customer_ref, "populate[items][fields][0]": "ref", "populate[items][fields][1]": "name"},
        )
        if not body.get("data"):
            raise StrapiError(f"Customer {customer_ref!r} not found")
        items = body["data"][0].get("items") or []
        return sorted((Option(i["ref"], i.get("name")) for i in items), key=lambda o: o.ref)

    # --- packing inputs --------------------------------------------------------------------
    def truck(self, ref: str, margins: tuple[float, float, float]) -> Truck:
        body = self._get("trucks", {"filters[ref][$eq]": ref})
        if not body.get("data"):
            raise StrapiError(f"Truck {ref!r} not found")
        t = body["data"][0]
        return Truck(t["ref"], float(t["length"]), float(t["width"]), float(t["height"]), margins)

    def items(self, quantities: dict[str, int]) -> list[Item]:
        """Fetch all requested items in one request and expand them by quantity."""
        refs = list(quantities)
        rows = self._get_all("items", self._in_filter(refs)) if refs else []
        by_ref = {r["ref"]: r for r in rows}
        missing = [ref for ref in refs if ref not in by_ref]
        if missing:
            raise StrapiError(f"Items not found: {', '.join(missing)}")
        items: list[Item] = []
        for ref, qty in quantities.items():
            r = by_ref[ref]
            try:
                rotations = parse_rotations(r.get("orientation"))
            except ValueError as exc:
                raise StrapiError(f"Item {ref}: {exc}") from exc
            item = Item(ref, float(r["length"]), float(r["width"]), float(r["height"]), rotations)
            items.extend([item] * qty)
        return items
