"""Pure KPI calculations for PropDesk.

Filter conventions: transaction metrics use transaction fields and deal_date;
yield uses property locality/type; enquiry metrics use linked property locality,
type and transaction type plus created_at; rent metrics use the charge's linked
property and due_date; vacancy uses property locality/type. Irrelevant filters
are ignored as requested.
"""
from collections import Counter, defaultdict
from datetime import date, datetime
from math import isfinite
from statistics import mean, median

from .rentals import AGEING_BUCKETS, ageing_bucket, outstanding


def _date_bound(value, upper=False):
    if value is None:
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value) if "T" in value or " " in value else date.fromisoformat(value)
    if isinstance(value, date) and not isinstance(value, datetime) and upper:
        return datetime.combine(value, datetime.max.time())
    return value


def _in_range(value, start=None, end=None):
    if value is None:
        return False
    start, end = _date_bound(start), _date_bound(end, True)
    candidate = value
    if isinstance(candidate, date) and not isinstance(candidate, datetime):
        candidate = datetime.combine(candidate, datetime.min.time())
    return (start is None or candidate >= start) and (end is None or candidate <= end)


def _matches(row, *, locality=None, property_type=None, transaction_type=None,
             start=None, end=None, date_value=None, linked=False):
    prop = getattr(row, "property", None) if linked else None
    loc = getattr(prop, "locality", None) if prop else getattr(row, "locality", None)
    typ = getattr(prop, "property_type", None) if prop else getattr(row, "property_type", None)
    txn = getattr(prop, "transaction_type", None) if prop else getattr(row, "transaction_type", None)
    if locality is not None and loc != locality: return False
    if property_type is not None and typ != property_type: return False
    if transaction_type is not None and txn != transaction_type: return False
    if start is not None or end is not None:
        value = date_value(row) if date_value else None
        if not _in_range(value, start, end): return False
    return True


def _valid_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value) and value > 0


def _median_ratio(transactions, txn_type, *, locality=None, property_type=None,
                  transaction_type=None, start=None, end=None):
    vals = []
    for row in transactions:
        if txn_type and row.transaction_type != txn_type: continue
        if not _matches(row, locality=locality, property_type=property_type,
                        transaction_type=transaction_type, start=start, end=end,
                        date_value=lambda r: r.deal_date): continue
        if not _valid_number(row.area_sqft) or not _valid_number(row.final_amount): continue
        vals.append(row.final_amount / row.area_sqft)
    return median(vals) if vals else None


def sale_price_per_sqft(transactions, *, locality=None, property_type=None, transaction_type=None, start=None, end=None):
    return _median_ratio(transactions, "sale", locality=locality, property_type=property_type, transaction_type=transaction_type, start=start, end=end)


def rent_per_sqft(transactions, *, locality=None, property_type=None, transaction_type=None, start=None, end=None):
    return _median_ratio(transactions, "rent", locality=locality, property_type=property_type, transaction_type=transaction_type, start=start, end=end)


def gross_yield(properties, *, locality=None, property_type=None, transaction_type=None, start=None, end=None):
    """Median annual gross yield percent across eligible rent properties."""
    vals = []
    for p in properties:
        if not _matches(p, locality=locality, property_type=property_type,
                        transaction_type=transaction_type): continue
        rent, value = getattr(p, "asking_rent", None), getattr(p, "market_value_estimate", None)
        if _valid_number(rent) and _valid_number(value): vals.append(rent * 12 / value * 100)
    return median(vals) if vals else None


def gross_yield_by_locality(properties, *, locality=None, property_type=None, transaction_type=None, start=None, end=None):
    groups = defaultdict(list)
    for p in properties:
        if not _matches(p, locality=locality, property_type=property_type, transaction_type=transaction_type): continue
        rent, value = getattr(p, "asking_rent", None), getattr(p, "market_value_estimate", None)
        if _valid_number(rent) and _valid_number(value): groups[p.locality].append(rent * 12 / value * 100)
    return {name: median(values) for name, values in groups.items()}


def conversion_rate(enquiries, *, start=None, end=None, locality=None, property_type=None, transaction_type=None):
    rows = [e for e in enquiries if _matches(e, locality=locality, property_type=property_type,
        transaction_type=transaction_type, start=start, end=end, date_value=lambda r: r.created_at, linked=True)]
    return sum(e.outcome == "Won" for e in rows) / len(rows) * 100 if rows else None


def days_to_close_summary(enquiries, *, start=None, end=None, locality=None, property_type=None, transaction_type=None):
    vals = []
    for e in enquiries:
        if e.outcome != "Won" or e.created_at is None or e.closed_at is None or e.closed_at < e.created_at: continue
        if _matches(e, locality=locality, property_type=property_type, transaction_type=transaction_type,
                    start=start, end=end, date_value=lambda r: r.created_at, linked=True):
            vals.append((e.closed_at - e.created_at).total_seconds() / 86400)
    return {"mean": mean(vals), "median": median(vals)} if vals else {"mean": None, "median": None}


def days_to_close(enquiries, *, start=None, end=None, locality=None, property_type=None, transaction_type=None):
    """Mean days for compatibility with the original page; use summary for both statistics."""
    return days_to_close_summary(enquiries, start=start, end=end, locality=locality,
                                 property_type=property_type, transaction_type=transaction_type)["mean"]


def days_on_market(transactions, *, locality=None, property_type=None, transaction_type=None, start=None, end=None):
    vals, groups = [], defaultdict(list)
    for row in transactions:
        if not _matches(row, locality=locality, property_type=property_type, transaction_type=transaction_type,
                        start=start, end=end, date_value=lambda r: r.deal_date): continue
        if row.listed_on is None or row.deal_date is None or row.deal_date < row.listed_on: continue
        n = (row.deal_date - row.listed_on).days
        vals.append(n); groups[row.locality].append(n)
    return {"overall": _mean_median(vals), "by_locality": {k: _mean_median(v) for k, v in groups.items()}}


