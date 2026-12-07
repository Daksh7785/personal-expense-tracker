from decimal import Decimal

from app.extensions import db
from app.models.core import utc_now


class SavingsGoal(db.Model):
    __tablename__ = "savings_goals"
    __table_args__ = (db.Index("idx_savings_user_deadline", "user_id", "deadline"),)

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    title = db.Column(db.String(160), nullable=False)
    goal_category = db.Column(db.String(80), nullable=False, default="General")
    target_amount = db.Column(db.Numeric(14, 2), nullable=False)
    current_amount = db.Column(db.Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    deadline = db.Column(db.Date, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    user = db.relationship("User", back_populates="savings_goals")

    @property
    def target_float(self) -> float:
        return float(self.target_amount or Decimal("0.00"))

    @property
    def current_float(self) -> float:
        return float(self.current_amount or Decimal("0.00"))

    @property
    def remaining_float(self) -> float:
        return round(max(self.target_float - self.current_float, 0.0), 2)

    @property
    def completion_percentage(self) -> float:
        if not self.target_amount or self.target_amount <= 0:
            return 0.0
        pct = float(self.current_amount / self.target_amount * 100)
        return round(min(pct, 100.0), 1)


class SavingsChallenge(db.Model):
    __tablename__ = "savings_challenges"
    __table_args__ = (db.Index("idx_challenges_user_status", "user_id", "status"),)

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    title = db.Column(db.String(160), nullable=False)
    challenge_type = db.Column(db.String(40), nullable=False)
    target_amount = db.Column(db.Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    target_days = db.Column(db.Integer, nullable=False, default=30)
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=False)
    status = db.Column(
        db.Enum("active", "completed", "failed", name="challenge_status_enum"),
        nullable=False,
        default="active",
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    progress_entries = db.relationship(
        "ChallengeProgress",
        back_populates="challenge",
        cascade="all, delete-orphan",
        lazy="dynamic",
    )

    @property
    def target_float(self) -> float:
        return float(self.target_amount or Decimal("0.00"))


class ChallengeProgress(db.Model):
    __tablename__ = "challenge_progress"
    __table_args__ = (db.Index("idx_challenge_progress_cid", "challenge_id", "progress_date"),)

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    challenge_id = db.Column(
        db.Integer, db.ForeignKey("savings_challenges.id", ondelete="CASCADE"), nullable=False
    )
    progress_date = db.Column(db.Date, nullable=False)
    amount_saved = db.Column(db.Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    note = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    challenge = db.relationship("SavingsChallenge", back_populates="progress_entries")


class UserBadge(db.Model):
    __tablename__ = "user_badges"
    __table_args__ = (
        db.UniqueConstraint("user_id", "badge_key", name="uq_user_badges_key"),
    )

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    badge_key = db.Column(db.String(60), nullable=False)
    badge_name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.String(255), nullable=True)
    earned_at = db.Column(db.DateTime, nullable=False, default=utc_now)


class Asset(db.Model):
    __tablename__ = "assets"
    __table_args__ = (db.Index("idx_assets_user", "user_id"),)

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name = db.Column(db.String(140), nullable=False)
    asset_type = db.Column(db.String(60), nullable=False)
    value = db.Column(db.Numeric(14, 2), nullable=False)
    valuation_date = db.Column(db.Date, nullable=False)
    notes = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    @property
    def value_float(self) -> float:
        return float(self.value or Decimal("0.00"))


class Liability(db.Model):
    __tablename__ = "liabilities"
    __table_args__ = (db.Index("idx_liabilities_user", "user_id"),)

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name = db.Column(db.String(140), nullable=False)
    liability_type = db.Column(db.String(60), nullable=False)
    amount = db.Column(db.Numeric(14, 2), nullable=False)
    due_date = db.Column(db.Date, nullable=True)
    notes = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    @property
    def amount_float(self) -> float:
        return float(self.amount or Decimal("0.00"))


class Loan(db.Model):
    __tablename__ = "loans"
    __table_args__ = (db.Index("idx_loans_user_dir", "user_id", "loan_direction", "status"),)

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    person_or_institution = db.Column(db.String(160), nullable=False)
    loan_direction = db.Column(
        db.Enum("borrowed", "lent", name="loan_dir_enum"), nullable=False
    )
    principal_amount = db.Column(db.Numeric(14, 2), nullable=False)
    outstanding_amount = db.Column(db.Numeric(14, 2), nullable=False)
    interest_rate = db.Column(db.Numeric(5, 2), nullable=False, default=Decimal("0.00"))
    due_date = db.Column(db.Date, nullable=True)
    status = db.Column(
        db.Enum("active", "paid", name="loan_status_enum"), nullable=False, default="active"
    )
    notes = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    payments = db.relationship(
        "LoanPayment", back_populates="loan", cascade="all, delete-orphan", lazy="dynamic"
    )

    @property
    def principal_float(self) -> float:
        return float(self.principal_amount or Decimal("0.00"))

    @property
    def outstanding_float(self) -> float:
        return float(self.outstanding_amount or Decimal("0.00"))


class LoanPayment(db.Model):
    __tablename__ = "loan_payments"
    __table_args__ = (db.Index("idx_loan_payments_loan", "loan_id", "payment_date"),)

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    loan_id = db.Column(
        db.Integer, db.ForeignKey("loans.id", ondelete="CASCADE"), nullable=False
    )
    amount = db.Column(db.Numeric(14, 2), nullable=False)
    payment_date = db.Column(db.Date, nullable=False)
    note = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    loan = db.relationship("Loan", back_populates="payments")

    @property
    def amount_float(self) -> float:
        return float(self.amount or Decimal("0.00"))
