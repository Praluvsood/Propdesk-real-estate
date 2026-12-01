"""Pure KPI calculations for PropDesk."""

from datetime import date


def collection_rate(charges, *, year, month, as_of):
    """Payments received against charges due in a month, as a percentage."""
    if isinstance(as_of, str):
        as_of = date.fromisoformat(as_of)
    rows = [charge for charge in charges if charge.due_date.year == year
            and charge.due_date.month == month and charge.due_date <= as_of]
    due = sum(charge.amount_due for charge in rows)
    if due <= 0:
        return None
    return sum(payment.amount for charge in rows for payment in charge.payments) / due * 100


def vacancy(properties):
    """Return vacancy and occupancy percentages and counts for eligible rentals."""
    eligible = [p for p in properties if p.transaction_type == "rent"
                and p.status in ("Available", "Under Offer", "Let")]
    if not eligible:
        return {"vacancy_rate": None, "occupancy": None, "vacant": 0,
                "let": 0, "eligible": 0}
    vacant = sum(p.status in ("Available", "Under Offer") for p in eligible)
    let = sum(p.status == "Let" for p in eligible)
    return {"vacancy_rate": vacant / len(eligible) * 100,
            "occupancy": let / len(eligible) * 100,
            "vacant": vacant, "let": let, "eligible": len(eligible)}


def conversion_rate(enquiries, *, start=None, end=None):
    """Won enquiries / enquiries created in optional inclusive datetime bounds, as percent."""
    rows = [row for row in enquiries if (start is None or row.created_at >= start)
            and (end is None or row.created_at <= end)]
    if not rows:
        return None
    return sum(row.outcome == "Won" for row in rows) / len(rows) * 100


def days_to_close(enquiries):
    """Mean elapsed days for valid Won enquiries, using exact elapsed seconds."""
    durations = [(row.closed_at - row.created_at).total_seconds() / 86400
                 for row in enquiries if row.outcome == "Won" and row.created_at is not None
                 and row.closed_at is not None and row.closed_at >= row.created_at]
    return sum(durations) / len(durations) if durations else None
