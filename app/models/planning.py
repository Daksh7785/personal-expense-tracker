from decimal import Decimal

from app.extensions import db
from app.models.core import utc_now

BILL_TYPES = (
    "Electricity",
    "Water",
    "Internet",
    "Mobile recharge",
    "Rent",
    "Insurance",
    "Loan EMI",
    "Credit card bill",
    "Other",
)


class Budget(db.Model):
    __tablename__ = "budgets"
    __table_args__ = (
        db.Index("idx_budgets_user_period", "user_id", "budget_year", "budget_month"),
    )

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    category_id = db.Column(
        db.Integer, db.ForeignKey("categories.id", ondelete="CASCADE"), nullable=True
    )
    monthly_limit = db.Column(db.Numeric(14, 2), nullable=False)
    budget_month = db.Column(db.Integer, nullable=False)
    budget_year = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    user = db.relationship("User", back_populates="budgets")
    category = db.relationship("Category", back_populates="budgets")

    @property
    def limit_float(self) -> float:
        return float(self.monthly_limit or Decimal("0.00"))


class RecurringTransaction(db.Model):
    __tablename__ = "recurring_transactions"
    __table_args__ = (
        db.Index("idx_recurring_user_next", "user_id", "status", "next_run_date"),
    )

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    category_id = db.Column(
        db.Integer, db.ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False
    )
    wallet_id = db.Column(
        db.Integer, db.ForeignKey("wallets.id", ondelete="SET NULL"), nullable=True
    )
    title = db.Column(db.String(160), nullable=False)
    amount = db.Column(db.Numeric(14, 2), nullable=False)
    transaction_type = db.Column(
        db.Enum("income", "expense", name="recurring_type_enum"), nullable=False
    )
    payment_method = db.Column(db.String(50), nullable=False)
    frequency = db.Column(
        db.Enum("daily", "weekly", "monthly", "yearly", name="recurring_freq_enum"),
        nullable=False,
    )
    start_date = db.Column(db.Date, nullable=False)
    next_run_date = db.Column(db.Date, nullable=False)
    status = db.Column(
        db.Enum("active", "paused", name="recurring_status_enum"),
        nullable=False,
        default="active",
    )
    description = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    category = db.relationship("Category")
    wallet = db.relationship("Wallet")
    execution_logs = db.relationship(
        "RecurringExecutionLog",
        back_populates="recurring",
        cascade="all, delete-orphan",
        lazy="dynamic",
    )

    @property
    def amount_float(self) -> float:
        return float(self.amount or Decimal("0.00"))


class RecurringExecutionLog(db.Model):
    __tablename__ = "recurring_execution_logs"
    __table_args__ = (
        db.UniqueConstraint("idempotency_key", name="uq_recurring_exec_idempotency"),
        db.Index("idx_recurring_exec_user", "user_id", "executed_at"),
    )

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    recurring_id = db.Column(
        db.Integer,
        db.ForeignKey("recurring_transactions.id", ondelete="CASCADE"),
        nullable=False,
    )
    transaction_id = db.Column(
        db.Integer, db.ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True
    )
    scheduled_date = db.Column(db.Date, nullable=False)
    idempotency_key = db.Column(db.String(100), nullable=False)
    status = db.Column(db.String(30), nullable=False, default="success")
    executed_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    recurring = db.relationship("RecurringTransaction", back_populates="execution_logs")
    transaction = db.relationship("Transaction")


class Bill(db.Model):
    __tablename__ = "bills"
    __table_args__ = (db.Index("idx_bills_user_due", "user_id", "status", "due_date"),)

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    category_id = db.Column(
        db.Integer, db.ForeignKey("categories.id", ondelete="SET NULL"), nullable=True
    )
    wallet_id = db.Column(
        db.Integer, db.ForeignKey("wallets.id", ondelete="SET NULL"), nullable=True
    )
    bill_name = db.Column(db.String(160), nullable=False)
    bill_type = db.Column(db.String(60), nullable=False)
    amount = db.Column(db.Numeric(14, 2), nullable=False)
    due_date = db.Column(db.Date, nullable=False)
    reminder_date = db.Column(db.Date, nullable=True)
    is_emi = db.Column(db.Boolean, nullable=False, default=False)
    emi_total_months = db.Column(db.Integer, nullable=True)
    emi_paid_months = db.Column(db.Integer, nullable=False, default=0)
    status = db.Column(
        db.Enum("pending", "paid", name="bill_status_enum"),
        nullable=False,
        default="pending",
    )
    paid_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    category = db.relationship("Category")
    wallet = db.relationship("Wallet")
    payments = db.relationship(
        "BillPayment", back_populates="bill", cascade="all, delete-orphan", lazy="dynamic"
    )

    @property
    def amount_float(self) -> float:
        return float(self.amount or Decimal("0.00"))


class BillPayment(db.Model):
    __tablename__ = "bill_payments"
    __table_args__ = (db.Index("idx_bill_payments_user_date", "user_id", "payment_date"),)

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    bill_id = db.Column(
        db.Integer, db.ForeignKey("bills.id", ondelete="CASCADE"), nullable=False
    )
    wallet_id = db.Column(
        db.Integer, db.ForeignKey("wallets.id", ondelete="SET NULL"), nullable=True
    )
    transaction_id = db.Column(
        db.Integer, db.ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True
    )
    amount_paid = db.Column(db.Numeric(14, 2), nullable=False)
    payment_date = db.Column(db.Date, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    bill = db.relationship("Bill", back_populates="payments")
    wallet = db.relationship("Wallet")
    transaction = db.relationship("Transaction")


class Subscription(db.Model):
    __tablename__ = "subscriptions"
    __table_args__ = (
        db.Index("idx_subscriptions_user_renewal", "user_id", "status", "next_renewal_date"),
    )

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    wallet_id = db.Column(
        db.Integer, db.ForeignKey("wallets.id", ondelete="SET NULL"), nullable=True
    )
    name = db.Column(db.String(120), nullable=False)
    amount = db.Column(db.Numeric(14, 2), nullable=False)
    billing_frequency = db.Column(
        db.Enum("monthly", "yearly", name="sub_freq_enum"), nullable=False, default="monthly"
    )
    next_renewal_date = db.Column(db.Date, nullable=False)
    status = db.Column(
        db.Enum("active", "cancelled", name="sub_status_enum"),
        nullable=False,
        default="active",
    )
    category_name = db.Column(db.String(80), nullable=False, default="Subscriptions")
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    wallet = db.relationship("Wallet")

    @property
    def amount_float(self) -> float:
        return float(self.amount or Decimal("0.00"))

    @property
    def monthly_equivalent(self) -> float:
        val = self.amount_float
        return round(val / 12.0, 2) if self.billing_frequency == "yearly" else val