def _mean_median(values):
    return {"mean": mean(values), "median": median(values)} if values else {"mean": None, "median": None}


STAGES = ("Enquiry", "Visit", "Offer", "Agreement", "Closed")
def stage_funnel(enquiries, *, start=None, end=None, locality=None, property_type=None, transaction_type=None):
    rows = [e for e in enquiries if _matches(e, locality=locality, property_type=property_type,
        transaction_type=transaction_type, start=start, end=end, date_value=lambda r:r.created_at, linked=True)]
    reached = Counter(stage for e in rows for stage in {ev.to_stage for ev in e.stage_events})
    reached = {s: reached.get(s, 0) for s in STAGES}
    step = {STAGES[i]: (reached[STAGES[i+1]] / reached[STAGES[i]] if reached[STAGES[i]] else None)
            for i in range(len(STAGES)-1)}
    return {"reached": reached, "step_conversion": step}


def lead_source_performance(enquiries, *, start=None, end=None, locality=None, property_type=None, transaction_type=None):
    rows = [e for e in enquiries if _matches(e, locality=locality, property_type=property_type,
        transaction_type=transaction_type, start=start, end=end, date_value=lambda r:r.created_at, linked=True)]
    result = {}
    for source in sorted({e.source for e in rows}):
        source_rows = [e for e in rows if e.source == source]
        won = sum(e.outcome == "Won" for e in source_rows)
        result[source] = {"total": len(source_rows), "won": won, "conversion_rate": won / len(source_rows) * 100}
    return result


def _charge_matches(c, *, locality=None, property_type=None, transaction_type=None, start=None, end=None):
    return _matches(c.lease.property, locality=locality, property_type=property_type,
        transaction_type=transaction_type, start=start, end=end, date_value=lambda _:c.due_date)


def collection_rate(charges, *, year, month, as_of, locality=None, property_type=None, transaction_type=None, start=None, end=None):
    if isinstance(as_of, str): as_of = date.fromisoformat(as_of)
    rows = [c for c in charges if c.due_date.year == year and c.due_date.month == month and c.due_date <= as_of
            and _charge_matches(c, locality=locality, property_type=property_type, transaction_type=transaction_type, start=start, end=end)]
    due = sum(c.amount_due for c in rows)
    if due <= 0: return None
    return sum(p.amount for c in rows for p in c.payments if p.paid_on <= as_of) / due * 100


def overdue_total(charges, *, as_of, locality=None, property_type=None, transaction_type=None, start=None, end=None):
    if isinstance(as_of, str): as_of = date.fromisoformat(as_of)
    return sum(outstanding(c) for c in charges if c.due_date < as_of and outstanding(c) > 0 and
        _charge_matches(c, locality=locality, property_type=property_type, transaction_type=transaction_type, start=start, end=end))


def overdue_ageing(charges, *, as_of, locality=None, property_type=None, transaction_type=None, start=None, end=None):
    if isinstance(as_of, str): as_of = date.fromisoformat(as_of)
    totals = {b: 0 for b in AGEING_BUCKETS}
    for c in charges:
        if c.due_date >= as_of or outstanding(c) <= 0 or not _charge_matches(c, locality=locality, property_type=property_type,
            transaction_type=transaction_type, start=start, end=end): continue
        bucket = ageing_bucket((as_of-c.due_date).days)
        if bucket: totals[bucket] += outstanding(c)
    return totals


def vacancy(properties, *, locality=None, property_type=None, transaction_type=None, start=None, end=None):
    eligible = [p for p in properties if p.transaction_type == "rent" and p.status in ("Available", "Under Offer", "Let")
        and _matches(p, locality=locality, property_type=property_type, transaction_type=transaction_type)]
    if not eligible: return {"vacancy_rate": None, "occupancy": None, "vacant": 0, "let": 0, "eligible": 0}
    vacant = sum(p.status in ("Available", "Under Offer") for p in eligible); let = sum(p.status == "Let" for p in eligible)
    return {"vacancy_rate": vacant/len(eligible)*100, "occupancy": let/len(eligible)*100,
            "vacant": vacant, "let": let, "eligible": len(eligible)}


def dashboard_overview(properties, enquiries, charges, *, as_of, locality=None, property_type=None,
                       start=None, end=None):
    """Dashboard counts and rent totals; all filtering follows page KPI conventions."""
    if isinstance(as_of, str): as_of = date.fromisoformat(as_of)
    props = [p for p in properties if _matches(p, locality=locality, property_type=property_type)]
    active = [p for p in props if p.status in ("Available", "Under Offer")]
    enquiry_rows = [e for e in enquiries if _matches(e, locality=locality, property_type=property_type,
        start=start, end=end, date_value=lambda r:r.created_at, linked=True)]
    month_due = sum(c.amount_due for c in charges if c.due_date.year == as_of.year and c.due_date.month == as_of.month
        and _charge_matches(c, locality=locality, property_type=property_type))
    return {"active_listings": len(active),
            "sale_listings": sum(p.transaction_type == "sale" for p in active),
            "rent_listings": sum(p.transaction_type == "rent" for p in active),
            "total_enquiries": len(enquiry_rows),
            "won_deals": sum(e.outcome == "Won" for e in enquiry_rows),
            "rent_due_month": month_due,
            "overdue_total": overdue_total(charges, as_of=as_of, locality=locality, property_type=property_type)}
