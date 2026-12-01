"""Database models for PropDesk's synthetic real-estate demo."""

from .extensions import db


class Property(db.Model):
    __tablename__ = "properties"
    __table_args__ = (
        db.CheckConstraint("transaction_type IN ('sale', 'rent')", name="ck_properties_transaction_type"),
        db.CheckConstraint("property_type IN ('Apartment', 'Builder Floor', 'House')", name="ck_properties_property_type"),
        db.CheckConstraint("furnishing IN ('Unfurnished', 'Semi-furnished', 'Furnished')", name="ck_properties_furnishing"),
        db.CheckConstraint("bedrooms >= 1", name="ck_properties_bedrooms"),
        db.CheckConstraint("bathrooms >= 1", name="ck_properties_bathrooms"),
        db.CheckConstraint("area_sqft > 0", name="ck_properties_area_sqft"),
        db.CheckConstraint("age_years IS NULL OR age_years >= 0", name="ck_properties_age_years"),
        db.CheckConstraint("market_value_estimate IS NULL OR market_value_estimate > 0", name="ck_properties_market_value"),
        db.CheckConstraint("description_status IN ('none', 'draft', 'approved')", name="ck_properties_description_status"),
        db.CheckConstraint(
            "(transaction_type = 'sale' AND asking_price IS NOT NULL AND asking_rent IS NULL) OR "
            "(transaction_type = 'rent' AND asking_rent IS NOT NULL AND asking_price IS NULL)",
            name="ck_properties_asking_amount",
        ),
        db.CheckConstraint(
            "(transaction_type = 'sale' AND status IN ('Available', 'Under Offer', 'Sold', 'Withdrawn')) OR "
            "(transaction_type = 'rent' AND status IN ('Available', 'Under Offer', 'Let', 'Withdrawn'))",
            name="ck_properties_status_for_type",
        ),
        db.Index("ix_properties_locality_status_transaction_type", "locality", "status", "transaction_type"),
    )

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String, nullable=False, unique=True)
    transaction_type = db.Column(db.String, nullable=False)
    property_type = db.Column(db.String, nullable=False)
    bedrooms = db.Column(db.Integer, nullable=False)
    bathrooms = db.Column(db.Integer, nullable=False)
    area_sqft = db.Column(db.Integer, nullable=False)
    locality = db.Column(db.String, nullable=False)
    furnishing = db.Column(db.String, nullable=False)
    age_years = db.Column(db.Integer)
    asking_price = db.Column(db.Integer)
    asking_rent = db.Column(db.Integer)
    market_value_estimate = db.Column(db.Integer)
    status = db.Column(db.String, nullable=False)
    listed_on = db.Column(db.Date, nullable=False)
    available_from = db.Column(db.Date, nullable=False)
    description = db.Column(db.Text)
    description_status = db.Column(db.String, nullable=False, server_default="none")
    description_approved_at = db.Column(db.DateTime)

    photos = db.relationship("PropertyPhoto", back_populates="property", cascade="all, delete-orphan")
    enquiries = db.relationship("Enquiry", back_populates="property")
    leases = db.relationship("Lease", back_populates="property")


class PropertyPhoto(db.Model):
    __tablename__ = "property_photos"
    id = db.Column(db.Integer, primary_key=True)
    property_id = db.Column(db.Integer, db.ForeignKey("properties.id"), nullable=False)
    url = db.Column(db.String, nullable=False)
    sort_order = db.Column(db.Integer, nullable=False)
    property = db.relationship("Property", back_populates="photos")


