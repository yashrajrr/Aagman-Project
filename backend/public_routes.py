from flask import Blueprint, jsonify
from .models import Request

public_bp = Blueprint("public", __name__)


@public_bp.get("/track/<string:ticket>")
def track(ticket):
    row = Request.query.filter_by(ticket_number=ticket.upper()).first()
    if not row:
        return jsonify(error="Request not found"), 404
    # Public tracking deliberately omits visitor name, phone and request summary.
    return jsonify(ticket=row.ticket_number, status=row.status, department=row.department.name,
        instructions=row.instructions, arrival_at=row.arrival_at.isoformat(), updated_at=row.updated_at.isoformat())
