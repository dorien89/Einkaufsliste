import os
from datetime import timedelta
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate

db = SQLAlchemy()
migrate = Migrate()

def create_app(data_dir=None):
    app = Flask(__name__)
    
    # Absoluten Pfad zur Datenbank erstellen
    basedir = os.path.abspath(os.path.dirname(os.path.dirname(__file__)))
    data_dir = data_dir or os.path.join(basedir, 'database')
    db_path = os.path.join(data_dir, 'einkaufsliste.db')
    
    app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{db_path}'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

    from app.auth import bp as auth_bp, load_secret_key
    app.config['DATA_DIR'] = data_dir
    app.config['SECRET_KEY'] = load_secret_key(data_dir)
    app.config['SESSION_COOKIE_NAME'] = 'einkaufsliste_session'
    app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'   # schützt vor CSRF
    app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=365)
   
    db.init_app(app)
    migrate.init_app(app, db)
   
    # Blueprints importieren und registrieren
    from app.routes.main_routes import bp as main_bp
    from app.routes.recipe_routes import bp as recipe_bp
    from app.routes.api_routes import bp as api_bp
    from app.routes.kiosk_routes import bp as kiosk_bp
    from app.routes.shopping_routes import bp as shopping_bp
    from app.routes.data_routes import bp as data_bp
    from app.routes.bring_routes import bp as bring_bp
    from app.routes.auto_week_routes import bp as auto_week_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(recipe_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(kiosk_bp)
    app.register_blueprint(shopping_bp)
    app.register_blueprint(data_bp)
    app.register_blueprint(bring_bp)
    app.register_blueprint(auto_week_bp)

    from app.models.store import SHOP_CATEGORIES
    app.jinja_env.globals['shop_categories'] = SHOP_CATEGORIES

    with app.app_context():
        from app.models.week_plan import WeekPlan                         # ensure Alembic & create_all see it
        from app.models.settings import Settings                          # ensure Alembic & create_all see it
        from app.models.manual_shopping_item import ManualShoppingItem    # ensure Alembic & create_all see it
        from app.models.shopping_check import ShoppingCheck               # ensure Alembic & create_all see it
        from app.models.store import Store                                # ensure Alembic & create_all see it
        from app.models.recipe_tag import RecipeTag, AppValue             # ensure Alembic & create_all see it
        db.create_all()
        Store.seed()
        from app.models.recipe import Recipe
        if Recipe.query.count() == 0:
            import sys
            sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
            from populate_db import populate_database
            populate_database()
        from app.services.tag_service import setup_once
        setup_once()

    return app