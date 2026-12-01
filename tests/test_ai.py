from datetime import date, datetime

import pytest

from propdesk.ai import (approve_description, build_description_prompt, discard_description,
                         generate_description, parse_search, validate_filters)
from propdesk.extensions import db
from propdesk.models import Property
from propdesk.seed import _property_and_requirement_rows


def test_spec_parser_examples():
    assert parse_search("2BHK flats under 25000 rent vacant this month") == {
        "transaction_type": "rent", "property_type": "Apartment", "bedrooms": 2,
        "max_amount": 25000, "vacant_this_month": True,
    }
    assert parse_search("3 bhk house for sale in Rose Enclave under 1.5 crore") == {
        "transaction_type": "sale", "property_type": "House", "bedrooms": 3,
        "locality": "Rose Enclave", "max_amount": 15000000,
    }


def test_filter_validation_drops_unknown_and_bad_values():
    assert validate_filters({"bedrooms": True, "locality": "Mars", "sql": "DROP TABLE"}) == {}


def test_search_seeded_vacancies_and_hostile_text_are_safe(app, client):
    with app.app_context():
        rows, _, _ = _property_and_requirement_rows()
        matches = [row for row in rows if row["transaction_type"] == "rent" and row["property_type"] == "Apartment"
                   and row["bedrooms"] == 2 and row["asking_rent"] <= 25000 and row["status"] == "Available"]
        db.session.add_all(Property(**row) for row in matches)
        db.session.commit()
        before = Property.query.count()
    response = client.post("/ai-assistant", data={"search_text": "2BHK flats under 25000 rent vacant this month"})
    assert response.status_code == 200
    assert response.data.count(b"Rent Apartment") >= 2
    assert b"Understood filters" in response.data
    hostile = client.post("/ai-assistant", data={"search_text": "'; DROP TABLE properties;--"})
    assert hostile.status_code == 200
    assert b"could not understand safe property filters" in hostile.data
    with app.app_context():
        assert Property.query.count() == before


def test_unknown_locality_message_and_no_api_key_page(app, client, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    response = client.post("/ai-assistant", data={"search_text": "2 bedroom flat in Atlantis"})
    assert response.status_code == 200
    assert b"locality is not in the demo list" in response.data
    assert client.get("/ai-assistant").status_code == 200


def _description_property():
    return Property(code="PROP-900", transaction_type="sale", property_type="Apartment", bedrooms=2,
                    bathrooms=1, area_sqft=800, locality="Rose Enclave", furnishing="Furnished",
                    status="Available", listed_on=date(2026, 1, 1),
                    available_from=date(2026, 1, 1), asking_price=5000000)


def test_description_template_prompt_and_approval_lifecycle(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    prop = _description_property()
    draft = generate_description(prop, "Balcony")
    assert draft.startswith("Template draft (no AI model used)")
    prop.description, prop.description_status = draft, "draft"
    assert "tenant" not in build_description_prompt(prop).lower()
    approved = datetime(2026, 12, 2, 12, 0)
    approve_description(prop, approved)
    assert prop.description_status == "approved"
    assert prop.description_approved_at == approved
    with pytest.raises(ValueError):
        approve_description(prop, approved)
    with pytest.raises(ValueError):
        discard_description(prop)


def test_discarded_description_cannot_be_approved():
    prop = _description_property()
    prop.description, prop.description_status = "Draft", "draft"
    discard_description(prop)
    assert prop.description is None and prop.description_status == "none"
    with pytest.raises(ValueError):
        approve_description(prop, datetime(2026, 12, 2))


def test_description_draft_is_not_public(app, client):
    prop = _description_property()
    prop.description, prop.description_status = "Secret draft", "draft"
    with app.app_context():
        db.session.add(prop)
        db.session.commit()
    response = client.get("/properties/PROP-900")
    assert response.status_code == 200
    assert b"Secret draft" not in response.data
