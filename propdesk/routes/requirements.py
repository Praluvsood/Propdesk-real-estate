"""Requirement list, maintenance forms, and deterministic property matches."""
from datetime import date

from flask import Blueprint, flash, redirect, render_template, request, url_for

from ..extensions import db
from ..config import get_as_of
from ..matching import match_property, match_requirement
from ..models import Property, Requirement

requirements_bp = Blueprint("requirements", __name__)
PROPERTY_TYPES = ("Apartment", "Builder Floor", "House")


def _values(errors):
    kind = request.form.get("transaction_type", "")
    if kind not in ("sale", "rent"):
        errors.append("Choose sale or rent.")
        kind = "sale"
    prop_type = request.form.get("property_type", "") or None
    if prop_type and prop_type not in PROPERTY_TYPES:
        errors.append("Choose a valid property type.")
    locality = request.form.get("locality", "").strip() or None
    values = {"transaction_type": kind, "property_type": prop_type, "locality": locality}
    for field, label, minimum in (("bedrooms_min", "Minimum bedrooms", 1), ("bedrooms_max", "Maximum bedrooms", 1),
                                  ("area_min", "Minimum area", 1), ("area_max", "Maximum area", 1),
                                  ("budget_min", "Budget minimum", 1), ("budget_max", "Budget maximum", 1)):
        raw = request.form.get(field, "").strip()
        if not raw:
            values[field] = None
            continue
        try:
            value = int(raw)
        except ValueError:
            errors.append(f"{label} must be a whole number.")
            values[field] = None
            continue
        if value < minimum:
            errors.append(f"{label} must be positive.")
        values[field] = value
    for low, high, label in (("bedrooms_min", "bedrooms_max", "Bedrooms"), ("area_min", "area_max", "Area"), ("budget_min", "budget_max", "Budget")):
        if values[low] is not None and values[high] is not None and values[low] > values[high]:
            errors.append(f"{label} minimum must not exceed maximum.")
    raw_date = request.form.get("needed_by", "").strip()
    try:
        values["needed_by"] = date.fromisoformat(raw_date) if raw_date else None
    except ValueError:
        errors.append("Needed by must be a valid date.")
        values["needed_by"] = None
    return values


@requirements_bp.get("/requirements")
def index():
    requirements = Requirement.query.order_by(Requirement.code).all()
    return render_template("requirements/index.html", title="Requirements", active="Requirements", requirements=requirements)


@requirements_bp.route("/requirements/new", methods=["GET", "POST"])
def new():
    errors = []
    if request.method == "POST":
        values = _values(errors)
        if errors:
            return render_template("requirements/form.html", title="Add requirement", active="Requirements", errors=errors, req=None), 400
        next_id = (db.session.query(db.func.max(Requirement.id)).scalar() or 0) + 1
        req = Requirement(code=f"REQ-{next_id:03d}", created_on=get_as_of(), **values)
        db.session.add(req)
        db.session.commit()
        flash(f"{req.code} was added.", "success")
        return redirect(url_for("requirements.detail", code=req.code))
    return render_template("requirements/form.html", title="Add requirement", active="Requirements", errors=[], req=None)


@requirements_bp.route("/requirements/<code>/edit", methods=["GET", "POST"])
def edit(code):
    req = Requirement.query.filter_by(code=code).first_or_404()
    errors = []
    if request.method == "POST":
        if req.status != "Active":
            flash("Withdrawn requirements cannot be edited.", "warning")
            return redirect(url_for("requirements.detail", code=code))
        values = _values(errors)
        if errors:
            return render_template("requirements/form.html", title=f"Edit {code}", active="Requirements", errors=errors, req=req), 400
        for key, value in values.items():
            setattr(req, key, value)
        db.session.commit()
        flash(f"{code} was updated.", "success")
        return redirect(url_for("requirements.detail", code=code))
    return render_template("requirements/form.html", title=f"Edit {code}", active="Requirements", errors=[], req=req)


@requirements_bp.post("/requirements/<code>/withdraw")
def withdraw(code):
    req = Requirement.query.filter_by(code=code).first_or_404()
    req.status = "Withdrawn"
    db.session.commit()
    flash(f"{code} was withdrawn. The record remains in PropDesk.", "success")
    return redirect(url_for("requirements.index"))


@requirements_bp.get("/requirements/<code>")
def detail(code):
    req = Requirement.query.filter_by(code=code).first_or_404()
    matches = match_requirement(req, Property.query.order_by(Property.code).all())
    return render_template("requirements/detail.html", title=code, active="Requirements", req=req, matches=matches)


