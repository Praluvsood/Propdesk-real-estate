from datetime import datetime

import pytest

from propdesk.extensions import db
from propdesk.kpi import conversion_rate, days_to_close
from propdesk.models import Enquiry, StageEvent
from propdesk.pipeline import advance, create_enquiry, mark_lost


def make_enquiry(code="LEAD-001", created_at=None):
    return create_enquiry(code=code, source="Website", created_at=created_at or datetime(2026, 1, 1))


def test_full_pipeline_writes_five_events_and_closes_won(app):
    with app.app_context():
        enquiry = make_enquiry()
        for stage in ("Visit", "Offer", "Agreement", "Closed"):
            advance(enquiry, stage, changed_at=datetime(2026, 1, 11, 12))
        assert enquiry.outcome == "Won"
        assert enquiry.closed_at == datetime(2026, 1, 11, 12)
        assert StageEvent.query.filter_by(enquiry_id=enquiry.id).count() == 5
        assert days_to_close([enquiry]) == 10.5


def test_skipping_and_going_back_are_rejected(app):
    with app.app_context():
        enquiry = make_enquiry()
        with pytest.raises(ValueError):
            advance(enquiry, "Offer")
        advance(enquiry, "Visit")
        with pytest.raises(ValueError):
            advance(enquiry, "Enquiry")


def test_lost_freezes_enquiry(app):
    with app.app_context():
        enquiry = make_enquiry()
        mark_lost(enquiry, closed_at=datetime(2026, 1, 2))
        assert enquiry.outcome == "Lost"
        assert enquiry.stage == "Enquiry"
        with pytest.raises(ValueError):
            advance(enquiry, "Visit")
        with pytest.raises(ValueError):
            mark_lost(enquiry)


def test_conversion_and_empty_denominator(app):
    with app.app_context():
        rows = [make_enquiry(f"LEAD-{i:03d}") for i in range(1, 5)]
        rows[0].outcome = "Won"
        db.session.commit()
        assert conversion_rate(rows) == 25.0
        assert conversion_rate([]) is None


def test_enquiry_pages_render_and_posts_require_csrf(client, app):
    with app.app_context():
        enquiry = make_enquiry()
        code = enquiry.code
    assert client.get("/enquiries").status_code == 200
    assert client.get("/enquiries/new").status_code == 200
    assert client.get(f"/enquiries/{code}").status_code == 200
    app.config["WTF_CSRF_ENABLED"] = True
    response = client.post("/enquiries/new", data={"source": "Website"})
    assert response.status_code == 400
