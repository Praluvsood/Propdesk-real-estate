"""Property listings, maintenance forms, and local photo placeholders."""
import re
from datetime import date
from html import escape

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for, Response
from sqlalchemy import or_

from ..extensions import db
from ..matching import match_property
from ..models import Property, PropertyPhoto, Requirement

listings_bp = Blueprint("listings", __name__)
SALE_STATUSES = ("Available", "Under Offer", "Sold", "Withdrawn")
RENT_STATUSES = ("Available", "Under Offer", "Let", "Withdrawn")
PROPERTY_TYPES = ("Apartment", "Builder Floor", "House")
FURNISHING = ("Unfurnished", "Semi-furnished", "Furnished")


def _int_field(name, label, errors, *, required=False, minimum=None):
    raw = request.form.get(name, "").strip()
    if not raw:
        if required:
            errors.append(f"{label} is required.")
        return None
    try:
        value = int(raw)
    except ValueError:
        errors.append(f"{label} must be a whole number.")
        return None
    if minimum is not None and value < minimum:
        errors.append(f"{label} must be greater than 0." if minimum == 1 else f"{label} must be at least {minimum}.")
        return None
    return value


def _form_values(errors):
    kind = request.form.get("transaction_type", "sale")
    if kind not in ("sale", "rent"):
        errors.append("Choose sale or rent.")
        kind = "sale"
    prop_type = request.form.get("property_type", "")
    if prop_type not in PROPERTY_TYPES:
        errors.append("Choose a valid property type.")
    locality = request.form.get("locality", "").strip()
    if not locality:
        errors.append("Locality is required.")
    area = _int_field("area_sqft", "Area", errors, required=True, minimum=1)
    bedrooms = _int_field("bedrooms", "Bedrooms", errors, required=True, minimum=1)
    bathrooms = _int_field("bathrooms", "Bathrooms", errors, required=True, minimum=1)
    amount_name = "asking_price" if kind == "sale" else "asking_rent"
    other_name = "asking_rent" if kind == "sale" else "asking_price"
    amount = _int_field(amount_name, "Price" if kind == "sale" else "Rent", errors, required=True, minimum=1)
    if request.form.get(other_name, "").strip():
        errors.append("Enter only the price field matching the transaction type.")
    status = request.form.get("status", "Available")
    if status not in (SALE_STATUSES if kind == "sale" else RENT_STATUSES):
        errors.append(f"Choose a status allowed for {kind} properties.")
    furnishing = request.form.get("furnishing", "Unfurnished")
    if furnishing not in FURNISHING:
        errors.append("Choose a valid furnishing value.")
    age = _int_field("age_years", "Age", errors, minimum=0)
    try:
        today = date.fromisoformat(request.form.get("listed_on") or "2026-12-01")
    except ValueError:
        errors.append("Listed on must be a valid date.")
        today = date(2026, 12, 1)
    try:
        available = date.fromisoformat(request.form.get("available_from") or today.isoformat())
    except ValueError:
        errors.append("Available from must be a valid date.")
        available = today
    return dict(transaction_type=kind, property_type=prop_type, bedrooms=bedrooms,
                bathrooms=bathrooms, area_sqft=area, locality=locality, furnishing=furnishing,
                age_years=age, asking_price=amount if kind == "sale" else None,
                asking_rent=amount if kind == "rent" else None, status=status,
                listed_on=today, available_from=available,
                description=request.form.get("description", "").strip() or None)


@listings_bp.get("/properties")
def index():
    query = Property.query
    filters = {}
    for key, column in (("locality", Property.locality), ("transaction_type", Property.transaction_type),
                        ("property_type", Property.property_type), ("status", Property.status)):
        value = request.args.get(key, "").strip()
        if value:
            query = query.filter(column == value)
            filters[key] = value
    for key in ("bedrooms", "area_min", "area_max", "max_amount"):
        raw = request.args.get(key, "").strip()
        if raw:
            try:
                value = int(raw)
                filters[key] = value
                if key == "bedrooms": query = query.filter(Property.bedrooms == value)
                elif key == "area_min": query = query.filter(Property.area_sqft >= value)
                elif key == "area_max": query = query.filter(Property.area_sqft <= value)
                else:
                    query = query.filter(or_(Property.asking_price <= value, Property.asking_rent <= value))
            except ValueError:
                flash(f"{key.replace('_', ' ').title()} must be a whole number.", "warning")
    page = request.args.get("page", 1, type=int)
    pagination = query.order_by(Property.code).paginate(page=max(page or 1, 1), per_page=20, error_out=False)
    return render_template("properties/index.html", title="Properties", active="Properties",
                           pagination=pagination, properties=pagination.items, filters=filters)


