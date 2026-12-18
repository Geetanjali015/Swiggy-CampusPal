import pytest

from app.services.allocation import (
    AllocationError,
    BillLine,
    Charges,
    allocate,
    rupees_to_paise,
    shared_weights,
    split_by_weights,
)


def test_rupees_to_paise_half_up():
    assert rupees_to_paise(249) == 24900
    assert rupees_to_paise("12.345") == 1235
    assert rupees_to_paise(0.1) == 10
    assert rupees_to_paise(None) == 0


def test_split_is_exact_and_deterministic():
    # 100 paise three ways: remainder goes to the lowest user ids
    assert split_by_weights(100, {3: 1, 1: 1, 2: 1}) == {1: 34, 2: 33, 3: 33}
    for amount in (0, 1, 7, 99, 100, 12345):
        out = split_by_weights(amount, {5: 2, 9: 3, 2: 5})
        assert sum(out.values()) == amount
        assert out == split_by_weights(amount, {2: 5, 9: 3, 5: 2})


def test_equal_percentage_quantity_weights():
    assert shared_weights("equal", {1: None, 2: None}) == {1: 1, 2: 1}
    assert shared_weights("percentage", {1: 70, 2: 30}) == {1: 70, 2: 30}
    with pytest.raises(AllocationError):
        shared_weights("percentage", {1: 70, 2: 20})
    assert shared_weights("quantity", {1: 3, 2: 5}) == {1: 3, 2: 5}
    with pytest.raises(AllocationError):
        shared_weights("quantity", {1: 0, 2: 5})


def test_allocate_items_fees_discount_reconcile():
    lines = [
        BillLine("a", "Paneer roll", 15000, {1: 1}),
        BillLine("b", "Coke", 4000, {2: 1}),
        BillLine("p", "Large pizza", 59900, shared_weights("quantity", {1: 3, 2: 3, 3: 2}), shared=True, split_method="quantity"),
    ]
    charges = Charges(tax=3945, packaging=1500, delivery=3500, platform_fee=600, discount=10001)
    res = allocate(lines, charges, [1, 2, 3])
    assert res.grand_total == 15000 + 4000 + 59900 + 3945 + 1500 + 3500 + 600 - 10001
    assert sum(m.total for m in res.members.values()) == res.grand_total
    # pizza 59900 split 3:3:2
    pizza = {u: next(l["amount_paise"] for l in m.lines if l["key"] == "p") for u, m in res.members.items()}
    assert sum(pizza.values()) == 59900 and pizza[3] < pizza[1]


def test_member_with_no_items_pays_no_proportional_fees():
    res = allocate([BillLine("a", "x", 10000, {1: 1})], Charges(delivery=3000), [1, 2])
    assert res.members[2].total == 0
    assert res.members[1].total == 13000


def test_discount_larger_than_bill_rejected():
    with pytest.raises(AllocationError):
        allocate([BillLine("a", "x", 100, {1: 1})], Charges(discount=1000), [1])


def test_negative_amount_rejected():
    with pytest.raises(AllocationError):
        allocate([BillLine("a", "x", -1, {1: 1})], Charges(), [1])


def test_shared_item_rounding_never_creates_or_removes_money():
    from app.services.allocation import split_by_weights

    assert split_by_weights(10000, {1: 1, 2: 1, 3: 1}) == {1: 3334, 2: 3333, 3: 3333}   # ₹100 three ways
    assert split_by_weights(9900, {1: 1, 2: 1}) == {1: 4950, 2: 4950}                   # ₹99 two ways
    for amount in (1, 99, 9901, 12345):
        for weights in ({1: 1, 2: 1, 3: 1, 4: 1}, {1: 50, 2: 30, 3: 20}, {1: 3, 2: 2, 3: 1}):
            assert sum(split_by_weights(amount, weights).values()) == amount
