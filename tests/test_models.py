from datetime import date

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from propdesk.extensions import db
from propdesk.models import Lease, Payment, Property, RentCharge, Tenant


def _property(**overrides):
    values = dict(
        code="PROP-001", transaction_type="sale", property_type="Apartment",
        bedrooms=2, bathrooms=1, area_sqft=800, locality="Rose Enclave",
        furnishing="Unfurnished", asking_price=5_000_000, asking_rent=None,
        status="Available", listed_on=date(2026, 1, 1), available_from=date(2026, 1, 1),
    )
    values.update(overrides)
    return Property(**values)


def _commit_invalid(row):
    db.session.add(row)
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_all_tables_are_created_on_empty_database(app):
    expected = {
        "properties", "property_photos", "requirements", "enquiries", "stage_events",
        "tenants", "leases", "rent_charges", "payments", "transactions",
    }
    assert set(inspect(db.engine).get_table_names()) == expected


def test_duplicate_property_code_is_rejected(app):
    db.session.add_all([_property(), _property(code="PROP-001")])
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_sale_cannot_have_asking_rent(app):
    _commit_invalid(_property(asking_rent=20_000))


def test_rent_cannot_have_asking_price(app):
    _commit_invalid(_property(transaction_type="rent", asking_price=5_000_000, asking_rent=None))


def test_lease_rejects_nonexistent_property_id_in_database(app):
    tenant = Tenant(ref="TEN-001")
    db.session.add(tenant)
    db.session.commit()
    lease = Lease(
        code="LEASE-001", property_id=987654, tenant_id=tenant.id,
        monthly_rent=20_000, deposit=40_000, start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31), due_day=5, status="Active",
    )
    _commit_invalid(lease)


def test_payment_amount_zero_is_rejected(app):
    prop = _property(transaction_type="rent", asking_price=None, asking_rent=20_000)
    tenant = Tenant(ref="TEN-001")
    lease = Lease(
        code="LEASE-001", property=prop, tenant=tenant, monthly_rent=20_000,
        deposit=40_000, start_date=date(2026, 1, 1), end_date=date(2026, 12, 31),
        due_day=5, status="Active",
    )
    charge = RentCharge(lease=lease, due_date=date(2026, 2, 5), amount_due=20_000)
    db.session.add_all([prop, tenant, lease, charge])
    db.session.commit()
    _commit_invalid(Payment(charge=charge, amount=0, paid_on=date(2026, 2, 5)))
