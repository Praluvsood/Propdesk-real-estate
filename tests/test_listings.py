from datetime import date

import pytest

from propdesk.extensions import db
from propdesk.models import Property


def make_property(code, **overrides):
    values = dict(code=code, transaction_type="sale", property_type="Apartment", bedrooms=2,
                  bathrooms=1, area_sqft=800, locality="Rose Enclave", furnishing="Unfurnished",
                  asking_price=8000000, asking_rent=None, status="Available",
                  listed_on=date(2026, 1, 1), available_from=date(2026, 1, 1))
    values.update(overrides)
    return Property(**values)


def test_property_filters_use_database(client, app):
    with app.app_context():
        db.session.add_all([make_property("PROP-001"), make_property("PROP-002", locality="Lotus Gardens"),
                            make_property("PROP-003", transaction_type="rent", asking_price=None,
                                          asking_rent=20000, area_sqft=900, status="Let")])
        db.session.commit()
    response = client.get("/properties?locality=Rose+Enclave&transaction_type=sale&property_type=Apartment&bedrooms=2&area_min=700&area_max=900&max_amount=9000000&status=Available")
    assert response.status_code == 200
    assert b"PROP-001" in response.data and b"PROP-002" not in response.data and b"PROP-003" not in response.data


@pytest.mark.parametrize("changes, message", [
    ({"area_sqft": "0"}, "Area must be greater than 0."),
    ({"asking_price": "0"}, "Price must be greater than 0."),
    ({"locality": ""}, "Locality is required."),
    ({"asking_rent": "123"}, "only the price field matching"),
])
def test_add_validation(client, changes, message):
    values = dict(transaction_type="sale", property_type="Apartment", locality="Rose Enclave", bedrooms="2",
                  bathrooms="1", area_sqft="800", asking_price="8000000", asking_rent="", status="Available",
                  furnishing="Unfurnished")
    values.update(changes)
    response = client.post("/properties/new", data=values)
    assert response.status_code == 400
    assert message.encode() in response.data


def test_withdraw_and_status_rules(client, app):
    with app.app_context():
        db.session.add(make_property("PROP-010"))
        db.session.commit()
    response = client.post("/properties/PROP-010/status", data={"status": "Let"})
    assert response.status_code == 302
    with app.app_context():
        assert db.session.query(Property).filter_by(code="PROP-010").one().status == "Available"
    client.post("/properties/PROP-010/withdraw")
    with app.app_context():
        assert db.session.query(Property).filter_by(code="PROP-010").one().status == "Withdrawn"


def test_placeholder_is_generated_svg(client):
    response = client.get("/placeholder/PROP-123/1.svg")
    assert response.status_code == 200
    assert response.mimetype == "image/svg+xml"
    assert b"PROP-123" in response.data


def test_post_without_csrf_is_rejected(client, app):
    app.config["WTF_CSRF_ENABLED"] = True
    response = client.post("/properties/new", data={})
    assert response.status_code == 400