class Requirement(db.Model):
    __tablename__ = "requirements"
    __table_args__ = (
        db.CheckConstraint("transaction_type IN ('sale', 'rent')", name="ck_requirements_transaction_type"),
        db.CheckConstraint("status IN ('Active', 'Withdrawn')", name="ck_requirements_status"),
        db.CheckConstraint("property_type IS NULL OR property_type IN ('Apartment', 'Builder Floor', 'House')", name="ck_requirements_property_type"),
        db.CheckConstraint("bedrooms_min IS NULL OR bedrooms_min >= 1", name="ck_requirements_bedrooms_min"),
        db.CheckConstraint("bedrooms_max IS NULL OR bedrooms_max >= 1", name="ck_requirements_bedrooms_max"),
        db.CheckConstraint("area_min IS NULL OR area_min > 0", name="ck_requirements_area_min"),
        db.CheckConstraint("area_max IS NULL OR area_max > 0", name="ck_requirements_area_max"),
        db.CheckConstraint("budget_min IS NULL OR budget_min > 0", name="ck_requirements_budget_min"),
        db.CheckConstraint("budget_max IS NULL OR budget_max > 0", name="ck_requirements_budget_max"),
    )
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String, nullable=False, unique=True)
    transaction_type = db.Column(db.String, nullable=False)
    property_type = db.Column(db.String)
    locality = db.Column(db.String)
    bedrooms_min = db.Column(db.Integer)
    bedrooms_max = db.Column(db.Integer)
    area_min = db.Column(db.Integer)
    area_max = db.Column(db.Integer)
    budget_min = db.Column(db.Integer)
    budget_max = db.Column(db.Integer)
    needed_by = db.Column(db.Date)
    created_on = db.Column(db.Date, nullable=False)
    status = db.Column(db.String, nullable=False, default="Active", server_default="Active")
    enquiries = db.relationship("Enquiry", back_populates="requirement")


class Enquiry(db.Model):
    __tablename__ = "enquiries"
    __table_args__ = (
        db.CheckConstraint("source IN ('Walk-in', 'Referral', 'Website', 'Social Media', 'Newspaper')", name="ck_enquiries_source"),
        db.CheckConstraint("stage IN ('Enquiry', 'Visit', 'Offer', 'Agreement', 'Closed')", name="ck_enquiries_stage"),
        db.CheckConstraint("outcome IN ('Open', 'Won', 'Lost')", name="ck_enquiries_outcome"),
    )
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String, nullable=False, unique=True)
    property_id = db.Column(db.Integer, db.ForeignKey("properties.id"))
    requirement_id = db.Column(db.Integer, db.ForeignKey("requirements.id"))
    source = db.Column(db.String, nullable=False)
    budget = db.Column(db.Integer)
    stage = db.Column(db.String, nullable=False)
    outcome = db.Column(db.String, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False)
    closed_at = db.Column(db.DateTime)
    first_response_hours = db.Column(db.Float)
    property = db.relationship("Property", back_populates="enquiries")
    requirement = db.relationship("Requirement", back_populates="enquiries")
    stage_events = db.relationship("StageEvent", back_populates="enquiry", cascade="all, delete-orphan")


class StageEvent(db.Model):
    __tablename__ = "stage_events"
    __table_args__ = (db.CheckConstraint("to_stage IN ('Enquiry', 'Visit', 'Offer', 'Agreement', 'Closed')", name="ck_stage_events_to_stage"),)
    id = db.Column(db.Integer, primary_key=True)
    enquiry_id = db.Column(db.Integer, db.ForeignKey("enquiries.id"), nullable=False)
    from_stage = db.Column(db.String)
    to_stage = db.Column(db.String, nullable=False)
    changed_at = db.Column(db.DateTime, nullable=False)
    enquiry = db.relationship("Enquiry", back_populates="stage_events")


class Tenant(db.Model):
    __tablename__ = "tenants"
    id = db.Column(db.Integer, primary_key=True)
    ref = db.Column(db.String, nullable=False, unique=True)
    leases = db.relationship("Lease", back_populates="tenant")


