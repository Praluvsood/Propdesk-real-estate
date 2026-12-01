"""Rental business rules: charges, payments, ageing, and lease creation."""

from datetime import date

from .config import get_as_of
from .extensions import db
from .models import Lease, Payment, Property, RentCharge, Tenant


AGEING_BUCKETS = ("1-30", "31-60", "61-90", "90+")


def paid(charge):
    return sum(payment.amount for payment in charge.payments)


def outstanding(charge):
    return max(0, charge.amount_due - paid(charge))


def is_overdue(charge, as_of=None):
    as_of = as_of or get_as_of()
    return charge.due_date < as_of and outstanding(charge) > 0


def overdue(charge, as_of=None):
    return is_overdue(charge, as_of)


def days_overdue(charge, as_of=None):
    as_of = as_of or get_as_of()
    if not is_overdue(charge, as_of):
        return 0
    return (as_of - charge.due_date).days


def ageing_bucket(days):
    if days < 1:
        return None
    if days <= 30:
        return "1-30"
    if days <= 60:
        return "31-60"
    if days <= 90:
        return "61-90"
    return "90+"


def ageing(charges, as_of=None):
    """Outstanding totals by ageing bucket for overdue charges."""
    totals = {bucket: 0 for bucket in AGEING_BUCKETS}
    for charge in charges:
        if is_overdue(charge, as_of):
            totals[ageing_bucket(days_overdue(charge, as_of))] += outstanding(charge)
    return totals


def create_lease(property, tenant, monthly_rent, deposit, start_date, end_date,
                 due_day, *, code=None):
    """Create an Active lease and one charge for each calendar month in its term."""
    if property.transaction_type != "rent" or property.status != "Available":
        raise ValueError("Choose a rent property with Available status.")
    if not (1 <= due_day <= 28):
        raise ValueError("Due day must be between 1 and 28.")
    if monthly_rent <= 0 or deposit < 0:
        raise ValueError("Monthly rent must be positive and deposit cannot be negative.")
    if start_date > end_date:
        raise ValueError("Lease end date must be on or after its start date.")
    if isinstance(tenant, str):
        tenant_ref = tenant.strip()
        existing = Tenant.query.filter_by(ref=tenant_ref).first()
        if existing:
            tenant = existing
        elif tenant_ref:
            tenant = Tenant(ref=tenant_ref)
            db.session.add(tenant)
        else:
            raise ValueError("Choose or provide a tenant reference.")
    if code is None:
        next_id = (db.session.query(db.func.max(Lease.id)).scalar() or 0) + 1
        code = f"LEASE-{next_id:03d}"
    lease = Lease(code=code, property=property, tenant=tenant,
                  monthly_rent=monthly_rent, deposit=deposit,
                  start_date=start_date, end_date=end_date, due_day=due_day,
                  status="Active")
    db.session.add(lease)
    current = date(start_date.year, start_date.month, 1)
    last = date(end_date.year, end_date.month, 1)
    while current <= last:
        lease.rent_charges.append(RentCharge(
            due_date=date(current.year, current.month, due_day), amount_due=monthly_rent))
        current = date(current.year + (current.month == 12), current.month % 12 + 1, 1)
    property.status = "Let"
    return lease


def record_payment(charge, amount, paid_on, as_of=None):
    as_of = as_of or get_as_of()
    if amount <= 0:
        raise ValueError("Payment amount must be greater than zero.")
    if paid_on > as_of:
        raise ValueError("Payment date cannot be after the as-of date.")
    payment = Payment(charge=charge, amount=amount, paid_on=paid_on)
    db.session.add(payment)
    return payment
