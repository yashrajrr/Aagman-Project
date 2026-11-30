from datetime import datetime, timedelta, timezone
import os
from flask import Flask
from flask_cors import CORS
from .config import Config
from .extensions import bcrypt, db, jwt, socketio


def create_app(test_config=None):
    app = Flask(__name__)
    os.makedirs(app.instance_path, exist_ok=True)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)
    if os.getenv("VERCEL") and (app.config["SECRET_KEY"].startswith("development-only") or app.config["JWT_SECRET_KEY"].startswith("development-only")):
        raise RuntimeError("Set SECRET_KEY and JWT_SECRET_KEY in the Vercel project environment.")
    if os.getenv("VERCEL") and app.config["SQLALCHEMY_DATABASE_URI"].startswith("sqlite:"):
        raise RuntimeError("Set DATABASE_URL to a persistent PostgreSQL database in the Vercel project environment.")
    db.init_app(app)
    bcrypt.init_app(app)
    jwt.init_app(app)
    if app.config["SOCKETIO_ENABLED"]:
        socketio.init_app(app, cors_allowed_origins=app.config["CORS_ORIGINS"])
    CORS(app, resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}})
    from .admin_routes import admin_bp
    from .kiosk_routes import kiosk_bp
    from .staff_routes import staff_bp
    from .public_routes import public_bp
    app.register_blueprint(kiosk_bp, url_prefix="/api/kiosk")
    app.register_blueprint(staff_bp, url_prefix="/api/staff")
    app.register_blueprint(admin_bp, url_prefix="/api/admin")
    app.register_blueprint(public_bp, url_prefix="/api/public")

    if app.config["SOCKETIO_ENABLED"]:
        from flask_jwt_extended import decode_token
        from flask_socketio import join_room
        from .models import StaffUser

        @socketio.on("connect", namespace="/staff")
        def staff_socket_connect(auth):
            token = (auth or {}).get("token") if isinstance(auth, dict) else None
            if not token:
                return False
            try:
                claims = decode_token(token)
                user = StaffUser.query.filter_by(id=int(claims["sub"]), is_active=True).first()
                if not user:
                    return False
                if user.role == "Department Staff":
                    if not user.department_id:
                        return False
                    join_room(f"department:{user.department_id}")
                else:
                    join_room("all_staff")
            except Exception:
                return False

    @app.get("/api/health")
    def health():
        return {"ok": True, "service": "aagman"}

    @app.cli.command("seed")
    def seed_command():
        from .seed import seed_demo
        seed_demo()
        print("Seeded Aagman demo data.")

    @app.cli.command("purge-retention")
    def purge_retention():
        from .models import AuditLog, Request, Visitor
        cutoff = datetime.now(timezone.utc) - timedelta(days=app.config["RETENTION_DAYS"])
        stale = Request.query.filter(Request.created_at < cutoff).all()
        visitor_ids = {row.visitor_id for row in stale}
        for row in stale:
            db.session.delete(row)
        db.session.query(AuditLog).filter(AuditLog.created_at < cutoff).delete(synchronize_session=False)
        for visitor_id in visitor_ids:
            if not Request.query.filter_by(visitor_id=visitor_id).first():
                Visitor.query.filter_by(id=visitor_id).delete(synchronize_session=False)
        db.session.commit()
        print(f"Removed {len(stale)} requests older than {app.config['RETENTION_DAYS']} days.")

    return app
