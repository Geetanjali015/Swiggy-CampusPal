"""Deterministic bill allocation in integer paise.

Guarantee: the sum of every member's ``total`` equals
``item_total + charges - discount`` exactly, to the paisa.

Rounding uses the largest-remainder method. Ties are broken by ascending
user id, so the same input always yields the same output.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal


class AllocationError(ValueError):
    pass


def rupees_to_paise(value: float | int | str | Decimal | None) -> int:
    """Convert a rupee amount (as Swiggy returns it) to integer paise, half-up."""
    if value is None or value == "":
        return 0
    d = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return int(d * 100)


def split_by_weights(amount: int, weights: dict[int, int]) -> dict[int, int]:
    """Split ``amount`` paise proportionally to integer ``weights`` (largest remainder)."""
    if amount < 0:
        raise AllocationError("amount must be non-negative")
    if not weights:
        if amount == 0:
            return {}
        raise AllocationError("cannot split a non-zero amount across no members")
    if any(w < 0 for w in weights.values()):
        raise AllocationError("weights must be non-negative")
    total_w = sum(weights.values())
    if total_w == 0:
        raise AllocationError("weights must not all be zero")
    shares = {u: amount * w // total_w for u, w in weights.items()}
    remainder = amount - sum(shares.values())
    order = sorted(weights, key=lambda u: (-((amount * weights[u]) % total_w), u))
    for u in order[:remainder]:
        shares[u] += 1
    return shares


@dataclass
class BillLine:
    key: str
    name: str
    amount_paise: int
    weights: dict[int, int]  # user_id -> weight
    quantity: int = 1
    shared: bool = False
    split_method: str = "single"  # single | equal | percentage | quantity


@dataclass
class Charges:
    tax: int = 0
    packaging: int = 0
    delivery: int = 0
    platform_fee: int = 0
    other: int = 0
    discount: int = 0

    @property
    def total_charges(self) -> int:
        return self.tax + self.packaging + self.delivery + self.platform_fee + self.other


@dataclass
class MemberShare:
    user_id: int
    items: int = 0
    charges: int = 0
    discount: int = 0
    lines: list[dict] = field(default_factory=list)

    @property
    def total(self) -> int:
        return self.items + self.charges - self.discount


@dataclass
class AllocationResult:
    item_total: int
    charges: Charges
    members: dict[int, MemberShare]

    @property
    def grand_total(self) -> int:
        return self.item_total + self.charges.total_charges - self.charges.discount


def shared_weights(method: str, participants: dict[int, int | None]) -> dict[int, int]:
    """Normalise a shared item's split to integer weights.

    * equal: every participant weight 1
    * percentage: weights are percentage points and must sum to 100
    * quantity: weights are units (e.g. pizza slices), each >= 1
    """
    if not participants:
        raise AllocationError("a shared item needs at least one participant")
    if method == "equal":
        return {u: 1 for u in participants}
    if method == "percentage":
        vals = {u: int(w or 0) for u, w in participants.items()}
        if sum(vals.values()) != 100 or any(v < 0 for v in vals.values()):
            raise AllocationError("percentage split must be non-negative and sum to 100")
        return vals
    if method == "quantity":
        vals = {u: int(w or 0) for u, w in participants.items()}
        if any(v < 1 for v in vals.values()):
            raise AllocationError("quantity split needs at least 1 unit per participant")
        return vals
    raise AllocationError(f"unknown split method {method!r}")


def allocate(lines: list[BillLine], charges: Charges, members: list[int]) -> AllocationResult:
    """Allocate item lines directly and charges/discount pro-rata to item subtotal."""
    shares: dict[int, MemberShare] = {u: MemberShare(u) for u in sorted(set(members))}
    for line in lines:
        for u in line.weights:
            shares.setdefault(u, MemberShare(u))
    item_total = 0
    for line in lines:
        if line.amount_paise < 0:
            raise AllocationError("line amounts must be non-negative")
        item_total += line.amount_paise
        split = split_by_weights(line.amount_paise, line.weights)
        for u, amt in split.items():
            shares[u].items += amt
            shares[u].lines.append(
                {
                    "key": line.key,
                    "name": line.name,
                    "amount_paise": amt,
                    "line_total_paise": line.amount_paise,
                    "shared": line.shared,
                    "split_method": line.split_method,
                    "weight": line.weights[u],
                    "weight_total": sum(line.weights.values()),
                }
            )

    if charges.discount > item_total + charges.total_charges:
        raise AllocationError("discount exceeds bill")

    basis = {u: s.items for u, s in shares.items()}
    if sum(basis.values()) == 0:
        basis = {u: 1 for u in shares}  # nothing ordered: spread fixed fees evenly
    for u, amt in split_by_weights(charges.total_charges, basis).items():
        shares[u].charges = amt
    for u, amt in split_by_weights(charges.discount, basis).items():
        shares[u].discount = amt

    result = AllocationResult(item_total=item_total, charges=charges, members=shares)
    assert sum(s.total for s in shares.values()) == result.grand_total, "allocation must reconcile exactly"
    return result


def estimate_demo_charges(item_total: int, line_count: int) -> Charges:
    """Sample charge schedule for DEMO mode only (clearly labelled as an estimate)."""
    if item_total == 0:
        return Charges()
    tax = (item_total * 5 + 50) // 100  # 5% GST, half-up
    packaging = min(line_count * 500, 4000)  # Rs 5 per line, capped at Rs 40
    delivery = 0 if item_total >= 49900 else 3500  # free above Rs 499
    platform_fee = 600
    return Charges(tax=tax, packaging=packaging, delivery=delivery, platform_fee=platform_fee)
