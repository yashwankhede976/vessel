"""Unit tests for the spot-vs-contract comparison engine."""
from decimal import Decimal

import pytest

from apps.decisions.services.spot_vs_contract import (
    STRATEGIES,
    SpotVsContractError,
    SpotVsContractInput,
    compare_strategies,
)


def _inp(**kw):
    base = dict(spot_freight_per_tonne="22", cargo_tonnes="55000",
                freight_volatility=0.5, base_demurrage_cost="40000",
                non_freight_cost="300000", congestion_score=60)
    base.update(kw)
    return SpotVsContractInput(**base)


def test_all_four_strategies_returned():
    r = compare_strategies(_inp())
    assert {o.strategy for o in r.options} == set(STRATEGIES)


def test_committed_strategies_cheaper_freight_than_spot():
    r = compare_strategies(_inp())
    spot = next(o for o in r.options if o.strategy == "SPOT")
    multi = next(o for o in r.options if o.strategy == "MULTI_VOYAGE")
    assert multi.expected_freight_per_tonne < spot.expected_freight_per_tonne


def test_committed_strategies_lower_volatility_exposure():
    r = compare_strategies(_inp())
    spot = next(o for o in r.options if o.strategy == "SPOT")
    multi = next(o for o in r.options if o.strategy == "MULTI_VOYAGE")
    assert multi.volatility_exposure < spot.volatility_exposure


def test_options_sorted_by_risk_adjusted_cost():
    r = compare_strategies(_inp())
    costs = [o.risk_adjusted_cost for o in r.options]
    assert costs == sorted(costs)


def test_savings_non_negative_and_currency_present():
    r = compare_strategies(_inp())
    assert r.expected_savings >= Decimal("0")
    assert r.currency == "USD"
    assert r.reason


def test_zero_cargo_raises():
    with pytest.raises(SpotVsContractError):
        compare_strategies(_inp(cargo_tonnes="0"))


def test_bad_volatility_raises():
    with pytest.raises(SpotVsContractError):
        compare_strategies(_inp(freight_volatility=1.5))


def test_missing_optional_inputs_ok():
    r = compare_strategies(
        SpotVsContractInput(spot_freight_per_tonne="20", cargo_tonnes="10000")
    )
    assert r.recommended_strategy in STRATEGIES


# --- D8: the comparison must respond to the expected market move -------------
def _compare(move=None, **over):
    from apps.decisions.services.spot_vs_contract import SpotVsContractInput, compare_strategies

    kwargs = dict(
        spot_freight_per_tonne=Decimal("22"), cargo_tonnes=Decimal("75000"),
        freight_volatility=0.4, congestion_score=40, expected_market_move_pct=move,
    )
    kwargs.update(over)
    return compare_strategies(SpotVsContractInput(**kwargs))


def test_flat_or_rising_market_favours_committing():
    for move in (None, 0.0, 0.05, 0.2):
        assert _compare(move).recommended_strategy == "MULTI_VOYAGE", move


def test_a_large_expected_fall_favours_spot():
    for move in (-0.3, -0.5):
        assert _compare(move).recommended_strategy == "SPOT", move


def test_the_winner_is_not_predetermined():
    winners = {_compare(m).recommended_strategy for m in (None, -0.5, -0.3, 0.2)}
    assert len(winners) > 1


def test_result_states_the_market_assumption_it_used():
    flat = _compare(None)
    assert flat.market_move_supplied is False and flat.assumed_market_move == 0.0
    assert "assumed flat" in flat.reason
    given = _compare(-0.3)
    assert given.market_move_supplied is True and given.assumed_market_move == -0.3
    assert "-30.0%" in given.reason
    assert given.to_dict()["assumed_market_move"] == -0.3


def test_zero_move_matches_the_legacy_cost():
    """move=None and move=0 must give identical numbers (back-compat)."""
    a, b = _compare(None), _compare(0.0)
    assert [str(o.total_cost) for o in a.options] == [str(o.total_cost) for o in b.options]


def test_out_of_range_move_is_rejected():
    import pytest as _pytest
    from apps.decisions.services.spot_vs_contract import SpotVsContractError

    for bad in (-0.95, 5.5):
        with _pytest.raises(SpotVsContractError):
            _compare(bad)