class Lease(db.Model):
    __tablename__ = "leases"
    __table_args__ = (
        db.CheckConstraint("monthly_rent > 0", name="ck_leases_monthly_rent"),
        db.CheckConstraint("deposit >= 0", name="ck_leases_deposit"),
        db.CheckConstraint("due_day BETWEEN 1 AND 28", name="ck_leases_due_day"),
        db.CheckConstraint("status IN ('Active', 'Expired')", name="ck_leases_status"),
    )
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String, nullable=False, unique=True)
    property_id = db.Column(db.Integer, db.ForeignKey("properties.id"), nullable=False)
    tenant_id = db.Column(db.Integer, db.ForeignKey("tenants.id"), nullable=False)
    monthly_rent = db.Column(db.Integer, nullable=False)
    deposit = db.Column(db.Integer, nullable=False)
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=False)
    due_day = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String, nullable=False)
    property = db.relationship("Property", back_populates="leases")
    tenant = db.relationship("Tenant", back_populates="leases")
    rent_charges = db.relationship("RentCharge", back_populates="lease", cascade="all, delete-orphan")


class RentCharge(db.Model):
    __tablename__ = "rent_charges"
    __table_args__ = (
        db.UniqueConstraint("lease_id", "due_date", name="uq_rent_charges_lease_due_date"),
        db.CheckConstraint("amount_due > 0", name="ck_rent_charges_amount_due"),
        db.Index("ix_rent_charges_due_date", "due_date"),
    )
    id = db.Column(db.Integer, primary_key=True)
    lease_id = db.Column(db.Integer, db.ForeignKey("leases.id"), nullable=False)
    due_date = db.Column(db.Date, nullable=False)
    amount_due = db.Column(db.Integer, nullable=False)
    lease = db.relationship("Lease", back_populates="rent_charges")
    payments = db.relationship("Payment", back_populates="charge", cascade="all, delete-orphan")


class Payment(db.Model):
    __tablename__ = "payments"
    __table_args__ = (db.CheckConstraint("amount > 0", name="ck_payments_amount"),)
    id = db.Column(db.Integer, primary_key=True)
    charge_id = db.Column(db.Integer, db.ForeignKey("rent_charges.id"), nullable=False)
    amount = db.Column(db.Integer, nullable=False)
    paid_on = db.Column(db.Date, nullable=False)
    charge = db.relationship("RentCharge", back_populates="payments")


class Transaction(db.Model):
    __tablename__ = "transactions"
    __table_args__ = (
        db.CheckConstraint("transaction_type IN ('sale', 'rent')", name="ck_transactions_transaction_type"),
        db.CheckConstraint("property_type IN ('Apartment', 'Builder Floor', 'House')", name="ck_transactions_property_type"),
        db.CheckConstraint("furnishing IN ('Unfurnished', 'Semi-furnished', 'Furnished')", name="ck_transactions_furnishing"),
        db.CheckConstraint("bedrooms >= 1", name="ck_transactions_bedrooms"),
        db.CheckConstraint("bathrooms >= 1", name="ck_transactions_bathrooms"),
        db.CheckConstraint("area_sqft > 0", name="ck_transactions_area_sqft"),
        db.CheckConstraint("age_years IS NULL OR age_years >= 0", name="ck_transactions_age_years"),
        db.CheckConstraint("final_amount > 0", name="ck_transactions_final_amount"),
        db.Index("ix_transactions_transaction_type_deal_date", "transaction_type", "deal_date"),
    )
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String, nullable=False, unique=True)
    transaction_type = db.Column(db.String, nullable=False)
    property_type = db.Column(db.String, nullable=False)
    locality = db.Column(db.String, nullable=False)
    bedrooms = db.Column(db.Integer, nullable=False)
    bathrooms = db.Column(db.Integer, nullable=False)
    area_sqft = db.Column(db.Integer, nullable=False)
    furnishing = db.Column(db.String, nullable=False)
    age_years = db.Column(db.Integer)
    final_amount = db.Column(db.Integer, nullable=False)
    listed_on = db.Column(db.Date, nullable=False)
    deal_date = db.Column(db.Date, nullable=False)
