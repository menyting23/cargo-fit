import itertools
import random

import pytest

from cargo_fit.packing import Item, Rotation, Truck, pack, parse_rotations


def boxes_overlap(a, b, eps=1e-9):
    return all(
        a.position[k] < b.max_corner[k] - eps and b.position[k] < a.max_corner[k] - eps for k in range(3)
    )


def assert_valid(result):
    bounds = result.truck.usable
    for p in result.placed:
        assert all(p.position[k] >= -1e-9 for k in range(3))
        assert all(p.max_corner[k] <= bounds[k] + 1e-9 for k in range(3))
        assert p.rotation in p.item.rotations
        assert sorted(p.size) == pytest.approx(sorted((p.item.length, p.item.width, p.item.height)))
    for a, b in itertools.combinations(result.placed, 2):
        assert not boxes_overlap(a, b), f"{a} overlaps {b}"
    # every box above the floor rests fully on boxes directly below it
    for p in result.placed:
        if p.position[2] <= 1e-9:
            continue
        area = 0.0
        for q in result.placed:
            if abs(q.max_corner[2] - p.position[2]) > 1e-6:
                continue
            dx = min(p.max_corner[0], q.max_corner[0]) - max(p.position[0], q.position[0])
            dy = min(p.max_corner[1], q.max_corner[1]) - max(p.position[1], q.position[1])
            area += max(dx, 0) * max(dy, 0)
        assert area >= p.size[0] * p.size[1] - 1e-9, f"{p} is floating"


def test_single_item_at_origin():
    r = pack(Truck("T", 2, 2, 2), [Item("A", 1, 1, 1)])
    assert len(r.placed) == 1 and not r.unplaced
    assert r.placed[0].position == (0, 0, 0)
    assert r.fill_ratio_total == pytest.approx(1 / 8)


def test_exact_fit_fills_truck():
    items = [Item(f"C{i}", 1, 1, 1) for i in range(8)]
    r = pack(Truck("T", 2, 2, 2), items)
    assert len(r.placed) == 8
    assert r.fill_ratio_usable == pytest.approx(1.0)
    assert_valid(r)


def test_oversize_item_is_unplaced():
    r = pack(Truck("T", 1, 1, 1), [Item("BIG", 2, 0.5, 0.5, Rotation.UPRIGHT)])
    assert not r.placed and [i.ref for i in r.unplaced] == ["BIG"]


def test_rotation_makes_item_fit():
    # 2m long item only fits standing up in a 1 x 1 x 2 truck
    r = pack(Truck("T", 1, 1, 2), [Item("POLE", 2, 0.5, 0.5)])
    assert len(r.placed) == 1
    assert r.placed[0].size[2] == pytest.approx(2)


def test_upright_items_keep_height_vertical():
    items = [Item("U", 0.5, 0.3, 0.9, Rotation.UPRIGHT) for _ in range(20)]
    r = pack(Truck("T", 2, 1.5, 2), items)
    assert r.placed
    assert all(p.size[2] == pytest.approx(0.9) for p in r.placed)
    assert_valid(r)


def test_upright_item_does_not_fit_if_it_must_lie_down():
    r = pack(Truck("T", 2, 2, 0.5), [Item("TALL", 0.4, 0.4, 1.0, Rotation.UPRIGHT)])
    assert not r.placed


def test_margins_shrink_usable_space():
    truck = Truck("T", 1, 1, 1, margins=(0.9, 0.9, 0.8))
    assert truck.usable == pytest.approx((0.9, 0.9, 0.8))
    r = pack(truck, [Item("FULL", 1, 1, 1)])
    assert r.unplaced


def test_no_floating_items_over_gaps():
    # a wide item must not be stacked on a narrow one (it would overhang into empty space)
    truck = Truck("T", 1, 1, 0.6)
    items = [Item("WIDE", 1, 1, 0.3, (Rotation.LWH,)), Item("NARROW", 0.5, 0.5, 0.3, (Rotation.LWH,))]
    r = pack(truck, items)
    assert_valid(r)


def test_partial_support_allowed_when_configured():
    truck = Truck("T", 1, 1, 0.6)
    base = Item("BASE", 0.5, 1, 0.3, (Rotation.LWH,))
    top = Item("TOP", 0.8, 1, 0.1, (Rotation.LWH,))
    # TOP cannot go beside BASE (0.5 + 0.8 > 1); on top of it only 62.5 % of its base is supported
    strict = pack(truck, [base, top])
    loose = pack(truck, [base, top], min_support=0.6)
    assert [i.ref for i in strict.unplaced] == ["TOP"]
    top_loose = next(p for p in loose.placed if p.item.ref == "TOP")
    assert top_loose.position[2] == pytest.approx(0.3)


def test_random_loads_are_always_valid():
    rng = random.Random(42)
    for _ in range(15):
        items = [
            Item(
                f"I{k}",
                round(rng.uniform(0.2, 1.2), 2),
                round(rng.uniform(0.2, 1.0), 2),
                round(rng.uniform(0.2, 1.0), 2),
                rng.choice([Rotation.ALL, Rotation.UPRIGHT]),
            )
            for k in range(rng.randint(5, 60))
        ]
        r = pack(Truck("T", 4, 2.2, 2.2), items)
        assert len(r.placed) + len(r.unplaced) == len(items)
        assert_valid(r)


def test_regression_fill_ratio_identical_cartons():
    # 0.6 x 0.4 x 0.4 cartons in a 3.0 x 1.6 x 1.6 space: 5 x 4 x 4 = 80 fit perfectly
    items = [Item("CTN", 0.6, 0.4, 0.4) for _ in range(100)]
    r = pack(Truck("T", 3.0, 1.6, 1.6), items)
    assert len(r.placed) == 80
    assert r.fill_ratio_usable == pytest.approx(1.0)
    assert_valid(r)


@pytest.mark.parametrize(
    "value,expected",
    [(None, Rotation.ALL), ([], Rotation.ALL), ("any", Rotation.ALL), ("upright", Rotation.UPRIGHT), ([0, 4], (0, 4))],
)
def test_parse_rotations(value, expected):
    assert parse_rotations(value) == expected


@pytest.mark.parametrize("value", [[7], "sideways", [0, "x"]])
def test_parse_rotations_rejects_invalid(value):
    with pytest.raises(ValueError):
        parse_rotations(value)


def test_invalid_dimensions_rejected():
    with pytest.raises(ValueError):
        Item("BAD", 0, 1, 1)
    with pytest.raises(ValueError):
        Truck("BAD", 1, 1, 1, margins=(0, 1, 1))


def test_pack_keeps_best_strategy():
    items = [Item("CTN", 0.6, 0.4, 0.4) for _ in range(100)] + [Item("TUBE", 1.5, 0.25, 0.25) for _ in range(10)]
    truck = Truck("T", 3.0, 1.6, 1.6)
    best = pack(truck, items)
    for pref in ("narrow", "low", "shallow"):
        assert best.packed_volume >= pack(truck, items, rotation_preference=pref).packed_volume - 1e-9


def test_unknown_strategy_rejected():
    with pytest.raises(ValueError):
        pack(Truck("T", 1, 1, 1), [], rotation_preference="sideways")
