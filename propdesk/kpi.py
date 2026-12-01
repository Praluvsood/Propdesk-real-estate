"""Pure enquiry KPI calculations for Module 5."""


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
