from functools import wraps
from flask import g, jsonify, request
from flask_jwt_extended import get_jwt_identity, verify_jwt_in_request
from .models import StaffUser


def staff_required(*roles):
    """Every protected staff endpoint applies role and department scoping here."""
    def decorate(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            try:
                verify_jwt_in_request()
            except Exception:
                return jsonify(error="Authentication required"), 401
            staff = StaffUser.query.filter_by(id=int(get_jwt_identity()), is_active=True).first()
            if not staff:
                return jsonify(error="Staff account is inactive"), 401
            if roles and staff.role not in roles:
                return jsonify(error="Role does not permit this action"), 403
            requested_department = request.args.get("department_id")
            if staff.role == "Department Staff":
                if not staff.department_id:
                    return jsonify(error="No department is assigned"), 403
                if requested_department and str(staff.department_id) != requested_department:
                    return jsonify(error="Department access denied"), 403
            g.staff_user = staff
            return fn(*args, **kwargs)
        return wrapped
    return decorate
