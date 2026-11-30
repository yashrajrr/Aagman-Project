import re
from flask import Blueprint, current_app, jsonify, request
from .extensions import db
from .models import Department, Request as VisitorRequest
from .services import classify_purpose, create_registered_request, serialize_request, summarise

kiosk_bp = Blueprint("kiosk", __name__)


@kiosk_bp.get("/departments")
def departments():
    org = request.args.get("organization_type", "school")
    if org not in {"school", "college", "hospital", "office", "government"}:
        return jsonify(error="Unsupported organisation type"), 400
    rows = Department.query.filter_by(organization_type=org, is_active=True).order_by(Department.id).all()
    return jsonify(departments=[{"id": r.id, "name": r.name} for r in rows])


@kiosk_bp.post("/classify")
def classify():
    data = request.get_json(silent=True) or {}
    text = str(data.get("utterance", ""))
    if not 1 <= len(text) <= 1500:
        return jsonify(error="Utterance must contain 1–1500 characters"), 400
    result = classify_purpose(text)
    depts = Department.query.filter_by(organization_type=data.get("organization_type", "school"), is_active=True).all()
    mapping = {"Meeting someone": "Principal", "Admission enquiry": "Admission", "Fee issue": "Account", "Document submission": "Admission", "Complaint": "General", "General enquiry": "General"}
    suggested = result.pop("department", None)
    if not suggested and result["purpose"] in mapping:
        suggested = next((d.name for d in depts if mapping[result["purpose"]].lower() in d.name.lower()), depts[-1].name if depts else None)
    result["department"] = suggested
    result["needs_options"] = result["confidence"] < .7
    return jsonify(result)


@kiosk_bp.post("/summarise")
def summarise_route():
    data = request.get_json(silent=True) or {}
    text = str(data.get("text", ""))
    if len(text) > 3000:
        return jsonify(error="Details must be under 3000 characters"), 400
    result = summarise(text)
    return jsonify({**result, "original_transcript": text[:4000]})


@kiosk_bp.post("/register")
def register():
    data = request.get_json(silent=True) or {}
    if data.get("confirmed") is not True:
        return jsonify(error="Visitor confirmation is required before registration"), 409
    try:
        row = create_registered_request(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    return jsonify(request=serialize_request(row)), 201


@kiosk_bp.post("/staff-alert")
def staff_alert():
    data = request.get_json(silent=True) or {}
    location = str(data.get("location", "Reception kiosk"))[:100]
    if current_app.config.get("SOCKETIO_ENABLED", True):
        from .extensions import socketio
        socketio.emit("staff_alert", {"location": location, "message": "Visitor asked for reception assistance."}, namespace="/staff", to="all_staff")
    return jsonify(ok=True), 202
