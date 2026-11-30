from datetime import datetime, timezone
from flask import Blueprint, current_app, g, jsonify, request
from flask_jwt_extended import create_access_token
from .auth import staff_required
from .extensions import bcrypt, db, socketio
from .models import AuditLog, Department, Request as VisitorRequest, StaffUser, Visitor
from .services import audit, masked_phone, notify_request, serialize_request

staff_bp = Blueprint("staff", __name__)
ROLES = {"Receptionist", "Department Staff", "Admin"}
STATUSES = {"Pending", "In Progress", "Completed"}


@staff_bp.post("/login")
def login():
    data = request.get_json(silent=True) or {}
    username, password = str(data.get("username", "")).strip(), str(data.get("password", ""))
    if not username or not password or len(username) > 80:
        return jsonify(error="Username and password are required"), 400
    user = StaffUser.query.filter_by(username=username, is_active=True).first()
    if not user or not bcrypt.check_password_hash(user.password_hash, password):
        return jsonify(error="Invalid username or password"), 401
    return jsonify(access_token=create_access_token(identity=str(user.id)), staff={"username": user.username, "role": user.role, "department_id": user.department_id, "department": user.department.name if user.department else None})


@staff_bp.get("/me")
@staff_required("Receptionist", "Department Staff", "Admin")
def me():
    s = g.staff_user
    return jsonify(username=s.username, role=s.role, department_id=s.department_id, department=s.department.name if s.department else None)


@staff_bp.get("/requests")
@staff_required("Receptionist", "Department Staff", "Admin")
def list_requests():
    q = VisitorRequest.query.join(Visitor).join(Department)
    if g.staff_user.role == "Department Staff":
        q = q.filter(VisitorRequest.department_id == g.staff_user.department_id)
    args = request.args
    if args.get("date"):
        try:
            day = datetime.strptime(args["date"], "%Y-%m-%d").date()
            q = q.filter(db.func.date(VisitorRequest.arrival_at) == day.isoformat())
        except ValueError:
            return jsonify(error="Date must use YYYY-MM-DD"), 400
    for key, column in (("department_id", VisitorRequest.department_id), ("purpose", VisitorRequest.purpose), ("status", VisitorRequest.status)):
        if args.get(key):
            q = q.filter(column == args[key])
    term = args.get("q", "").strip()[:120]
    if term:
        like = f"%{term}%"
        q = q.filter(db.or_(Visitor.name.ilike(like), Visitor.phone.like(like), VisitorRequest.ticket_number.ilike(like)))
    q = q.order_by(VisitorRequest.arrival_at.desc())
    return jsonify(requests=[serialize_request(r) for r in q.limit(500).all()])


@staff_bp.get("/requests/<int:request_id>")
@staff_required("Receptionist", "Department Staff", "Admin")
def request_detail(request_id):
    row = VisitorRequest.query.get_or_404(request_id)
    if g.staff_user.role == "Department Staff" and row.department_id != g.staff_user.department_id:
        return jsonify(error="Department access denied"), 403
    logs = AuditLog.query.filter_by(request_id=row.id).order_by(AuditLog.created_at.desc()).limit(100).all()
    history = [{"action": x.action, "field": x.field_name, "old": x.old_value, "new": x.new_value, "reason": x.reason, "staff": x.staff_user.username if x.staff_user else None, "at": x.created_at.isoformat()} for x in logs]
    return jsonify(request=serialize_request(row), history=history)


