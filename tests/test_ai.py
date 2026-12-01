from propdesk.ai import parse_search, validate_filters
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
