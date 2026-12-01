from datetime import datetime

from propdesk.extensions import db
from propdesk.leadscore import FEATURES, FORBIDDEN_FEATURES, evaluate, score_enquiry
from propdesk.models import Enquiry


def test_feature_list_excludes_forbidden_names():
    assert not set(FEATURES).intersection(FORBIDDEN_FEATURES)
    assert set(FEATURES) == {"source", "budget_ratio", "first_response_hours", "transaction_type", "property_type"}


def test_fallback_triggers_when_labels_are_too_few(app):
    with app.app_context():
        e = Enquiry(code="LEAD-001", source="Referral", budget=10000, stage="Enquiry", outcome="Won", created_at=datetime(2026, 1, 1), first_response_hours=2)
        db.session.add(e)
        db.session.commit()
        result = evaluate([e])
        assert result["mode"] == "Rule-based fallback"
        assert "Machine-learning" not in result["mode"]


def test_probabilities_are_bounded_and_repeatable(app):
    with app.app_context():
        rows = []
        for i in range(4):
            row = Enquiry(code=f"LEAD-{i+1:03}", source="Referral" if i % 2 else "Website", budget=10000 + i * 100,
                          stage="Closed" if i % 2 else "Enquiry", outcome="Won" if i % 2 else "Lost",
                          created_at=datetime(2026, 1, i + 1), first_response_hours=i + 1)
            rows.append(row)
        db.session.add_all(rows)
        db.session.commit()
        first = evaluate(rows)
        assert all(0 <= item["probability"] <= 1 for item in first["scores"])
        assert score_enquiry(rows[0], rows) == score_enquiry(rows[0], rows)
