"""Rental overview, lease management, and rent collection forms."""

from datetime import date, timedelta

from flask import Blueprint, flash, redirect, render_template, request, url_for

from ..config import get_as_of
from ..extensions import db
from ..kpi import collection_rate, vacancy
from ..models import Lease, Payment, Property, RentCharge, Tenant
from ..rentals import AGEING_BUCKETS, ageing_bucket, create_lease, days_overdue, is_overdue, outstanding, paid, record_payment

rentals_bp = Blueprint("rentals", __name__)


def _int(name, label, errors, *, minimum=0):
    raw = request.form.get(name, "").strip()
    try:
        value = int(raw)
    except (ValueError, TypeError):
        errors.append(f"{label} must be a whole number.")
        return None
    if value < minimum:
        errors.append(f"{label} must be at least {minimum}.")
        return None
    return value


@rentals_bp.get("/rent")
def overview():
    as_of = get_as_of()
    charges = RentCharge.query.all()
    month_charges = [c for c in charges if c.due_date.year == as_of.year and c.due_date.month == as_of.month]
    due = sum(c.amount_due for c in month_charges)
    received = sum(p.amount for c in month_charges for p in c.payments)
    overdue = [c for c in charges if is_overdue(c, as_of)]
    ageing = {bucket: 0 for bucket in AGEING_BUCKETS}
    for charge in overdue:
        ageing[ageing_bucket(days_overdue(charge, as_of))] += outstanding(charge)
    props = Property.query.all()
    rates = vacancy(props)
    ending = Lease.query.filter(Lease.status == "Active", Lease.end_date >= as_of,
                                Lease.end_date <= as_of + timedelta(days=60)).order_by(Lease.end_date).all()
    vacant = Property.query.filter_by(transaction_type="rent", status="Available").order_by(Property.code).all()
    return render_template("rentals/index.html", title="Rent overview", active="Rent",
                           due=due, received=received, outstanding=max(0, due-received),
                           rate=collection_rate(charges, year=as_of.year, month=as_of.month, as_of=as_of),
                           overdue_total=sum(outstanding(c) for c in overdue), ageing=ageing,
                           rates=rates, vacant=vacant, ending=ending)


@rentals_bp.get("/rent/leases")
def leases():
    rows = Lease.query.order_by(Lease.status, Lease.end_date, Lease.code).all()
    return render_template("rentals/leases.html", title="Leases", active="Rent", leases=rows)


@rentals_bp.get("/rent/leases/<code>")
def lease_detail(code):
    lease = Lease.query.filter_by(code=code).first_or_404()
    charges = sorted(lease.rent_charges, key=lambda c: c.due_date)
    return render_template("rentals/detail.html", title=lease.code, active="Rent", lease=lease,
                           charges=charges, paid=paid, outstanding=outstanding, as_of=get_as_of())


@rentals_bp.route("/rent/leases/new", methods=["GET", "POST"])
def new_lease():
    properties = Property.query.filter_by(transaction_type="rent", status="Available").order_by(Property.code).all()
    tenants = Tenant.query.order_by(Tenant.ref).all()
    if request.method == "POST":
        errors = []
        prop = Property.query.filter_by(code=request.form.get("property_code"), transaction_type="rent", status="Available").first()
        if not prop:
            errors.append("Choose an Available rental property.")
        selected_ref = request.form.get("tenant_ref", "").strip()
        create_new_tenant = request.form.get("new_tenant") == "1"
        if selected_ref and create_new_tenant:
            errors.append("Choose an existing tenant or enter a new reference, not both.")
        tenant_ref = selected_ref
        monthly_rent = _int("monthly_rent", "Monthly rent", errors, minimum=1)
        deposit = _int("deposit", "Deposit", errors)
        due_day = _int("due_day", "Due day", errors, minimum=1)
        if due_day is not None and due_day > 28:
            errors.append("Due day must be between 1 and 28.")
        try:
            start = date.fromisoformat(request.form.get("start_date", ""))
            end = date.fromisoformat(request.form.get("end_date", ""))
            if end < start:
                errors.append("Lease end date must be on or after its start date.")
        except ValueError:
            errors.append("Enter valid lease start and end dates.")
            start = end = None
        tenant = Tenant.query.filter_by(ref=tenant_ref).first() if selected_ref else None
        if selected_ref and tenant is None:
            errors.append("Choose a tenant from the existing tenant list.")
        if not tenant_ref and not create_new_tenant:
            errors.append("Choose an existing tenant or enter a new tenant reference.")
        if errors:
            return render_template("rentals/form.html", title="Create lease", active="Rent", errors=errors,
                                   properties=properties, tenants=tenants), 400
        if create_new_tenant:
            refs = [t.ref for t in Tenant.query.all()]
            numbers = [int(ref[4:]) for ref in refs if ref.startswith("TEN-") and ref[4:].isdigit()]
            tenant_ref = f"TEN-{max(numbers, default=0) + 1:03d}"
        lease = create_lease(prop, tenant or tenant_ref, monthly_rent, deposit, start, end, due_day)
        db.session.commit()
        flash(f"Lease {lease.code} was created and the property is now Let.", "success")
        return redirect(url_for("rentals.lease_detail", code=lease.code))
    return render_template("rentals/form.html", title="Create lease", active="Rent", errors=[], properties=properties, tenants=tenants)


@rentals_bp.route("/rent/charges/<int:charge_id>/payment", methods=["GET", "POST"])
def payment_form(charge_id):
    charge = RentCharge.query.get_or_404(charge_id)
    errors = []
    if request.method == "POST":
        amount = _int("amount", "Payment amount", errors, minimum=1)
        try:
            paid_on = date.fromisoformat(request.form.get("paid_on", ""))
        except ValueError:
            paid_on = None
            errors.append("Enter a valid payment date.")
        if paid_on and paid_on > get_as_of():
            errors.append("Payment date cannot be after the as-of date.")
        if errors:
            return render_template("rentals/payment.html", title="Record payment", active="Rent", charge=charge, errors=errors, as_of=get_as_of(), outstanding=outstanding), 400
        record_payment(charge, amount, paid_on)
        db.session.commit()
        flash("Payment recorded.", "success")
        return redirect(url_for("rentals.lease_detail", code=charge.lease.code))
    return render_template("rentals/payment.html", title="Record payment", active="Rent", charge=charge, errors=[], as_of=get_as_of(), outstanding=outstanding)
