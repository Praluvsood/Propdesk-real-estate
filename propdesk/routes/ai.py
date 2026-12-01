import re
from datetime import date

from flask import Blueprint, render_template, request

from ..ai import ALLOWED, parse_search, validate_filters
from ..config import get_as_of
from ..models import Property

ai_bp = Blueprint("ai", __name__)


@ai_bp.route("/ai-assistant", methods=["GET", "POST"])
def assistant():
    text = request.form.get("search_text", "")
    filters = {}
    message = ""
    properties = []
    searched = request.method == "POST"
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
                           filters=filters, properties=properties, searched=searched, message=message)
