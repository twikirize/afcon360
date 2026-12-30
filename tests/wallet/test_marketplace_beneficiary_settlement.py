from decimal import Decimal

import pytest

from app.wallet.services.marketplace_settlement_service import (
    MarketplaceSettlementError,
    MarketplaceSettlementService,
    calculate_transport_distribution,
)


def test_transport_distribution_keeps_platform_commission_out_of_provider_split():
    split = calculate_transport_distribution("100000", "15", None)
    assert split["commission_amount"] == Decimal("15000.00")
    assert split["provider_net_amount"] == Decimal("85000.00")
    assert split["driver_amount"] == Decimal("85000.00")
    assert split["owner_amount"] == Decimal("0.00")
    assert (
        split["commission_amount"] + split["driver_amount"] + split["owner_amount"]
        == split["gross_amount"]
    )


def test_transport_distribution_splits_provider_net_using_vehicle_contract():
    split = calculate_transport_distribution("100000", "15", "70")
    assert split["commission_amount"] == Decimal("15000.00")
    assert split["driver_amount"] == Decimal("59500.00")
    assert split["owner_amount"] == Decimal("25500.00")
    assert (
        split["commission_amount"] + split["driver_amount"] + split["owner_amount"]
        == split["gross_amount"]
    )


@pytest.mark.parametrize("rate", ["-0.01", "100.01"])
def test_transport_distribution_rejects_invalid_commission_rates(rate):
    with pytest.raises(MarketplaceSettlementError):
        calculate_transport_distribution("100", rate)


@pytest.mark.parametrize("share", ["-1", "101"])
def test_transport_distribution_rejects_invalid_vehicle_shares(share):
    with pytest.raises(MarketplaceSettlementError):
        calculate_transport_distribution("100", "15", share)


def test_payout_schedule_is_snapshotted_and_bounded():
    from datetime import datetime, timezone, timedelta

    now = datetime(2026, 12, 30, tzinfo=timezone.utc)
    assert MarketplaceSettlementService._release_at("instant", now) == now
    assert MarketplaceSettlementService._release_at("daily", now) == now + timedelta(days=1)
    assert MarketplaceSettlementService._release_at("weekly", now) == now + timedelta(days=7)
    assert MarketplaceSettlementService._release_at("biweekly", now) == now + timedelta(days=14)
    assert MarketplaceSettlementService._release_at("manual", now) is None
    assert MarketplaceSettlementService._release_at("deferred", now, 10) == now + timedelta(days=10)
    with pytest.raises(MarketplaceSettlementError):
        MarketplaceSettlementService._release_at("deferred", now, 0)
