import os

from flask import Flask, render_template
from flask_login import current_user

from app.extensions import csrf, db, login_manager, migrate
from app.models import Notification, User
from app.utils import format_date_pref, format_inr, generate_submission_token
from config import Config


def create_app(config_class=Config) -> Flask:
    """Application factory for SpendWise."""
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)

    @login_manager.user_loader
    def load_user(user_token: str):
        if not user_token:
            return None
        uid_str, _, ver_str = user_token.partition(":")
        if not uid_str.isdigit():
            return None
        user = db.session.get(User, int(uid_str))
        if not user:
            return None
        if ver_str:
            if not ver_str.isdigit() or user.session_version != int(ver_str):
                return None
        return user

    app.jinja_env.filters["inr"] = format_inr
    app.jinja_env.filters["fdate"] = format_date_pref
    app.jinja_env.globals["submission_token"] = generate_submission_token

    @app.context_processor
    def inject_global_ui():
        unread_count = 0
        if current_user and current_user.is_authenticated:
            unread_count = Notification.query.filter_by(
                user_id=current_user.id, is_read=False
            ).count()
        return {"unread_notifications_count": unread_count}

    from app.ai_assistant import ai_bp
    from app.alerts import alerts_bp
    from app.analytics import analytics_bp
    from app.assets import assets_bp
    from app.auth import auth_bp
    from app.bills import bills_bp
    from app.budgets import budgets_bp
    from app.calendar import calendar_bp
    from app.dashboard import dashboard_bp
    from app.debts import debts_bp
    from app.groups import groups_bp
    from app.predictions import predictions_bp
    from app.receipts import receipts_bp
    from app.recurring import recurring_bp
    from app.reports import reports_bp
    from app.savings import savings_bp
    from app.subscriptions import subscriptions_bp
    from app.transactions import transactions_bp
    from app.wallets import wallets_bp

    for bp in (
        auth_bp,
        dashboard_bp,
        transactions_bp,
        wallets_bp,
        budgets_bp,
        recurring_bp,
        bills_bp,
        receipts_bp,
        savings_bp,
        analytics_bp,
        calendar_bp,
        assets_bp,
        debts_bp,
        groups_bp,
        ai_bp,
        predictions_bp,
        alerts_bp,
        reports_bp,
        subscriptions_bp,
    ):
        app.register_blueprint(bp)

    @app.errorhandler(404)
    def not_found(_err):
        return render_template("error.html", code=404, message="Page not found."), 404

    @app.errorhandler(413)
    def too_large(_err):
        return (
            render_template(
                "error.html",
                code=413,
                message="Uploaded file exceeds the 5 MB limit.",
            ),
            413,
        )

    @app.errorhandler(500)
    def server_error(_err):
        db.session.rollback()
        return (
            render_template(
                "error.html",
                code=500,
                message="An unexpected server error occurred.",
            ),
            500,
        )

    return app
