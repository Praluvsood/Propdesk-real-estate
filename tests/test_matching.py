from datetime import date
from types import SimpleNamespace

from propdesk.matching import match_requirement


def requirement(**changes):
    values = dict(status="Active", transaction_type="sale", property_type="Apartment", locality="Rose Enclave",
                  bedrooms_min=2, bedrooms_max=3, area_min=800, area_max=1000, budget_min=100, budget_max=200,
                  needed_by=date(2026, 12, 31))
    values.update(changes)
    return SimpleNamespace(**values)


def property_(code, **changes):
    values = dict(code=code, status="Available", transaction_type="sale", property_type="Apartment",
                  locality="Rose Enclave", bedrooms=2, area_sqft=900, asking_price=150, asking_rent=None,
                  available_from=date(2026, 12, 1))
    values.update(changes)
    return SimpleNamespace(**values)


def test_requirement_matches_exactly_two_and_reports_reasons():
    matched = match_requirement(requirement(), [property_("PROP-1"), property_("PROP-2", bedrooms=3),
        property_("PROP-3", locality="Other")])
    assert [prop.code for prop, _ in matched] == ["PROP-1", "PROP-2"]
    assert "Locality OK" in matched[0][1]
    assert "Budget OK" in matched[0][1]
    assert "2 bedrooms OK" in matched[0][1]


def test_requirement_matches_none_when_constrained_values_do_not_fit():
    assert match_requirement(requirement(locality="No such locality"), [property_("PROP-1")]) == []


def test_bounds_are_inclusive_and_null_bounds_unbounded():
    req = requirement(bedrooms_min=2, bedrooms_max=2, area_min=900, area_max=900, budget_min=150, budget_max=150)
    assert len(match_requirement(req, [property_("PROP-1")])) == 1
    broad = requirement(bedrooms_min=None, bedrooms_max=None, area_min=None, area_max=None,
                        budget_min=None, budget_max=None)
    assert len(match_requirement(broad, [property_("PROP-1", asking_price=1_000_000)])) == 1


def test_unavailable_and_late_properties_do_not_match():
    props = [property_("PROP-1", status="Under Offer"), property_("PROP-2", available_from=date(2027, 1, 1))]
    assert match_requirement(requirement(), props) == []


def test_withdrawn_requirement_never_matches():
    assert match_requirement(requirement(status="Withdrawn"), [property_("PROP-1")]) == []
