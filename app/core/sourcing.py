"""Sourcing-lane definitions and policy guardrails."""
from enum import StrEnum


class SourcingLane(StrEnum):
    WHOLESALE = "wholesale"
    OWNED_INVENTORY = "owned_inventory"
    DIGITAL = "digital"


EXCLUDED_SOURCING_METHODS = frozenset({"retail_arbitrage_dropshipping"})


def validate_sourcing_lane(lane: SourcingLane, *, eligibility_verified: bool = False) -> None:
    if lane is SourcingLane.DIGITAL and not eligibility_verified:
        raise ValueError("Digital product eligibility must be verified before activation")
