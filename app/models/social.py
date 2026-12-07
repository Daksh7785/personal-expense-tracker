from decimal import Decimal

from app.extensions import db
from app.models.core import utc_now


class ExpenseGroup(db.Model):
    __tablename__ = "expense_groups"
    __table_args__ = (db.Index("idx_groups_user", "user_id"),)

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name = db.Column(db.String(140), nullable=False)
    description = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    members = db.relationship(
        "GroupMember", back_populates="group", cascade="all, delete-orphan", lazy="dynamic"
    )
    expenses = db.relationship(
        "SharedExpense", back_populates="group", cascade="all, delete-orphan", lazy="dynamic"
    )
    settlements = db.relationship(
        "Settlement", back_populates="group", cascade="all, delete-orphan", lazy="dynamic"
    )


class GroupMember(db.Model):
    __tablename__ = "group_members"
    __table_args__ = (db.Index("idx_group_members_gid", "group_id"),)

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    group_id = db.Column(
        db.Integer, db.ForeignKey("expense_groups.id", ondelete="CASCADE"), nullable=False
    )
    member_name = db.Column(db.String(120), nullable=False)
    member_email = db.Column(db.String(150), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    group = db.relationship("ExpenseGroup", back_populates="members")


class SharedExpense(db.Model):
    __tablename__ = "shared_expenses"
    __table_args__ = (db.Index("idx_shared_expenses_gid", "group_id", "expense_date"),)

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    group_id = db.Column(
        db.Integer, db.ForeignKey("expense_groups.id", ondelete="CASCADE"), nullable=False
    )
    paid_by_member_id = db.Column(
        db.Integer, db.ForeignKey("group_members.id", ondelete="CASCADE"), nullable=False
    )
    title = db.Column(db.String(160), nullable=False)
    total_amount = db.Column(db.Numeric(14, 2), nullable=False)
    split_method = db.Column(
        db.Enum("equal", "percentage", "custom", name="split_method_enum"),
        nullable=False,
        default="equal",
    )
    expense_date = db.Column(db.Date, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    group = db.relationship("ExpenseGroup", back_populates="expenses")
    paid_by = db.relationship("GroupMember", foreign_keys=[paid_by_member_id])
    splits = db.relationship(
        "ExpenseSplit", back_populates="shared_expense", cascade="all, delete-orphan", lazy="dynamic"
    )

    @property
    def total_float(self) -> float:
        return float(self.total_amount or Decimal("0.00"))


class ExpenseSplit(db.Model):
    __tablename__ = "expense_splits"
    __table_args__ = (db.Index("idx_expense_splits_eid", "shared_expense_id"),)

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    shared_expense_id = db.Column(
        db.Integer, db.ForeignKey("shared_expenses.id", ondelete="CASCADE"), nullable=False
    )
    member_id = db.Column(
        db.Integer, db.ForeignKey("group_members.id", ondelete="CASCADE"), nullable=False
    )
    owed_amount = db.Column(db.Numeric(14, 2), nullable=False)
    percentage = db.Column(db.Numeric(6, 2), nullable=True)
    is_settled = db.Column(db.Boolean, nullable=False, default=False)

    shared_expense = db.relationship("SharedExpense", back_populates="splits")
    member = db.relationship("GroupMember")

    @property
    def owed_float(self) -> float:
        return float(self.owed_amount or Decimal("0.00"))


class Settlement(db.Model):
    __tablename__ = "settlements"
    __table_args__ = (db.Index("idx_settlements_gid", "group_id", "settled_at"),)

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    group_id = db.Column(
        db.Integer, db.ForeignKey("expense_groups.id", ondelete="CASCADE"), nullable=False
    )
    from_member_id = db.Column(
        db.Integer, db.ForeignKey("group_members.id", ondelete="CASCADE"), nullable=False
    )
    to_member_id = db.Column(
        db.Integer, db.ForeignKey("group_members.id", ondelete="CASCADE"), nullable=False
    )
    amount = db.Column(db.Numeric(14, 2), nullable=False)
    settled_at = db.Column(db.Date, nullable=False)
    note = db.Column(db.String(255), nullable=True)

    group = db.relationship("ExpenseGroup", back_populates="settlements")
    from_member = db.relationship("GroupMember", foreign_keys=[from_member_id])
    to_member = db.relationship("GroupMember", foreign_keys=[to_member_id])

    @property
    def amount_float(self) -> float:
        return float(self.amount or Decimal("0.00"))
