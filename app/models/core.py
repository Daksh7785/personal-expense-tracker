import math
from datetime import datetime, timezone
from decimal import Decimal

from flask_login import UserMixin
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db

DEFAULT_INCOME_CATEGORIES = (
    "Salary",
    "Freelancing",
    "Business",
    "Investments",
    "Rental Income",
    "Interest",
    "Gifts",
    "Other",
)

DEFAULT_EXPENSE_CATEGORIES = (
    "Food",
    "Shopping",
    "Transportation",
    "Education",
    "Healthcare",
    "Entertainment",
    "Rent",
    "Electricity",
    "Internet",
    "Travel",
    "Groceries",
    "Bills",
    "Personal",
    "Other",
)

WALLET_TYPES = (
    "Cash",
    "Savings Bank Account",
    "Current Bank Account",
    "UPI",
    "Credit Card",
    "Digital Wallet",
)

PAYMENT_METHODS = (
    "UPI",
    "Debit Card",
    "Credit Card",
    "Bank Transfer",
    "Net Banking",
    "Cash",
    "Wallet",
    "Other",
)

SUPPORTED_CURRENCIES = ("INR", "USD", "EUR", "GBP", "AED")

CURRENCY_SYMBOLS = {
    "INR": "₹",
    "USD": "$",
    "EUR": "€",
    "GBP": "£",
    "AED": "د.إ ",
}


