from datetime import datetime, timedelta, timezone
import os
import secrets
import tempfile
from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
from sqlalchemy.exc import SQLAlchemyError
from .config import Config
from .extensions import bcrypt, db, jwt, socketio


def create_app(test_config=None):
    # Vercel's deployed function bundle is read-only. Flask's instance folder
    # must live in /tmp there, otherwise app startup can fail before any route
    # (including the static homepage) is served.
    instance_path = (
        os.path.join(tempfile.gettempdir(), "aagman-instance")
        if os.getenv("VERCEL")
        else None
    )
    app = Flask(__name__, instance_path=instance_path)
    os.makedirs(app.instance_path, exist_ok=True)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)
    if os.getenv("VERCEL"):
        configured = (
            bool(os.getenv("SECRET_KEY"))
            and not os.getenv("SECRET_KEY", "").startswith("development-only")
            and bool(os.getenv("JWT_SECRET_KEY"))
            and not os.getenv("JWT_SECRET_KEY", "").startswith("development-only")
            and app.config["SQLALCHEMY_DATABASE_URI"].startswith("postgresql+")
        )
        app.config["PRODUCTION_CONFIG_READY"] = configured
        if not os.getenv("SECRET_KEY") or app.config["SECRET_KEY"].startswith("development-only"):
            app.config["SECRET_KEY"] = secrets.token_urlsafe(48)
        if not os.getenv("JWT_SECRET_KEY") or app.config["JWT_SECRET_KEY"].startswith("development-only"):
            app.config["JWT_SECRET_KEY"] = secrets.token_urlsafe(48)
        if not app.config["SQLALCHEMY_DATABASE_URI"].startswith("postgresql+"):
            app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
            app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True}
    else:
        app.config["PRODUCTION_CONFIG_READY"] = True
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

    @app.before_request
    def require_production_configuration():
        if os.getenv("VERCEL") and not app.config["PRODUCTION_CONFIG_READY"] and request.path.startswith("/api/") and request.path != "/api/health":
            return jsonify(error="Configure PostgreSQL DATABASE_URL, SECRET_KEY, and JWT_SECRET_KEY in Vercel Project Settings."), 503

    @app.errorhandler(SQLAlchemyError)
    def database_error(error):
        db.session.rollback()
        app.logger.exception("Aagman database request failed")
        return jsonify(error="The database is unavailable or not initialized. Run the Flask seed command against DATABASE_URL."), 503

    frontend_dir = os.path.abspath(os.path.join(app.root_path, os.pardir, "public"))

    @app.get("/assets/<path:filename>")
    def frontend_asset(filename):
        # Serve Vite's hashed JS/CSS from the function bundle too. This keeps
        # the UI working when Flask owns the request instead of Vercel's static
        # file layer.
        return send_from_directory(os.path.join(frontend_dir, "assets"), filename)

    @app.get("/")
    def frontend():
        return send_from_directory(frontend_dir, "index.html")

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
        ready = app.config["PRODUCTION_CONFIG_READY"]
        return jsonify(ok=ready, service="aagman", api_configured=ready), 200 if ready else 503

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
