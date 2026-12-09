"""Greedy 3D packing of boxes into a single truck.

Approach (same family as the original implementation, with correctness fixes):

* Items are sorted biggest-volume first.
* Candidate positions ("pivots") start at the origin; every placed box adds three new pivots at its
  far corners along length, width and height.
* Pivots are tried in wall-building order: nearest the cab first (x), then lowest (z), then across
  the width (y). The first pivot where the item fits in an allowed rotation wins.
* When several rotations fit, a rotation preference picks one. ``pack()`` runs every preference and
  keeps the best result (most volume loaded, then shortest load length).
* A placement is valid when it is inside the usable space, does not overlap other boxes and, if it
  is above the floor, its whole base rests on the tops of boxes below it (``min_support``).

Coordinates: x = length (cab -> doors), y = width, z = height. Units are whatever the caller uses
(metres in the demo data).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Iterable, Sequence

import numpy as np

EPS = 1e-9


class Rotation:
    """Which original dimension ends up on the (x, y, z) axes."""

    LWH = 0  # as given
    HLW = 1
    HWL = 2
    WHL = 3
    WLH = 4  # turned 90 degrees on the floor
    LHW = 5

    ALL = (LWH, HLW, HWL, WHL, WLH, LHW)
    UPRIGHT = (LWH, WLH)  # height stays vertical


def parse_rotations(value: object) -> tuple[int, ...]:
    """Turn the Strapi ``orientation`` field into a tuple of allowed rotation ids.

    Accepts ``None``/empty (all rotations), ``"any"``, ``"upright"`` or a list of ids 0-5.
    """
    if value is None or value == [] or value == "any":
        return Rotation.ALL
    if value == "upright":
        return Rotation.UPRIGHT
    if isinstance(value, Iterable) and not isinstance(value, (str, bytes)):
        rotations = tuple(dict.fromkeys(int(v) for v in value))
        if rotations and all(r in Rotation.ALL for r in rotations):
            return rotations
    raise ValueError(f"invalid orientation {value!r}: use 'any', 'upright' or a list of ids 0-5")


@dataclass(frozen=True)
class Item:
    ref: str
    length: float
    width: float
    height: float
    rotations: tuple[int, ...] = Rotation.ALL

    def __post_init__(self) -> None:
        if min(self.length, self.width, self.height) <= 0:
            raise ValueError(f"item {self.ref}: dimensions must be positive")
        if not self.rotations:
            raise ValueError(f"item {self.ref}: at least one rotation must be allowed")

    @property
    def volume(self) -> float:
        return self.length * self.width * self.height

    def dimensions(self, rotation: int) -> tuple[float, float, float]:
        l, w, h = self.length, self.width, self.height
        return {
            Rotation.LWH: (l, w, h),
            Rotation.HLW: (h, l, w),
            Rotation.HWL: (h, w, l),
            Rotation.WHL: (w, h, l),
            Rotation.WLH: (w, l, h),
            Rotation.LHW: (l, h, w),
        }[rotation]


@dataclass(frozen=True)
class Truck:
    """A cargo space. ``margins`` shrink the usable space per axis (length, width, height)."""

    ref: str
    length: float
    width: float
    height: float
    margins: tuple[float, float, float] = (1.0, 1.0, 1.0)

    def __post_init__(self) -> None:
        if min(self.length, self.width, self.height) <= 0:
            raise ValueError(f"truck {self.ref}: dimensions must be positive")
        if not all(0 < m <= 1 for m in self.margins):
            raise ValueError(f"truck {self.ref}: margins must be in (0, 1]")

    @property
    def usable(self) -> tuple[float, float, float]:
        ml, mw, mh = self.margins
        return self.length * ml, self.width * mw, self.height * mh

    @property
    def volume(self) -> float:
        return self.length * self.width * self.height

    @property
    def usable_volume(self) -> float:
        l, w, h = self.usable
        return l * w * h


@dataclass(frozen=True)
class Placement:
    item: Item
    position: tuple[float, float, float]
    size: tuple[float, float, float]
    rotation: int

    @property
    def max_corner(self) -> tuple[float, float, float]:
        return tuple(p + s for p, s in zip(self.position, self.size))  # type: ignore[return-value]


@dataclass
class PackResult:
    truck: Truck
    strategy: str = ""
    placed: list[Placement] = field(default_factory=list)
    unplaced: list[Item] = field(default_factory=list)

    @property
    def packed_volume(self) -> float:
        return sum(p.item.volume for p in self.placed)

    @property
    def fill_ratio_usable(self) -> float:
        return self.packed_volume / self.truck.usable_volume

    @property
    def fill_ratio_total(self) -> float:
        return self.packed_volume / self.truck.volume

    @property
    def load_length(self) -> float:
        """How far from the cab the load reaches (x extent)."""
        return max((p.max_corner[0] for p in self.placed), default=0.0)

    def placed_counts(self) -> dict[str, int]:
        return dict(sorted(Counter(p.item.ref for p in self.placed).items()))

    def unplaced_counts(self) -> dict[str, int]:
        return dict(sorted(Counter(i.ref for i in self.unplaced).items()))

    def summary(self) -> str:
        l, w, h = self.truck.usable
        lines = [
            f"Truck: {self.truck.ref}",
            f"- Usable space (L x W x H): {l:.3f} x {w:.3f} x {h:.3f}",
            f"- Items placed: {len(self.placed)} / {len(self.placed) + len(self.unplaced)}",
            f"- Fill ratio (usable space): {self.fill_ratio_usable:.1%}",
            f"- Fill ratio (full cargo box): {self.fill_ratio_total:.1%}",
            f"- Load length: {self.load_length:.3f}",
            f"- Rotation strategy: {self.strategy}",
            "Placed:",
            *(f"- {ref}: {n}" for ref, n in self.placed_counts().items()),
        ]
        if self.unplaced:
            lines += ["Did not fit:", *(f"- {ref}: {n}" for ref, n in self.unplaced_counts().items())]
        return "\n".join(lines)


# Rotation preferences: sort keys over the rotated size (dx, dy, dz); the smallest key wins.
ROTATION_PREFERENCES = {
    "narrow": lambda s: (s[1], s[0], s[2]),  # least width, then least length (original behaviour)
    "low": lambda s: (s[2], s[1], s[0]),  # lowest centre of gravity
    "shallow": lambda s: (s[0], s[2], s[1]),  # thinnest walls along the length
}


class Packer:
    def __init__(self, truck: Truck, min_support: float = 1.0, rotation_preference: str = "narrow") -> None:
        if not 0 < min_support <= 1:
            raise ValueError("min_support must be in (0, 1]")
        if rotation_preference not in ROTATION_PREFERENCES:
            raise ValueError(f"rotation_preference must be one of {sorted(ROTATION_PREFERENCES)}")
        self.truck = truck
        self.rotation_preference = rotation_preference
        self._rotation_key = ROTATION_PREFERENCES[rotation_preference]
        self.min_support = min_support
        self._bounds = np.array(truck.usable)
        self._mins = np.empty((0, 3))
        self._maxs = np.empty((0, 3))
        self._pivots: set[tuple[float, float, float]] = {(0.0, 0.0, 0.0)}

    # --- geometry checks -------------------------------------------------------------------
    def _overlaps(self, lo: np.ndarray, hi: np.ndarray) -> bool:
        if not len(self._mins):
            return False
        sep = (hi <= self._mins + EPS) | (lo >= self._maxs - EPS)
        return bool((~sep.any(axis=1)).any())

    def _supported(self, lo: np.ndarray, hi: np.ndarray) -> bool:
        if lo[2] <= EPS:
            return True
        below = np.abs(self._maxs[:, 2] - lo[2]) <= 1e-6
        if not below.any():
            return False
        mins, maxs = self._mins[below], self._maxs[below]
        dx = np.clip(np.minimum(hi[0], maxs[:, 0]) - np.maximum(lo[0], mins[:, 0]), 0, None)
        dy = np.clip(np.minimum(hi[1], maxs[:, 1]) - np.maximum(lo[1], mins[:, 1]), 0, None)
        base = (hi[0] - lo[0]) * (hi[1] - lo[1])
        # boxes never overlap each other, so the summed overlaps equal the supported area
        return float((dx * dy).sum()) >= base * self.min_support - 1e-9

    def _fits(self, pivot: tuple[float, float, float], size: tuple[float, float, float]) -> bool:
        lo = np.array(pivot)
        hi = lo + np.array(size)
        return bool((hi <= self._bounds + EPS).all()) and not self._overlaps(lo, hi) and self._supported(lo, hi)

    # --- placement -------------------------------------------------------------------------
    def _best_rotation(self, item: Item, pivot) -> tuple[int, tuple[float, float, float]] | None:
        options = [(r, item.dimensions(r)) for r in item.rotations]
        options = [(r, s) for r, s in options if self._fits(pivot, s)]
        if not options:
            return None
        return min(options, key=lambda o: self._rotation_key(o[1]))

    def _place(self, item: Item) -> Placement | None:
        for pivot in sorted(self._pivots, key=lambda p: (p[0], p[2], p[1])):
            choice = self._best_rotation(item, pivot)
            if choice is None:
                continue
            rotation, size = choice
            placement = Placement(item, pivot, size, rotation)
            lo, hi = np.array(pivot), np.array(placement.max_corner)
            self._mins = np.vstack([self._mins, lo])
            self._maxs = np.vstack([self._maxs, hi])
            self._pivots.discard(pivot)
            x, y, z = pivot
            for new in ((hi[0], y, z), (x, hi[1], z), (x, y, hi[2])):
                new = tuple(round(float(v), 9) for v in new)
                if all(n < b - EPS for n, b in zip(new, self._bounds)):
                    self._pivots.add(new)
            return placement
        return None

    def pack(self, items: Sequence[Item]) -> PackResult:
        result = PackResult(self.truck, strategy=self.rotation_preference)
        ordered = sorted(items, key=lambda i: (-i.volume, i.ref))
        failed_since_last_place: set[Item] = set()
        for item in ordered:
            # the state only changes when something is placed, so an identical item that just
            # failed will fail again
            if item in failed_since_last_place:
                result.unplaced.append(item)
                continue
            placement = self._place(item)
            if placement is None:
                failed_since_last_place.add(item)
                result.unplaced.append(item)
            else:
                failed_since_last_place.clear()
                result.placed.append(placement)
        return result


def pack(
    truck: Truck, items: Sequence[Item], min_support: float = 1.0, rotation_preference: str | None = None
) -> PackResult:
    """Pack ``items`` into ``truck``. Without ``rotation_preference`` all preferences are tried."""
    preferences = [rotation_preference] if rotation_preference else list(ROTATION_PREFERENCES)
    results = [Packer(truck, min_support, pref).pack(items) for pref in preferences]
    return max(results, key=lambda r: (round(r.packed_volume, 9), -r.load_length))