@staff_bp.patch("/requests/<int:request_id>")
@staff_required("Receptionist", "Department Staff", "Admin")
def edit_request(request_id):
    row = VisitorRequest.query.get_or_404(request_id)
    if g.staff_user.role == "Department Staff" and row.department_id != g.staff_user.department_id:
        return jsonify(error="Department access denied"), 403
    data = request.get_json(silent=True) or {}
    editable = {"name", "phone", "purpose", "department_id", "summary", "status", "priority"}
    if not data or not set(data).issubset(editable):
        return jsonify(error="Only visitor, request, department, priority and status fields may be edited"), 400
    for key, value in data.items():
        if key == "name":
            value = " ".join(str(value).split())
            if not 2 <= len(value) <= 120: return jsonify(error="Name is invalid"), 400
            before, target = row.visitor.name, row.visitor
        elif key == "phone":
            import re
            value = re.sub(r"\D", "", str(value))
            if not re.fullmatch(r"[6-9]\d{9}", value): return jsonify(error="Phone must be ten digits starting with 6–9"), 400
            before, target = row.visitor.phone, row.visitor
        elif key == "department_id":
            dept = Department.query.get(value)
            if not dept or not dept.is_active: return jsonify(error="Department not found"), 404
            before, target = row.department_id, row
        elif key == "status":
            if value not in STATUSES: return jsonify(error="Invalid status"), 400
            before, target = row.status, row
        elif key == "priority":
            if value not in {"Normal", "Urgent"}: return jsonify(error="Invalid priority"), 400
            before, target = row.priority, row
        else:
            value = str(value).strip()
            maximum = 60 if key == "purpose" else 1000
            if not value or len(value) > maximum: return jsonify(error=f"Invalid {key}"), 400
            before, target = getattr(row, key), row
        if key == "department_id" and g.staff_user.role == "Department Staff" and int(value) != g.staff_user.department_id:
            return jsonify(error="Department staff cannot forward outside their department"), 403
        old = before
        if key == "name": target.name = value
        elif key == "phone": target.phone = value
        elif key == "department_id": target.department_id = int(value)
        else: setattr(target, key, value)
        audit(g.staff_user, row, "field_updated", field=key, old=old, new=value)
    db.session.commit()
    result = serialize_request(row)
    notify_request("request_updated", row)
    return jsonify(request=result)


@staff_bp.post("/requests/<int:request_id>/decision")
@staff_required("Receptionist", "Department Staff", "Admin")
def decision(request_id):
    row = VisitorRequest.query.get_or_404(request_id)
    if g.staff_user.role == "Department Staff" and row.department_id != g.staff_user.department_id:
        return jsonify(error="Department access denied"), 403
    data = request.get_json(silent=True) or {}
    action = data.get("action")
    reason = str(data.get("reason", "")).strip()
    if action == "approve": row.status = "In Progress"
    elif action == "reject":
        if not 3 <= len(reason) <= 500: return jsonify(error="A reason of 3–500 characters is required"), 400
        row.status = "Completed"
    else: return jsonify(error="Action must be approve or reject"), 400
    audit(g.staff_user, row, action, old=None, new=row.status, reason=reason or None)
    db.session.commit()
    result = serialize_request(row)
    notify_request("request_updated", row)
    return jsonify(request=result)


@staff_bp.post("/requests/<int:request_id>/forward")
@staff_required("Receptionist", "Admin")
def forward_request(request_id):
    row = VisitorRequest.query.get_or_404(request_id)
    data = request.get_json(silent=True) or {}
    dept = Department.query.get(data.get("department_id"))
    if not dept or not dept.is_active: return jsonify(error="Department not found"), 404
    old = row.department_id
    row.department_id, row.status = dept.id, "Pending"
    audit(g.staff_user, row, "forwarded", field="department_id", old=old, new=dept.id, reason=str(data.get("reason", ""))[:500])
    db.session.commit()
    result = serialize_request(row)
    notify_request("request_updated", row, previous_department_id=old)
    return jsonify(request=result)


@staff_bp.get("/departments")
@staff_required("Receptionist", "Department Staff", "Admin")
def staff_departments():
    q = Department.query.filter_by(is_active=True)
    if g.staff_user.role == "Department Staff": q = q.filter_by(id=g.staff_user.department_id)
    return jsonify(departments=[{"id": d.id, "name": d.name, "organization_type": d.organization_type} for d in q.all()])


@staff_bp.get("/alerts")
@staff_required("Receptionist", "Department Staff", "Admin")
def alerts():
    return jsonify(alerts=[{"type": "attention", "pending": VisitorRequest.query.filter_by(status="Pending").count()}])
