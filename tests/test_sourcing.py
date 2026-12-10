import pytest

from app.core.sourcing import SourcingLane, validate_sourcing_lane


def test_wholesale_and_owned_inventory_are_supported():
    validate_sourcing_lane(SourcingLane.WHOLESALE)
    validate_sourcing_lane(SourcingLane.OWNED_INVENTORY)


def test_digital_requires_eligibility_verification():
    with pytest.raises(ValueError):
        validate_sourcing_lane(SourcingLane.DIGITAL)
    validate_sourcing_lane(SourcingLane.DIGITAL, eligibility_verified=True)
