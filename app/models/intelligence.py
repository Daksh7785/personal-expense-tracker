from app.extensions import db
from app.models.core import utc_now


class FinancialAlert(db.Model):
    __tablename__ = "financial_alerts"
    __table_args__ = (
        db.UniqueConstraint("user_id", "alert_key", name="uq_financial_alerts_user_key"),
        db.Index("idx_financial_alerts_user", "user_id", "is_dismissed", "created_at"),
    )

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    alert_type = db.Column(db.String(50), nullable=False)
    category_id = db.Column(
        db.Integer, db.ForeignKey("categories.id", ondelete="SET NULL"), nullable=True
    )
    title = db.Column(db.String(160), nullable=False)
    message = db.Column(db.String(500), nullable=False)
    severity = db.Column(db.String(20), nullable=False, default="warning")
    alert_key = db.Column(db.String(120), nullable=False)
    is_dismissed = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    category = db.relationship("Category")


class FinancialHealthScore(db.Model):
    __tablename__ = "financial_health_scores"
    __table_args__ = (db.Index("idx_health_scores_user", "user_id", "computed_at"),)

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    overall_score = db.Column(db.Integer, nullable=False)
    savings_score = db.Column(db.Integer, nullable=False)
    budget_score = db.Column(db.Integer, nullable=False)
    consistency_score = db.Column(db.Integer, nullable=False)
    debt_score = db.Column(db.Integer, nullable=False)
    emergency_score = db.Column(db.Integer, nullable=False)
    computed_at = db.Column(db.DateTime, nullable=False, default=utc_now)


class ChatHistory(db.Model):
    __tablename__ = "chat_history"
    __table_args__ = (db.Index("idx_chat_history_user", "user_id", "created_at"),)

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    role = db.Column(db.Enum("user", "assistant", name="chat_role_enum"), nullable=False)
    message = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)


class Notification(db.Model):
    __tablename__ = "notifications"
    __table_args__ = (db.Index("idx_notifications_user", "user_id", "is_read", "created_at"),)

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    title = db.Column(db.String(160), nullable=False)
    message = db.Column(db.String(500), nullable=False)
    category = db.Column(db.String(40), nullable=False, default="system")
    is_read = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
