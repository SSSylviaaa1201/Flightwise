"""Independent small-case checks for the delivered group-allocation patch.

These are synthetic algorithm checks, not supplier quotes or cloud evidence.
No database, external requests, credentials, or production records are used.
"""
from itertools import product
from pathlib import Path
import sys

import pytest

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE))
from services.analytics.optimizer import solve_quotes
from platform_core.flight_groups import seat_count, flight_key, stock_key


def offer(identity, price, duration, *, flight=None, seats=9, scope="per_person", quoted=1, confirmed=True):
    return {"id":identity,"flight_number":flight or identity,"origin":"PEK","destination":"SHA",
            "date":"2026-12-10","departure":"08:00","arrival":"12:00",
            "duration_minutes":duration,"price":price,"currency":"CNY",
            "available_seats":seats,"price_scope":scope,"quoted_passengers":quoted,
            "party_price_confirmed":confirmed,"inventory_pool":"economy"}


def test_together_group_respects_capacity_and_multiplies_per_person_prices():
    groups=[[offer("low",100,100,seats=2),offer("fits",120,120,seats=3)]]
    r=solve_quotes(groups,1000,"cost",party_sizes=[3])
    assert r["status"]=="optimal"
    assert [(x["id"],x["passengers"],x["price"]) for x in r["choices"]]==[("fits",3,360)]
    assert r["metrics"]["total_person_minutes"]==360
    assert r["estimated_prices"] is True


def test_flexible_can_split_while_together_cannot():
    groups=[[offer("A",100,100,seats=2),offer("B",110,110,seats=2)]]
    assert solve_quotes(groups,1000,"cost",party_sizes=[3])["status"]=="infeasible"
    r=solve_quotes(groups,1000,"cost",party_sizes=[3],group_modes=["flexible"])
    assert r["status"]=="optimal" and r["split_group_count"]==1
    assert r["metrics"]["cost"]==310
    assert sorted((x["id"],x["passengers"])for x in r["choices"])==[("A",2),("B",1)]
    assert sorted(i for x in r["choices"]for i in x["passenger_indices"])==[1,2,3]


def test_whole_party_price_is_not_multiplied_again():
    groups=[[offer("P",500,100,seats=3,scope="party_total",quoted=3)]]
    r=solve_quotes(groups,500,"cost",party_sizes=[3])
    assert r["status"]=="optimal" and r["metrics"]["cost"]==500
    assert r["estimated_prices"] is False
    assert r["verification_status"]=="provided_data_checked"
    assert r["bookable_confirmed"] is False


def test_whole_party_quote_cannot_be_split_into_invented_unit_prices():
    groups=[[offer("P",500,100,seats=3,scope="party_total",quoted=3)]]
    r=solve_quotes(groups,1000,"cost",party_sizes=[3],group_modes=["flexible"])
    assert r["status"]=="infeasible"


def test_shared_flight_capacity_is_not_counted_twice():
    groups=[[offer("groupA",100,100,flight="SHARED",seats=3)],
            [offer("groupB",100,100,flight="SHARED",seats=3)]]
    r=solve_quotes(groups,1000,"cost",party_sizes=[2,2])
    assert r["status"]=="infeasible"


def test_unknown_inventory_cannot_be_reused_across_independent_groups():
    groups=[[offer("groupA",100,100,flight="SHARED",seats=None)],
            [offer("groupB",100,100,flight="SHARED",seats=None)]]
    assert solve_quotes(groups,1000,"cost")["status"]=="infeasible"


def test_unknown_inventory_is_explicitly_provisional_for_one_group():
    r=solve_quotes([[offer("A",100,100,seats=None)]],200,"cost")
    assert r["status"]=="optimal"
    assert r["unknown_inventory"] is True
    assert r["verification_status"]=="needs_verification"
    assert r["bookable_confirmed"] is False
    assert solve_quotes([[offer("A",100,100,seats=None)]],200,"cost",require_inventory=True)["status"]=="infeasible"


def test_strict_inventory_rejects_unconfirmed_group_fare():
    r=solve_quotes([[offer("A",200,100,seats=3,scope="party_total",quoted=3,confirmed=False)]],1000,"cost",party_sizes=[3],require_inventory=True)
    assert r["status"]=="infeasible"


def test_strict_flexible_does_not_reuse_single_fare_record():
    r=solve_quotes([[offer("A",100,100,seats=3)]],1000,"cost",party_sizes=[2],group_modes=["flexible"],require_inventory=True)
    assert r["status"]=="infeasible"


def objective_value(combination,objective,sizes):
    extras=[o["duration_minutes"]-100 for o in combination]
    cost=sum(round(o["price"]*100)*size for o,size in zip(combination,sizes))
    person_time=sum(o["duration_minutes"]*size for o,size in zip(combination,sizes))
    return (max(extras),person_time,cost)if objective=="fairness"else(person_time,cost)if objective=="duration"else(cost,person_time)


@pytest.mark.parametrize("objective",["fairness","duration","cost"])
def test_objective_matches_exhaustive_two_group_search(objective):
    groups=[[offer(f"G{i}fast",500,100),offer(f"G{i}medium",300,140),offer(f"G{i}slow",100,160)]for i in range(2)]
    sizes=[1,1];budget=600
    combos=[c for c in product(*groups)if sum(o["price"]for o in c)<=budget]
    optimum=min(objective_value(c,objective,sizes)for c in combos)
    r=solve_quotes(groups,budget,objective,party_sizes=sizes,max_extra_minutes=60)
    assert r["status"]=="optimal"
    assert objective_value(r["choices"],objective,sizes)==optimum
    if objective=="fairness":assert [o["duration_minutes"]for o in r["choices"]]==[140,140]
    if objective=="duration":assert sum(o["duration_minutes"]for o in r["choices"])==260


def test_personal_time_limit_is_not_relaxed_to_meet_budget():
    groups=[[offer(f"G{i}fast",500,100),offer(f"G{i}slow",100,160)]for i in range(2)]
    r=solve_quotes(groups,600,"fairness",party_sizes=[1,1],max_extra_minutes=30)
    assert r["status"]=="infeasible"
    assert r["minimum_cost"]==1000 and r["budget_gap"]==400


@pytest.mark.parametrize("sizes",[[True],[0],[10],[1,1]])
def test_invalid_group_sizes_are_rejected(sizes):
    with pytest.raises(ValueError):solve_quotes([[offer("A",100,100)]],1000,party_sizes=sizes)


def test_stock_keys_distinguish_fares_but_share_operating_flight():
    a=offer("A",100,100,flight="CA1001")|{"operating_flight_number":"CA2001"}
    b=offer("B",110,100,flight="ZH1001")|{"operating_flight_number":"CA2001","inventory_pool":"B"}
    assert flight_key(a)==flight_key(b)
    assert stock_key(a)!=stock_key(b)
    assert seat_count(True)is None and seat_count("unknown")is None and seat_count("3")==3
