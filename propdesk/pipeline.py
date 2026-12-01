"""Business rules for enquiry stages and outcomes."""
from datetime import datetime

from .extensions import db
from .models import Enquiry, StageEvent

STAGES = ("Enquiry", "Visit", "Offer", "Agreement", "Closed")


def create_enquiry(*, code, source, budget=None, property_id=None, requirement_id=None, created_at=None):
    """Create an open enquiry and its initial immutable stage event."""
    created_at = created_at or datetime.now()
    enquiry = Enquiry(code=code, source=source, budget=budget, property_id=property_id,
                      requirement_id=requirement_id, stage="Enquiry", outcome="Open",
                      created_at=created_at)
    db.session.add(enquiry)
    db.session.flush()
    db.session.add(StageEvent(enquiry_id=enquiry.id, from_stage=None, to_stage="Enquiry", changed_at=created_at))
    db.session.commit()
    return enquiry


def advance(enquiry, to_stage=None, *, changed_at=None):
    """Advance exactly one stage, or raise ValueError for an invalid transition."""
    if enquiry.outcome != "Open":
        raise ValueError("A closed enquiry cannot be advanced.")
    try:
        expected = STAGES[STAGES.index(enquiry.stage) + 1]
    except (ValueError, IndexError):
        raise ValueError("This enquiry cannot advance to another stage.") from None
    if to_stage is not None and to_stage != expected:
        raise ValueError(f"The next valid stage is {expected}.")
    changed_at = changed_at or datetime.now()
    previous = enquiry.stage
    enquiry.stage = expected
    if expected == "Closed":
        enquiry.outcome = "Won"
        enquiry.closed_at = changed_at
        if enquiry.property is not None and enquiry.property.transaction_type == "sale":
            enquiry.property.status = "Sold"
    db.session.add(StageEvent(enquiry_id=enquiry.id, from_stage=previous, to_stage=expected, changed_at=changed_at))
    db.session.commit()
    return enquiry


def mark_lost(enquiry, *, closed_at=None):
    """Mark an open enquiry lost while preserving its current stage."""
    if enquiry.outcome != "Open":
        raise ValueError("Only an open enquiry can be marked lost.")
    enquiry.outcome = "Lost"
    enquiry.closed_at = closed_at or datetime.now()
    db.session.commit()
    return enquiry
