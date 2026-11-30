"""Local Docker demo entrypoint: seed demo data and serve the full app."""

import os

from . import create_app
from .extensions import socketio
from .seed import seed_demo


app = create_app()

with app.app_context():
    seed_demo()

socketio.run(
    app,
    host="0.0.0.0",
    port=int(os.getenv("PORT", "3000")),
    allow_unsafe_werkzeug=True,
)
