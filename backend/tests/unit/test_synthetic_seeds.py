"""Unit tests for the deterministic synthetic Tunisian banking portfolio generator."""

from __future__ import annotations

import statistics

import pytest

from sentinels.seeds.synthetic import (
    PROFILES,
    bct_class_for_dpd,
    generate_synthetic_customers,
    ifrs9_stage_for_bct_class,
)


def test_deterministic_for_same_seed() -> None:
    a = generate_synthetic_customers(100, seed=42)
    b = generate_synthetic_customers(100, seed=42)
    assert a == b


def test_different_seed_produces_different_portfolio() -> None:
    a = generate_synthetic_customers(50, seed=42)
    b = generate_synthetic_customers(50, seed=99)
    assert a != b


@pytest.mark.parametrize(
    ("dpd", "expected_bct", "expected_stage"),
    [
        (0, 0, 1),
        (1, 1, 2),
        (45, 1, 2),
        (89, 1, 2),
        (90, 2, 3),
        (179, 2, 3),
        (180, 3, 3),
        (359, 3, 3),
        (360, 4, 3),
        (600, 4, 3),
    ],
)
def test_bct_and_ifrs9_mapping_boundaries(dpd: int, expected_bct: int, expected_stage: int) -> None:
    bct = bct_class_for_dpd(dpd)
    assert bct == expected_bct
    assert ifrs9_stage_for_bct_class(bct) == expected_stage


def test_bct_ifrs9_dpd_and_provisioning_consistency() -> None:
    records = generate_synthetic_customers(300, seed=42)
    assert len(records) == 300
    assert len({r.id for r in records}) == 300

    for r in records:
        assert r.id.startswith("SYN-")
        assert bct_class_for_dpd(r.dpd) == r.bct_class
        assert ifrs9_stage_for_bct_class(r.bct_class) == r.risk_stage
        assert r.loan_size > 0
        assert r.credit_limit >= r.loan_size
        assert r.collateral_value >= 0
        if r.bct_class == 0:
            assert 1.0 <= r.provisioning_rate <= 2.0
            assert r.recovery_status == "none"
        elif r.bct_class == 1:
            assert 5.0 <= r.provisioning_rate <= 12.0
            assert r.on_watchlist is True
        elif r.bct_class == 2:
            assert 20.0 <= r.provisioning_rate <= 35.0
            assert r.on_watchlist is True
            assert r.recovery_status == "amicable"
        elif r.bct_class == 3:
            assert 50.0 <= r.provisioning_rate <= 65.0
            assert r.recovery_status in {"amicable", "litigation"}
        else:
            assert 85.0 <= r.provisioning_rate <= 100.0
            assert r.recovery_status in {"litigation", "write_off"}


def test_distribution_sanity_and_edge_cases() -> None:
    records = generate_synthetic_customers(500, seed=42)

    # All 3 segments and major Tunisian regions represented
    segments = {r.segment for r in records}
    assert segments == {"GGEI", "TPME", "RETAIL"}
    regions = {r.region for r in records}
    assert {"Tunis", "Sfax", "Sousse", "Bizerte", "Nabeul"}.issubset(regions)

    # Log-normal exposure skew: GGEI median >> TPME median >> RETAIL median
    med_ggei = statistics.median(r.loan_size for r in records if r.segment == "GGEI")
    med_tpme = statistics.median(r.loan_size for r in records if r.segment == "TPME")
    med_retail = statistics.median(r.loan_size for r in records if r.segment == "RETAIL")
    assert med_ggei > med_tpme * 5
    assert med_tpme > med_retail * 3

    # BCT class shares broadly match target weights (0 is majority, 4 is smallest)
    counts = {c: sum(r.bct_class == c for r in records) for c in range(5)}
    assert counts[0] > 250
    assert counts[1] > 40
    assert counts[4] > 0

    # Deliberate edge cases present
    by_id = {r.id: r for r in records}
    assert by_id["SYN-0001"].loan_size == 48_000_000.0
    assert by_id["SYN-0002"].collateral_value == 0.0
    assert by_id["SYN-0003"].loan_size / by_id["SYN-0003"].credit_limit > 0.99
    assert by_id["SYN-0004"].risk_stage == 1 and by_id["SYN-0004"].on_watchlist is True


def test_profiles_defined() -> None:
    assert PROFILES["demo"].synthetic_customers == 0
    assert PROFILES["large"].synthetic_customers == 500
    assert PROFILES["stress"].synthetic_customers == 5000
