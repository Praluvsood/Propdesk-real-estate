"""Enquiry pipeline pages and forms."""
from flask import Blueprint, flash, redirect, render_template, request, url_for

from ..extensions import db
from ..kpi import conversion_rate, days_to_close
from ..models import Enquiry, Property, Requirement, StageEvent
from ..pipeline import STAGES, advance, create_enquiry, mark_lost
from ..leadscore import evaluate, score_enquiry

enquiries_bp = Blueprint("enquiries", __name__)
SOURCES = ("Walk-in", "Referral", "Website", "Social Media", "Newspaper")


@enquiries_bp.get("/enquiries")
def index():
    query = Enquiry.query
    filters = {}
    for key, column, allowed in (("stage", Enquiry.stage, STAGES),
                                 ("outcome", Enquiry.outcome, ("Open", "Won", "Lost")),
                                 ("source", Enquiry.source, SOURCES)):
        value = request.args.get(key, "").strip()
        if value in allowed:
            query = query.filter(column == value)
            filters[key] = value
    code = request.args.get("q", "").strip()
    if code:
        query = query.filter(Enquiry.code.ilike(f"%{code}%"))
        filters["q"] = code
    enquiries = query.order_by(Enquiry.created_at.desc(), Enquiry.code).all()
    all_rows = Enquiry.query.all()
    score_result = evaluate(all_rows)
    score_by_id = {item["id"]: item["score"] for item in score_result["scores"]}
    total = len(all_rows)
    counts = {outcome: sum(row.outcome == outcome for row in all_rows) for outcome in ("Open", "Won", "Lost")}
    return render_template("enquiries/index.html", title="Enquiries", active="Enquiries",
                           enquiries=enquiries, filters=filters, total=total,
                           open_count=counts["Open"], won_count=counts["Won"], lost_count=counts["Lost"], score_by_id=score_by_id,
                           conversion=conversion_rate(all_rows), avg_days=days_to_close(all_rows))


@enquiries_bp.route("/enquiries/new", methods=["GET", "POST"])
def new():
    errors = []
    if request.method == "POST":
        source = request.form.get("source", "")
        if source not in SOURCES:
            errors.append("Choose a valid source.")
        property_code = request.form.get("property_code", "").strip()
        requirement_code = request.form.get("requirement_code", "").strip()
        prop = Property.query.filter_by(code=property_code).first() if property_code else None
        requirement = Requirement.query.filter_by(code=requirement_code).first() if requirement_code else None
        if property_code and prop is None: errors.append("Choose a valid property.")
        if requirement_code and requirement is None: errors.append("Choose a valid requirement.")
        if prop and requirement: errors.append("Choose a property or a requirement, not both.")
        raw_budget = request.form.get("budget", "").strip()
        budget = None
        if raw_budget:
            try:
                budget = int(raw_budget)
                if budget <= 0: errors.append("Budget must be greater than 0.")
            except ValueError:
                errors.append("Budget must be a whole number.")
        if not errors:
            next_id = (db.session.query(db.func.max(Enquiry.id)).scalar() or 0) + 1
            enquiry = create_enquiry(code=f"LEAD-{next_id:03d}", source=source, budget=budget,
                                     property_id=prop.id if prop else None,
                                     requirement_id=requirement.id if requirement else None)
            flash(f"{enquiry.code} was added.", "success")
            return redirect(url_for("enquiries.detail", code=enquiry.code))
    return render_template("enquiries/form.html", title="New enquiry", active="Enquiries", errors=errors,
                           properties=Property.query.order_by(Property.code).all(),
                           requirements=Requirement.query.order_by(Requirement.code).all(), sources=SOURCES)


@enquiries_bp.get("/enquiries/<code>")
def detail(code):
    enquiry = Enquiry.query.filter_by(code=code).first_or_404()
    events = StageEvent.query.filter_by(enquiry_id=enquiry.id).order_by(StageEvent.changed_at, StageEvent.id).all()
    next_stage = STAGES[STAGES.index(enquiry.stage) + 1] if enquiry.outcome == "Open" and enquiry.stage in STAGES[:-1] else None
    score_result = evaluate(Enquiry.query.all())
    return render_template("enquiries/detail.html", title=code, active="Enquiries", enquiry=enquiry,
                           events=events, next_stage=next_stage, score=score_enquiry(enquiry), score_info=score_result)


@enquiries_bp.post("/enquiries/<code>/advance")
def advance_stage(code):
    enquiry = Enquiry.query.filter_by(code=code).first_or_404()
    try:
        advance(enquiry, request.form.get("to_stage"))
        flash(f"{code} advanced to {enquiry.stage}.", "success")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "warning")
    return redirect(url_for("enquiries.detail", code=code))


@enquiries_bp.post("/enquiries/<code>/lost")
def lost(code):
    enquiry = Enquiry.query.filter_by(code=code).first_or_404()
    try:
        mark_lost(enquiry)
        flash(f"{code} was marked Lost.", "success")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "warning")
    return redirect(url_for("enquiries.detail", code=code))
