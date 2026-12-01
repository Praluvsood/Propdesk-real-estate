from datetime import date

from propdesk.extensions import db
from propdesk.kpi import collection_rate, vacancy
from propdesk.models import Lease, Payment, Property, RentCharge, Tenant
from propdesk.rentals import (ageing_bucket, create_lease, days_overdue,
                              is_overdue, outstanding, paid, record_payment)


def _property(code, status):
    return Property(code=code, transaction_type="rent", property_type="Apartment",
                    bedrooms=2, bathrooms=1, area_sqft=800, locality="Rose Enclave",
                    furnishing="Unfurnished", asking_rent=20000, status=status,
                    listed_on=date(2026, 1, 1), available_from=date(2026, 1, 1))


def test_partial_and_overpayment_outstanding(app):
    with app.app_context():
        prop = _property("PROP-001", "Let")
        tenant = Tenant(ref="TEN-001")
        lease = Lease(code="LEASE-001", property=prop, tenant=tenant, monthly_rent=10000,
                      deposit=0, start_date=date(2026, 1, 1), end_date=date(2026, 12, 31),
                      due_day=1, status="Active")
        charge = RentCharge(lease=lease, due_date=date(2026, 11, 1), amount_due=10000)
        db.session.add(charge)
        db.session.flush()
        record_payment(charge, 3000, date(2026, 11, 2), date(2026, 12, 1))
        assert paid(charge) == 3000
        assert outstanding(charge) == 7000
        record_payment(charge, 9000, date(2026, 11, 3), date(2026, 12, 1))
        assert outstanding(charge) == 0


def test_future_charge_is_not_overdue(app):
    with app.app_context():
        prop = _property("PROP-001", "Let")
        tenant = Tenant(ref="TEN-001")
        lease = Lease(code="LEASE-001", property=prop, tenant=tenant, monthly_rent=10000,
                      deposit=0, start_date=date(2026, 1, 1), end_date=date(2026, 12, 31),
                      due_day=1, status="Active")
        charge = RentCharge(lease=lease, due_date=date(2026, 12, 2), amount_due=10000)
        db.session.add(charge)
        db.session.flush()
        assert not is_overdue(charge, date(2026, 12, 1))
        assert days_overdue(charge, date(2026, 12, 1)) == 0


def test_ageing_boundaries():
    assert [ageing_bucket(n) for n in (1, 30, 31, 60, 61, 90, 91)] == [
        "1-30", "1-30", "31-60", "31-60", "61-90", "61-90", "90+"]


def test_collection_rate_zero_due_is_none():
    assert collection_rate([], year=2026, month=12, as_of=date(2026, 12, 1)) is None


def test_vacancy_excludes_withdrawn(app):
    with app.app_context():
        rows = [_property("PROP-001", "Let"), _property("PROP-002", "Available"),
                _property("PROP-003", "Withdrawn")]
        assert vacancy(rows)["vacancy_rate"] == 50.0


def test_lease_creation_sets_let_and_generates_monthly_charges(app):
    with app.app_context():
        prop = _property("PROP-001", "Available")
        tenant = Tenant(ref="TEN-001")
        db.session.add_all([prop, tenant])
        db.session.flush()
        lease = create_lease(prop, tenant, 20000, 40000, date(2026, 1, 15),
                             date(2026, 3, 4), 5)
        assert prop.status == "Let"
        assert [charge.due_date for charge in lease.rent_charges] == [
            date(2026, 1, 5), date(2026, 2, 5), date(2026, 3, 5)]
