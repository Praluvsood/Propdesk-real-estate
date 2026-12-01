"""Filtered dashboard and KPI-backed chart data builders."""
from datetime import date

from flask import Blueprint, render_template, request

from ..config import get_as_of
from ..kpi import (STAGES, collection_rate, conversion_rate, dashboard_overview,
                   days_on_market, days_to_close_summary, gross_yield_by_locality,
                   lead_source_performance, overdue_ageing, overdue_total,
                   rent_per_sqft, sale_price_per_sqft, stage_funnel, vacancy)
from ..models import Enquiry, Property, RentCharge, Transaction

dashboard_bp = Blueprint("dashboard", __name__)


def build_locality_price_data(transactions, localities, *, property_type=None, start=None, end=None):
    sale, rent = {}, {}
    for locality in localities:
        sale[locality] = sale_price_per_sqft(transactions, locality=locality, property_type=property_type, start=start, end=end)
        rent[locality] = rent_per_sqft(transactions, locality=locality, property_type=property_type, start=start, end=end)
    return {"sale": sale, "rent": rent}


def build_yield_data(properties, *, locality=None, property_type=None):
    return gross_yield_by_locality(properties, locality=locality, property_type=property_type)


def build_pipeline_data(enquiries, *, locality=None, property_type=None, start=None, end=None):
    filters = dict(locality=locality, property_type=property_type, start=start, end=end)
    return {"funnel": stage_funnel(enquiries, **filters),
            "conversion": conversion_rate(enquiries, **filters),
            "days_to_close": days_to_close_summary(enquiries, **filters),
            "sources": lead_source_performance(enquiries, **filters)}


def build_days_market_data(transactions, *, locality=None, property_type=None, start=None, end=None):
    return days_on_market(transactions, locality=locality, property_type=property_type, start=start, end=end)["by_locality"]


def build_collection_data(charges, *, as_of, locality=None, property_type=None, start=None, end=None):
    months = sorted({(c.due_date.year, c.due_date.month) for c in charges
                     if c.due_date <= as_of and (start is None or c.due_date >= start)
                     and (end is None or c.due_date <= end)})
    return {f"{year:04d}-{month:02d}": collection_rate(charges, year=year, month=month, as_of=as_of,
            locality=locality, property_type=property_type, start=start, end=end)
            for year, month in months}


def build_rent_data(properties, charges, *, as_of, locality=None, property_type=None):
    return {"ageing": overdue_ageing(charges, as_of=as_of, locality=locality, property_type=property_type),
            "vacancy": vacancy(properties, locality=locality, property_type=property_type)}


@dashboard_bp.get("/")
def index():
    locality = request.args.get("locality", "").strip() or None
    property_type = request.args.get("property_type", "").strip() or None
    start = _parse_date(request.args.get("start", ""))
    end = _parse_date(request.args.get("end", ""))
    as_of = get_as_of()
    properties = Property.query.all()
    enquiries = Enquiry.query.all()
    charges = RentCharge.query.all()
    transactions = Transaction.query.all()
    localities = sorted({t.locality for t in transactions if locality is None or t.locality == locality})
    prices = build_locality_price_data(transactions, localities, property_type=property_type, start=start, end=end)
    yields = build_yield_data(properties, locality=locality, property_type=property_type)
    pipeline = build_pipeline_data(enquiries, locality=locality, property_type=property_type, start=start, end=end)
    market_days = build_days_market_data(transactions, locality=locality, property_type=property_type, start=start, end=end)
    rent = build_rent_data(properties, charges, as_of=as_of, locality=locality, property_type=property_type)
    months = build_collection_data(charges, as_of=as_of, locality=locality, property_type=property_type, start=start, end=end)
    overview = dashboard_overview(properties, enquiries, charges, as_of=as_of, locality=locality,
                                   property_type=property_type, start=start, end=end)
    has_data = bool(localities) and any(v is not None for values in prices.values() for v in values.values())
    return render_template("dashboard/index.html", title="Dashboard", active="Dashboard", filters={
        "locality": locality or "", "property_type": property_type or "",
        "start": request.args.get("start", ""), "end": request.args.get("end", "")},
        localities=sorted({p.locality for p in properties} | set(localities)), overview=overview,
        prices=prices, yields=yields, pipeline=pipeline, market_days=market_days, rent=rent,
        months=months, has_data=has_data)


def _parse_date(value):
    if not value: return None
    try: return date.fromisoformat(value)
    except ValueError: return None
