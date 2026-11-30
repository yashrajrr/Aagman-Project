from flask import Blueprint, g, jsonify, request
from .auth import staff_required
from .extensions import bcrypt, db
from .models import AuditLog, Department, Request as VisitorRequest, StaffUser, Visitor
from .services import audit, serialize_request

admin_bp = Blueprint("admin", __name__)


@admin_bp.get("/stats")
@staff_required("Receptionist", "Department Staff", "Admin")
def stats():
    q = VisitorRequest.query
    if g.staff_user.role == "Department Staff": q = q.filter_by(department_id=g.staff_user.department_id)
    requests = q.all()
    purposes, departments = {}, {}
    for row in requests:
        purposes[row.purpose] = purposes.get(row.purpose, 0) + 1
        departments[row.department.name] = departments.get(row.department.name, 0) + 1
    return jsonify(total=len(requests), pending=sum(r.status == "Pending" for r in requests),
        in_progress=sum(r.status == "In Progress" for r in requests), completed=sum(r.status == "Completed" for r in requests),
        by_purpose=purposes, by_department=departments)


@admin_bp.get("/report.csv")
@staff_required("Receptionist", "Department Staff", "Admin")
def report():
    import csv
    import io
    from flask import Response
    q = VisitorRequest.query.join(Department).join(VisitorRequest.visitor)
    if g.staff_user.role == "Department Staff": q = q.filter_by(department_id=g.staff_user.department_id)
    data = io.StringIO()
    writer = csv.writer(data)
    writer.writerow(["Reference", "Visitor", "Masked mobile", "Purpose", "Department", "Status", "Priority", "Arrival", "Summary"])
    for r in q.order_by(VisitorRequest.arrival_at.desc()).all():
        from .services import masked_phone
        writer.writerow([r.ticket_number, r.visitor.name, masked_phone(r.visitor.phone), r.purpose, r.department.name, r.status, r.priority, r.arrival_at.isoformat(), r.summary])
    return Response(data.getvalue(), mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=aagman-daily-report.csv"})


@admin_bp.get("/audit")
@staff_required("Admin")
def audit_logs():
    rows = AuditLog.query.order_by(AuditLog.created_at.desc()).limit(200).all()
    return jsonify(logs=[{"action": a.action, "field": a.field_name, "old": a.old_value, "new": a.new_value,
        "reason": a.reason, "staff": a.staff_user.username if a.staff_user else None,
        "ticket": a.request.ticket_number if a.request else None, "at": a.created_at.isoformat()} for a in rows])


@admin_bp.get("/staff")
@staff_required("Admin")
def staff_list():
    rows = StaffUser.query.order_by(StaffUser.username).all()
    return jsonify(staff=[{"id": u.id, "username": u.username, "role": u.role,
        "department": u.department.name if u.department else None, "is_active": u.is_active} for u in rows])


@admin_bp.post("/staff")
@staff_required("Admin")
def add_staff():
    data = request.get_json(silent=True) or {}
    username, password, role = str(data.get("username", "")).strip(), str(data.get("password", "")), str(data.get("role", ""))
    if not 3 <= len(username) <= 80 or not 10 <= len(password) <= 128 or role not in {"Receptionist", "Department Staff", "Admin"}:
        return jsonify(error="Username, a 10–128 character password and valid role are required"), 400
    if StaffUser.query.filter_by(username=username).first(): return jsonify(error="Username is already taken"), 409
    department_id = data.get("department_id")
    if role == "Department Staff" and not Department.query.get(department_id): return jsonify(error="Department staff need an assigned department"), 400
    user = StaffUser(username=username, password_hash=bcrypt.generate_password_hash(password).decode(), role=role, department_id=department_id if role == "Department Staff" else None)
    db.session.add(user)
    audit(g.staff_user, None, "staff_created", field="username", new=username)
    db.session.commit()
    return jsonify(id=user.id, username=username, role=role), 201


@admin_bp.patch("/staff/<int:user_id>")
@staff_required("Admin")
def update_staff(user_id):
    user = StaffUser.query.get_or_404(user_id)
    data = request.get_json(silent=True) or {}
    if "is_active" in data:
        user.is_active = bool(data["is_active"])
        audit(g.staff_user, None, "staff_access_updated", field="is_active", old=not user.is_active, new=user.is_active)
    if "role" in data:
        if data["role"] not in {"Receptionist", "Department Staff", "Admin"}: return jsonify(error="Invalid role"), 400
        user.role = data["role"]
    db.session.commit()
    return jsonify(id=user.id, username=user.username, role=user.role, is_active=user.is_active)
