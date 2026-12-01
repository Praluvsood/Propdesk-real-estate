from datetime import date

from propdesk.extensions import db
from propdesk.models import Property, Requirement


def test_withdrawal_persists_and_excludes_requirement_from_matches(client, app):
    with app.app_context():
        prop = Property(code="PROP-001", transaction_type="sale", property_type="Apartment", bedrooms=2,
            bathrooms=1, area_sqft=900, locality="Rose Enclave", furnishing="Unfurnished", asking_price=100000,
            asking_rent=None, status="Available", listed_on=date(2026, 1, 1), available_from=date(2026, 1, 1))
        req = Requirement(code="REQ-001", transaction_type="sale", property_type="Apartment", locality="Rose Enclave",
            bedrooms_min=2, bedrooms_max=2, area_min=None, area_max=None, budget_min=None, budget_max=None,
            needed_by=None, created_on=date(2026, 1, 1))
        db.session.add_all([prop, req])
        db.session.commit()
    assert b"PROP-001" in client.get("/requirements/REQ-001").data
    assert client.post("/requirements/REQ-001/withdraw").status_code == 302
    with app.app_context():
        req = Requirement.query.filter_by(code="REQ-001").one()
        assert req.status == "Withdrawn"
        assert Requirement.query.filter_by(code="REQ-001").count() == 1
    assert b"PROP-001" not in client.get("/requirements/REQ-001").data
    property_page = client.get("/properties/PROP-001")
    assert b"REQ-001" not in property_page.data
    assert b"No active requirements match" in property_page.data


def test_requirement_form_validates_order_and_positive_budgets(client):
    data = {"transaction_type": "sale", "bedrooms_min": "3", "bedrooms_max": "2",
            "budget_min": "0", "budget_max": "10", "area_min": "", "area_max": ""}
    response = client.post("/requirements/new", data=data)
    assert response.status_code == 400
    assert b"Bedrooms minimum must not exceed maximum" in response.data
    assert b"Budget minimum must be positive" in response.data


def test_invalid_maximum_budget_is_rejected_without_creating_requirement(client, app):
    response = client.post("/requirements/new", data={
        "transaction_type": "sale", "budget_max": "0", "budget_min": "",
    })
    assert response.status_code == 400
    assert b"Budget maximum must be positive" in response.data
    with app.app_context():
        assert Requirement.query.count() == 0


def test_missing_optional_budget_bounds_are_allowed(client, app):
    response = client.post("/requirements/new", data={"transaction_type": "rent"})
    assert response.status_code == 302
    with app.app_context():
        req = Requirement.query.one()
        assert req.budget_min is None
        assert req.budget_max is None


def test_requirements_page_returns_200_with_seeded_requirements(client, app):
    from propdesk.seed import _property_and_requirement_rows

    _, _, seeded_rows = _property_and_requirement_rows()
    with app.app_context():
        db.session.add_all(Requirement(**row) for row in seeded_rows)
        db.session.commit()

    response = client.get("/requirements")
    assert response.status_code == 200
    assert b"REQ-001" in response.data
