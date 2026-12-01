from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import inspect, text
from config import Config

db = SQLAlchemy()


def _ensure_schema():
    """Add new Section columns (photo, active) to databases created before they existed."""
    insp = inspect(db.engine)
    if not insp.has_table("section"):
        return
    cols = {c["name"] for c in insp.get_columns("section")}
    with db.engine.begin() as conn:
        if "image" not in cols:
            conn.execute(text("ALTER TABLE section ADD COLUMN image VARCHAR(200)"))
        if "active" not in cols:
            conn.execute(text("ALTER TABLE section ADD COLUMN active BOOLEAN NOT NULL DEFAULT 1"))


def _ensure_item_columns():
    """Add Item.igp and Item.cab_pos to databases created before they existed."""
    insp = inspect(db.engine)
    if not insp.has_table("item"):
        return
    cols = {c["name"] for c in insp.get_columns("item")}
    with db.engine.begin() as conn:
        if "igp" not in cols:
            conn.execute(text("ALTER TABLE item ADD COLUMN igp NUMERIC(10,2) NOT NULL DEFAULT 0"))
        if "cab_pos" not in cols:
            conn.execute(text("ALTER TABLE item ADD COLUMN cab_pos INTEGER"))


def create_app():
    app = Flask(__name__, template_folder="Templates")  # folder is capitalised in this project
    app.config.from_object(Config)
    db.init_app(app)
    with app.app_context():
        _ensure_schema()
        _ensure_item_columns()

    app.jinja_env.filters["peso"] = lambda v: f"₱{(v or 0):,.2f}"

    from .routes import dashboard, inventory, planogram, pos, reports
    for module in (dashboard, inventory, planogram, pos, reports):
        app.register_blueprint(module.bp)

    from .seed import register_cli
    register_cli(app)
    return app