def utc_now() -> datetime:
    """Return naive UTC timestamp compatible with MySQL DATETIME."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(150), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    failed_login_attempts = db.Column(db.Integer, nullable=False, default=0)
    locked_until = db.Column(db.DateTime, nullable=True)
    last_login_at = db.Column(db.DateTime, nullable=True)
    session_version = db.Column(db.Integer, nullable=False, default=1)
    reset_token_hash = db.Column(db.String(128), nullable=True)
    reset_token_expires_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    settings = db.relationship(
        "UserSettings", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    categories = db.relationship(
        "Category", back_populates="user", cascade="all, delete-orphan", lazy="dynamic"
    )
    wallets = db.relationship(
        "Wallet", back_populates="user", cascade="all, delete-orphan", lazy="dynamic"
    )
    transactions = db.relationship(
        "Transaction", back_populates="user", cascade="all, delete-orphan", lazy="dynamic"
    )
    budgets = db.relationship(
        "Budget", back_populates="user", cascade="all, delete-orphan", lazy="dynamic"
    )
    savings_goals = db.relationship(
        "SavingsGoal", back_populates="user", cascade="all, delete-orphan", lazy="dynamic"
    )

    def get_id(self) -> str:
        return f"{self.id}:{self.session_version}"

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    def is_locked(self) -> bool:
        if not self.locked_until:
            return False
        return utc_now() < self.locked_until

    def remaining_lock_minutes(self) -> int:
        if not self.locked_until:
            return 0
        diff = (self.locked_until - utc_now()).total_seconds()
        return max(1, math.ceil(diff / 60)) if diff > 0 else 0


class UserSettings(db.Model):
    __tablename__ = "user_settings"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    preferred_currency = db.Column(db.String(10), nullable=False, default="INR")
    date_format = db.Column(db.String(20), nullable=False, default="%d %b %Y")
    theme = db.Column(db.String(10), nullable=False, default="light")
    email_alerts = db.Column(db.Boolean, nullable=False, default=True)
    budget_alerts = db.Column(db.Boolean, nullable=False, default=True)
    bill_reminders = db.Column(db.Boolean, nullable=False, default=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=utc_now, onupdate=utc_now)

    user = db.relationship("User", back_populates="settings")


class Category(db.Model):
    __tablename__ = "categories"
    __table_args__ = (
        db.UniqueConstraint("user_id", "name", "type", name="uq_categories_user_name_type"),
        db.Index("idx_categories_user_type", "user_id", "type"),
    )

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name = db.Column(db.String(80), nullable=False)
    type = db.Column(db.Enum("income", "expense", name="category_type_enum"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    user = db.relationship("User", back_populates="categories")
    transactions = db.relationship("Transaction", back_populates="category", lazy="dynamic")
    budgets = db.relationship(
        "Budget", back_populates="category", cascade="all, delete-orphan", lazy="dynamic"
    )


class CategoryRule(db.Model):
    __tablename__ = "category_rules"
    __table_args__ = (
        db.UniqueConstraint("user_id", "keyword", name="uq_category_rules_user_kw"),
    )

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    keyword = db.Column(db.String(80), nullable=False)
    category_id = db.Column(
        db.Integer, db.ForeignKey("categories.id", ondelete="CASCADE"), nullable=False
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    category = db.relationship("Category")


class Wallet(db.Model):
    __tablename__ = "wallets"
    __table_args__ = (db.Index("idx_wallets_user", "user_id"),)

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name = db.Column(db.String(100), nullable=False)
    wallet_type = db.Column(db.String(50), nullable=False)
    balance = db.Column(db.Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    initial_balance = db.Column(db.Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    credit_limit = db.Column(db.Numeric(14, 2), nullable=True)
    allow_negative = db.Column(db.Boolean, nullable=False, default=False)
    currency = db.Column(db.String(10), nullable=False, default="INR")
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    user = db.relationship("User", back_populates="wallets")
    transactions = db.relationship("Transaction", back_populates="wallet", lazy="dynamic")

    @property
    def balance_float(self) -> float:
        return float(self.balance or Decimal("0.00"))

    @property
    def is_credit_card(self) -> bool:
        return self.wallet_type == "Credit Card"


class WalletTransfer(db.Model):
    __tablename__ = "wallet_transfers"
    __table_args__ = (db.Index("idx_wallet_transfers_user_date", "user_id", "transfer_date"),)

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    from_wallet_id = db.Column(
        db.Integer, db.ForeignKey("wallets.id", ondelete="CASCADE"), nullable=False
    )
    to_wallet_id = db.Column(
        db.Integer, db.ForeignKey("wallets.id", ondelete="CASCADE"), nullable=False
    )
    amount = db.Column(db.Numeric(14, 2), nullable=False)
    transfer_date = db.Column(db.Date, nullable=False)
    note = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    from_wallet = db.relationship("Wallet", foreign_keys=[from_wallet_id])
    to_wallet = db.relationship("Wallet", foreign_keys=[to_wallet_id])

    @property
    def amount_float(self) -> float:
        return float(self.amount or Decimal("0.00"))


class Transaction(db.Model):
    __tablename__ = "transactions"
    __table_args__ = (
        db.Index("idx_transactions_user_date", "user_id", "transaction_date"),
        db.Index("idx_transactions_user_type", "user_id", "transaction_type"),
        db.Index("idx_transactions_user_category", "user_id", "category_id"),
        db.Index("idx_transactions_user_wallet", "user_id", "wallet_id"),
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
    currency = db.Column(db.String(10), nullable=False, default="INR")
    original_amount = db.Column(db.Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    exchange_rate = db.Column(db.Numeric(12, 6), nullable=False, default=Decimal("1.000000"))
    transaction_type = db.Column(
        db.Enum("income", "expense", name="transaction_type_enum"), nullable=False
    )
    payment_method = db.Column(db.String(50), nullable=False)
    transaction_date = db.Column(db.Date, nullable=False)
    description = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    updated_at = db.Column(db.DateTime, nullable=False, default=utc_now, onupdate=utc_now)

    user = db.relationship("User", back_populates="transactions")
    category = db.relationship("Category", back_populates="transactions")
    wallet = db.relationship("Wallet", back_populates="transactions")
    receipts = db.relationship(
        "Receipt", back_populates="transaction", cascade="all, delete-orphan", lazy="dynamic"
    )

    @property
    def amount_float(self) -> float:
        return float(self.amount or Decimal("0.00"))


class Receipt(db.Model):
    __tablename__ = "receipts"
    __table_args__ = (db.Index("idx_receipts_user_tx", "user_id", "transaction_id"),)

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    transaction_id = db.Column(
        db.Integer, db.ForeignKey("transactions.id", ondelete="CASCADE"), nullable=True
    )
    original_filename = db.Column(db.String(255), nullable=False)
    stored_filename = db.Column(db.String(255), nullable=False, unique=True)
    mime_type = db.Column(db.String(100), nullable=False)
    file_size = db.Column(db.Integer, nullable=False)
    uploaded_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    transaction = db.relationship("Transaction", back_populates="receipts")


def seed_user_defaults(user_id: int) -> None:
    """Seed default categories, initial Cash wallet, and user settings for a new user."""
    if Category.query.filter_by(user_id=user_id).count() == 0:
        for name in DEFAULT_EXPENSE_CATEGORIES:
            db.session.add(Category(user_id=user_id, name=name, type="expense"))
        for name in DEFAULT_INCOME_CATEGORIES:
            db.session.add(Category(user_id=user_id, name=name, type="income"))

    if Wallet.query.filter_by(user_id=user_id).count() == 0:
        db.session.add(
            Wallet(
                user_id=user_id,
                name="Primary Cash",
                wallet_type="Cash",
                balance=Decimal("0.00"),
                initial_balance=Decimal("0.00"),
                allow_negative=False,
                currency="INR",
            )
        )

    if UserSettings.query.filter_by(user_id=user_id).count() == 0:
        db.session.add(UserSettings(user_id=user_id))

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()


def seed_default_categories(user_id: int) -> None:
    """Backward-compatible wrapper."""
    seed_user_defaults(user_id)
