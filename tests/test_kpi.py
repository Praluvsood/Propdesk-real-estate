from datetime import date, datetime, timedelta
from types import SimpleNamespace as NS
from statistics import median

from propdesk.kpi import (conversion_rate, days_on_market, days_to_close_summary,
    gross_yield, gross_yield_by_locality, lead_source_performance, rent_per_sqft,
    sale_price_per_sqft, stage_funnel, vacancy)
from propdesk.seed import _transaction_rows


def test_price_per_sqft_hand_answers_and_seed_independent_recomputation():
    rows = [NS(transaction_type="sale", area_sqft=100, final_amount=1000, locality="A", property_type="House", deal_date=date(2026,1,1)),
            NS(transaction_type="sale", area_sqft=100, final_amount=3000, locality="A", property_type="House", deal_date=date(2026,1,2)),
            NS(transaction_type="rent", area_sqft=100, final_amount=100, locality="A", property_type="House", deal_date=date(2026,1,1))]
    assert sale_price_per_sqft(rows) == 20
    assert rent_per_sqft(rows) == 1
    seeded = [NS(**r) for r in _transaction_rows()]
    for name, typ, fn in (("sale", "sale", sale_price_per_sqft), ("rent", "rent", rent_per_sqft)):
        expected = median(r["final_amount"] / r["area_sqft"] for r in _transaction_rows() if r["transaction_type"] == typ)
        assert fn(seeded) == expected
    assert sale_price_per_sqft(rows, locality="missing") is None


def test_yield_skips_invalid_values_and_honours_property_filters():
    props = [NS(transaction_type="rent", property_type="House", locality="A", asking_rent=1000, market_value_estimate=100000),
             NS(transaction_type="rent", property_type="House", locality="A", asking_rent=1000, market_value_estimate=0),
             NS(transaction_type="rent", property_type="Apartment", locality="B", asking_rent=1000, market_value_estimate=50000)]
    # The unfiltered median is the median of 12% (House) and 24% (Apartment).
    assert gross_yield(props) == 18
    assert gross_yield_by_locality(props) == {"A": 12, "B": 24}
    assert gross_yield(props, property_type="House") == 12


def test_enquiry_metrics_filters_and_source_summary():
    prop = NS(locality="A", property_type="House", transaction_type="sale")
    rows = [NS(property=prop, created_at=datetime(2026,1,1), outcome="Won", closed_at=datetime(2026,1,3), source="Web", stage_events=[]),
            NS(property=prop, created_at=datetime(2026,1,2), outcome="Lost", closed_at=datetime(2026,1,3), source="Web", stage_events=[])]
    assert conversion_rate(rows, locality="A") == 50
    assert conversion_rate(rows, locality="B") is None
    assert days_to_close_summary(rows) == {"mean": 2, "median": 2}
    assert lead_source_performance(rows) == {"Web": {"total": 2, "won": 1, "conversion_rate": 50}}
    rows[0].stage_events = [NS(to_stage="Enquiry"), NS(to_stage="Visit")]
    assert stage_funnel(rows)["reached"] == {"Enquiry": 1, "Visit": 1, "Offer": 0, "Agreement": 0, "Closed": 0}


def test_days_on_market_hand_and_seed_comparison():
    rows = [NS(locality="A", property_type="House", transaction_type="sale", listed_on=date(2026,1,1), deal_date=date(2026,1,11))]
    assert days_on_market(rows)["overall"] == {"mean": 10, "median": 10}
    seeded = _transaction_rows()
    values = [(r["deal_date"] - r["listed_on"]).days for r in seeded]
    result = days_on_market([NS(**r) for r in seeded])
    assert result["overall"] == {"mean": sum(values)/len(values), "median": median(values)}


def test_vacancy_filtering():
    rows = [NS(transaction_type="rent", property_type="House", locality="A", status="Available"),
            NS(transaction_type="rent", property_type="House", locality="A", status="Let"),
            NS(transaction_type="rent", property_type="Apartment", locality="B", status="Withdrawn")]
    assert vacancy(rows, locality="A")["vacancy_rate"] == 50
    assert vacancy(rows, property_type="Apartment")["eligible"] == 0
