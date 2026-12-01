import re
from datetime import date
from datetime import datetime

from flask import Blueprint, flash, redirect, render_template, request, url_for

from ..ai import ALLOWED, approve_description, discard_description, generate_description, parse_search, validate_filters
from ..config import get_as_of
from ..extensions import db
from ..models import Property

ai_bp = Blueprint("ai", __name__)


@ai_bp.route("/ai-assistant", methods=["GET", "POST"])
def assistant():
    text = request.form.get("search_text", "")
    filters = {}
    message = ""
    properties = []
    searched = request.method == "POST"
    description_prop = None
    description_draft = ""
    if request.method == "GET" and request.args.get("draft"):
        description_prop = Property.query.filter_by(code=request.args["draft"], description_status="draft").first()
        if description_prop:
            description_draft = description_prop.description or ""
    if searched:
        parsed = parse_search(text)
        has_locality = "locality" in parsed
        unknown_locality = re.search(r"\b(?:in|at)\s+([a-z][a-z ]{2,30}?)(?=\s+(?:under|below|up\s+to|for|with)\b|[,.!?]|$)", text, re.I)
        if unknown_locality and not has_locality:
            message = "That locality is not in the demo list, so it was ignored."
        if not parsed and re.search(r"(?:drop\s+table|;|--|\bdelete\b|\bupdate\b)", text, re.I):
            message = "I could not understand safe property filters in that request. Please describe the bedrooms, type, rent or sale, or locality you want."
        filters = parsed
        # Submitted editable values take precedence over parsed values.
        if request.form.get("filters_ready"):
            for key in ALLOWED:
                if key not in request.form:
                    continue
                raw = request.form.get(key, "").strip()
                if key == "vacant_this_month":
                    if raw == "on": filters[key] = True
                    else: filters.pop(key, None)
                elif not raw:
                    filters.pop(key, None)
                elif key in ("bedrooms", "max_amount", "min_amount"):
                    try:
                        filters[key] = int(raw)
                    except ValueError:
                        filters.pop(key, None)
                else:
                    filters[key] = raw
        filters = validate_filters(filters)
        query = Property.query.filter(Property.status == "Available")
        if filters.get("transaction_type"):
            query = query.filter(Property.transaction_type == filters["transaction_type"])
        if filters.get("property_type"):
            query = query.filter(Property.property_type == filters["property_type"])
        if filters.get("bedrooms"):
            query = query.filter(Property.bedrooms == filters["bedrooms"])
        if filters.get("locality"):
            query = query.filter(Property.locality == filters["locality"])
        if filters.get("max_amount"):
            query = query.filter((Property.asking_rent <= filters["max_amount"]) if filters.get("transaction_type") == "rent" else (Property.asking_price <= filters["max_amount"]) if filters.get("transaction_type") == "sale" else ((Property.asking_rent <= filters["max_amount"]) | (Property.asking_price <= filters["max_amount"])))
        if filters.get("min_amount"):
            query = query.filter((Property.asking_rent >= filters["min_amount"]) if filters.get("transaction_type") == "rent" else (Property.asking_price >= filters["min_amount"]) if filters.get("transaction_type") == "sale" else ((Property.asking_rent >= filters["min_amount"]) | (Property.asking_price >= filters["min_amount"])))
        if filters.get("vacant_this_month"):
            as_of = get_as_of()
            next_month = date(as_of.year + (as_of.month == 12), 1 if as_of.month == 12 else as_of.month + 1, 1)
            from datetime import timedelta
            month_end = next_month - timedelta(days=1)
            query = query.filter(Property.available_from <= month_end)
        properties = query.order_by(Property.code).all()
        if not message:
            message = "Search filters use the built-in parser; no API key is required."
    return render_template("ai/search.html", title="AI Assistant", active="AI Assistant", text=text,
                           filters=filters, properties=properties, searched=searched, message=message,
                           description_prop=description_prop, description_draft=description_draft,
                           listing_properties=Property.query.order_by(Property.code).all())


@ai_bp.post("/ai-assistant/descriptions")
def make_description():
    prop = Property.query.filter_by(code=request.form.get("property_code", "")).first_or_404()
    if prop.description_status == "approved":
        flash("An approved description cannot be replaced.", "warning")
        return redirect(url_for("listings.detail", code=prop.code))
    prop.description = generate_description(prop, request.form.get("amenities", ""))
    prop.description_status = "draft"
    prop.description_approved_at = None
    db.session.commit()
    flash("Description draft generated. Review and edit it before approval.", "success")
    return redirect(url_for("ai.assistant", draft=prop.code))


@ai_bp.post("/ai-assistant/descriptions/<code>/approve")
def approve_description_route(code):
    prop = Property.query.filter_by(code=code).first_or_404()
    try:
        description = request.form.get("description", "").strip()
        if not description:
            raise ValueError("Description cannot be empty.")
        prop.description = description
        approve_description(prop, datetime.now())
        db.session.commit()
        flash("Description approved.", "success")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return redirect(url_for("listings.detail", code=code))


@ai_bp.post("/ai-assistant/descriptions/<code>/discard")
def discard_description_route(code):
    prop = Property.query.filter_by(code=code).first_or_404()
    try:
        discard_description(prop)
        db.session.commit()
        flash("Description draft discarded.", "success")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return redirect(url_for("listings.detail", code=code))
