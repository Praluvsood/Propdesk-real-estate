import json
from pathlib import Path

from flask import Flask, render_template
from sqlalchemy import event

from .config import Config
from .extensions import csrf, db


def create_app(config_object=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(Config)
    if config_object:
        if isinstance(config_object, dict):
            app.config.from_mapping(config_object)
        else:
            app.config.from_object(config_object)
    db.init_app(app)
    # Import models so Flask-SQLAlchemy knows every table before create_all().
    from . import models  # noqa: F401

    if app.config["SQLALCHEMY_DATABASE_URI"].startswith("sqlite:"):
        with app.app_context():
            @event.listens_for(db.engine, "connect")
            def enable_sqlite_foreign_keys(connection, _record):
                cursor = connection.cursor()
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.close()

    csrf.init_app(app)

    @app.get("/health")
    def health():
        return {"status": "ok", "application": "PropDesk"}

    @app.get("/about")
    def about():
        results_path = Path(app.root_path).parent / "docs" / "model_results.json"
        with results_path.open(encoding="utf-8") as results_file:
            pricing_results = json.load(results_file)
        return render_template("about.html", title="About", active="About", pricing_results=pricing_results)

    from .routes.listings import listings_bp
    from .routes.requirements import requirements_bp
    from .routes.enquiries import enquiries_bp
    from .routes.rentals import rentals_bp
    from .routes.dashboard import dashboard_bp
    from .routes.pricing import pricing_bp
    from .routes.ai import ai_bp
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(listings_bp)
    app.register_blueprint(requirements_bp)
    app.register_blueprint(enquiries_bp)
    app.register_blueprint(rentals_bp)
    app.register_blueprint(pricing_bp)
    app.register_blueprint(ai_bp)

    if app.config.get("AUTO_SEED"):
        with app.app_context():
            db.create_all()
            from .models import Property
            if db.session.query(Property.id).first() is None:
                from .seed import seed_database
                seed_database(app=app)

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("error.html", title="Page not found", active="", message="The page you requested could not be found."), 404

    @app.errorhandler(500)
    def server_error(_error):
        return render_template("error.html", title="Server error", active="", message="PropDesk could not complete that request."), 500

    from .seed import LOCALITIES
    app.context_processor(lambda: {"localities": list(LOCALITIES)})

    return app