@listings_bp.get("/properties/<code>")
def detail(code):
    prop = Property.query.filter_by(code=code).first_or_404()
    requirement_matches = match_property(prop, Requirement.query.filter_by(status="Active").order_by(Requirement.code).all())
    return render_template("properties/detail.html", title=code, active="Properties", prop=prop,
                           requirement_matches=requirement_matches)


@listings_bp.route("/properties/new", methods=["GET", "POST"])
def new():
    if request.method == "POST":
        errors = []
        values = _form_values(errors)
        if errors:
            return render_template("properties/form.html", title="Add property", active="Properties", errors=errors, prop=None), 400
        next_id = (db.session.query(db.func.max(Property.id)).scalar() or 0) + 1
        prop = Property(code=f"PROP-{next_id:03d}", **values)
        db.session.add(prop)
        db.session.commit()
        flash(f"{prop.code} was added.", "success")
        return redirect(url_for("listings.edit", code=prop.code))
    return render_template("properties/form.html", title="Add property", active="Properties", errors=[], prop=None)


@listings_bp.route("/properties/<code>/edit", methods=["GET", "POST"])
def edit(code):
    prop = Property.query.filter_by(code=code).first_or_404()
    requirement_matches = match_property(prop, Requirement.query.filter_by(status="Active").order_by(Requirement.code).all())
    if request.method == "POST":
        errors = []
        values = _form_values(errors)
        if errors:
            return render_template("properties/form.html", title=f"Edit {code}", active="Properties", errors=errors, prop=prop, requirement_matches=requirement_matches), 400
        for key, value in values.items(): setattr(prop, key, value)
        db.session.commit()
        flash(f"{code} was updated.", "success")
        return redirect(url_for("listings.edit", code=code))
    return render_template("properties/form.html", title=f"Edit {code}", active="Properties", errors=[], prop=prop, requirement_matches=requirement_matches)


@listings_bp.post("/properties/<code>/status")
def change_status(code):
    prop = Property.query.filter_by(code=code).first_or_404()
    status = request.form.get("status", "")
    allowed = RENT_STATUSES if prop.transaction_type == "rent" else SALE_STATUSES
    if status not in allowed:
        flash("That status is not allowed for this transaction type.", "danger")
    else:
        prop.status = status
        db.session.commit()
        flash(f"{code} status changed to {status}.", "success")
    return redirect(url_for("listings.edit", code=code))


@listings_bp.post("/properties/<code>/withdraw")
def withdraw(code):
    prop = Property.query.filter_by(code=code).first_or_404()
    prop.status = "Withdrawn"
    db.session.commit()
    flash(f"{code} was withdrawn. The record remains in PropDesk.", "success")
    return redirect(url_for("listings.index"))


@listings_bp.post("/properties/<code>/photos")
def add_photo(code):
    prop = Property.query.filter_by(code=code).first_or_404()
    url = request.form.get("url", "").strip()
    if not url or not (url.startswith("/") or re.match(r"^https?://", url)):
        flash("Enter a photo URL beginning with /, http://, or https://.", "danger")
    else:
        order = max((photo.sort_order for photo in prop.photos), default=0) + 1
        db.session.add(PropertyPhoto(property_id=prop.id, url=url, sort_order=order))
        db.session.commit()
        flash("Photo URL added.", "success")
    return redirect(url_for("listings.edit", code=code))


@listings_bp.post("/properties/<code>/photos/<int:photo_id>/remove")
def remove_photo(code, photo_id):
    photo = PropertyPhoto.query.join(Property).filter(Property.code == code, PropertyPhoto.id == photo_id).first_or_404()
    db.session.delete(photo)
    db.session.commit()
    flash("Photo URL removed.", "success")
    return redirect(url_for("listings.edit", code=code))


@listings_bp.get("/placeholder/<code>/<int:n>.svg")
def placeholder(code, n):
    if n < 1: abort(404)
    hue = sum((index + 1) * ord(char) for index, char in enumerate(code)) % 360
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="320" height="200" viewBox="0 0 320 200">'
           f'<rect width="320" height="200" fill="hsl({hue},48%,42%)"/>'
           '<path d="M90 104 160 48l70 56v54h-48v-42h-44v42H90z" fill="#fff" opacity=".88"/>'
           f'<text x="160" y="184" text-anchor="middle" font-family="sans-serif" font-size="16" fill="white">{escape(code)}</text></svg>')
    return Response(svg, mimetype="image/svg+xml")
