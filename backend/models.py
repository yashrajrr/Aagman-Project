from datetime import datetime, timezone
from .extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class TimestampMixin:
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class Visitor(TimestampMixin, db.Model):
    __tablename__ = "visitors"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(10), nullable=False, index=True)
    preferred_language = db.Column(db.String(12), nullable=False, default="en-IN")
    requests = db.relationship("Request", back_populates="visitor", lazy="select")


class Department(TimestampMixin, db.Model):
    __tablename__ = "departments"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    organization_type = db.Column(db.String(30), nullable=False, index=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    __table_args__ = (db.UniqueConstraint("name", "organization_type"),)


class StaffUser(TimestampMixin, db.Model):
    __tablename__ = "staff_users"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(30), nullable=False)
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    department = db.relationship("Department")


class Request(TimestampMixin, db.Model):
    __tablename__ = "requests"
    id = db.Column(db.Integer, primary_key=True)
    ticket_number = db.Column(db.String(24), unique=True, index=True)
    visitor_id = db.Column(db.Integer, db.ForeignKey("visitors.id"), nullable=False, index=True)
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"), nullable=False, index=True)
    purpose = db.Column(db.String(60), nullable=False)
    summary = db.Column(db.String(1000), nullable=False, default="")
    original_transcript = db.Column(db.String(4000), nullable=False, default="")
    status = db.Column(db.String(24), nullable=False, default="Pending", index=True)
    priority = db.Column(db.String(12), nullable=False, default="Normal")
    arrival_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    instructions = db.Column(db.String(1000), nullable=False, default="Please wait near reception.")
    visitor = db.relationship("Visitor", back_populates="requests")
    department = db.relationship("Department")


class AuditLog(TimestampMixin, db.Model):
    __tablename__ = "audit_logs"
    id = db.Column(db.Integer, primary_key=True)
    staff_user_id = db.Column(db.Integer, db.ForeignKey("staff_users.id"), nullable=True)
    request_id = db.Column(db.Integer, db.ForeignKey("requests.id"), nullable=True)
    action = db.Column(db.String(80), nullable=False)
    field_name = db.Column(db.String(80), nullable=True)
    old_value = db.Column(db.String(1000), nullable=True)
    new_value = db.Column(db.String(1000), nullable=True)
    reason = db.Column(db.String(500), nullable=True)
    staff_user = db.relationship("StaffUser")
    request = db.relationship("Request")
