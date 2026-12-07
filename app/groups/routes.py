from datetime import date
from decimal import Decimal

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.groups import groups_bp
from app.models import (
    ExpenseGroup,
    ExpenseSplit,
    GroupMember,
    Settlement,
    SharedExpense,
)
from app.utils import parse_iso_date, parse_non_negative_decimal, parse_positive_decimal


def compute_group_balances(group: ExpenseGroup) -> tuple[dict[int, dict], list[dict]]:
    """Compute net balance per member and simplified 'who owes whom' suggestions."""
    members = group.members.order_by(GroupMember.id.asc()).all()
    balances = {
        m.id: {"member": m, "paid": Decimal("0.00"), "owed": Decimal("0.00"), "net": Decimal("0.00")}
        for m in members
    }

    for exp in group.expenses.all():
        if exp.paid_by_member_id in balances:
            balances[exp.paid_by_member_id]["paid"] += Decimal(str(exp.total_amount))
        for sp in exp.splits.all():
            if sp.member_id in balances:
                balances[sp.member_id]["owed"] += Decimal(str(sp.owed_amount))

    for mid, info in balances.items():
        info["net"] = info["paid"] - info["owed"]

    # Apply recorded settlements (from_member pays to_member -> increases from_member net, decreases to_member net)
    for st in group.settlements.all():
        amt = Decimal(str(st.amount))
        if st.from_member_id in balances:
            balances[st.from_member_id]["net"] += amt
        if st.to_member_id in balances:
            balances[st.to_member_id]["net"] -= amt

    # Greedy settlement matching for clear "who owes whom" breakdown
    debtors = sorted(
        [{"member": v["member"], "amt": -v["net"]} for v in balances.values() if v["net"] < Decimal("-0.01")],
        key=lambda x: x["amt"],
        reverse=True,
    )
    creditors = sorted(
        [{"member": v["member"], "amt": v["net"]} for v in balances.values() if v["net"] > Decimal("0.01")],
        key=lambda x: x["amt"],
        reverse=True,
    )

    suggestions = []
    i, j = 0, 0
    while i < len(debtors) and j < len(creditors):
        d = debtors[i]
        c = creditors[j]
        pay = min(d["amt"], c["amt"]).quantize(Decimal("0.01"))
        if pay > Decimal("0.00"):
            suggestions.append({"from": d["member"], "to": c["member"], "amount": float(pay)})
        d["amt"] -= pay
        c["amt"] -= pay
        if d["amt"] <= Decimal("0.01"):
            i += 1
        if c["amt"] <= Decimal("0.01"):
            j += 1

    return balances, suggestions


@groups_bp.route("/")
@login_required
def index():
    groups = (
        ExpenseGroup.query.filter_by(user_id=current_user.id)
        .order_by(ExpenseGroup.created_at.desc())
        .all()
    )
    return render_template("groups.html", groups=groups)


@groups_bp.route("/create", methods=["POST"])
@login_required
def create_group():
    name = (request.form.get("name") or "").strip()
    desc = (request.form.get("description") or "").strip() or None
    if not name or len(name) > 140:
        flash("Group name is required.", "danger")
        return redirect(url_for("groups.index")), 400

    grp = ExpenseGroup(user_id=current_user.id, name=name, description=desc)
    db.session.add(grp)
    db.session.flush()

    # Automatically include the owner as the first participant
    db.session.add(
        GroupMember(
            user_id=current_user.id,
            group_id=grp.id,
            member_name=current_user.full_name,
            member_email=current_user.email,
        )
    )
    db.session.commit()
    flash(f"Expense group '{name}' created.", "success")
    return redirect(url_for("groups.detail", gid=grp.id))


@groups_bp.route("/<int:gid>")
@login_required
def detail(gid: int):
    group = ExpenseGroup.query.filter_by(id=gid, user_id=current_user.id).first()
    if not group:
        flash("Group not found.", "danger")
        return redirect(url_for("groups.index")), 404

    members = group.members.order_by(GroupMember.id.asc()).all()
    expenses = group.expenses.order_by(SharedExpense.expense_date.desc(), SharedExpense.id.desc()).all()
    settlements = group.settlements.order_by(Settlement.settled_at.desc(), Settlement.id.desc()).all()
    balances, suggestions = compute_group_balances(group)

    return render_template(
        "group_detail.html",
        group=group,
        members=members,
        expenses=expenses,
        settlements=settlements,
        balances=balances,
        suggestions=suggestions,
        today_iso=date.today().isoformat(),
    )


@groups_bp.route("/<int:gid>/members/add", methods=["POST"])
@login_required
def add_member(gid: int):
    group = ExpenseGroup.query.filter_by(id=gid, user_id=current_user.id).first()
    if not group:
        flash("Group not found.", "danger")
        return redirect(url_for("groups.index")), 404

    name = (request.form.get("member_name") or "").strip()
    email = (request.form.get("member_email") or "").strip() or None
    if not name or len(name) > 120:
        flash("Participant name is required.", "danger")
        return redirect(url_for("groups.detail", gid=gid)), 400

    db.session.add(
        GroupMember(
            user_id=current_user.id,
            group_id=group.id,
            member_name=name,
            member_email=email,
        )
    )
    db.session.commit()
    flash(f"Added participant '{name}'.", "success")
    return redirect(url_for("groups.detail", gid=gid))


@groups_bp.route("/<int:gid>/expenses/add", methods=["POST"])
@login_required
def add_shared_expense(gid: int):
    group = ExpenseGroup.query.filter_by(id=gid, user_id=current_user.id).first()
    if not group:
        flash("Group not found.", "danger")
        return redirect(url_for("groups.index")), 404

    title = (request.form.get("title") or "").strip()
    total_amount = parse_positive_decimal(request.form.get("total_amount"))
    payer_id_raw = (request.form.get("paid_by_member_id") or "").strip()
    split_method = (request.form.get("split_method") or "equal").strip().lower()
    exp_date = parse_iso_date(request.form.get("expense_date"), fallback=date.today())

    members = group.members.order_by(GroupMember.id.asc()).all()
    member_ids = {m.id for m in members}
    if (
        not title
        or total_amount is None
        or not payer_id_raw.isdigit()
        or int(payer_id_raw) not in member_ids
        or split_method not in ("equal", "percentage", "custom")
        or not members
        or exp_date is None
    ):
        flash("Invalid shared expense input.", "danger")
        return redirect(url_for("groups.detail", gid=gid)), 400

    splits_data = []
    if split_method == "equal":
        n = len(members)
        base_share = (total_amount / n).quantize(Decimal("0.01"))
        remainder = total_amount - (base_share * n)
        for idx, m in enumerate(members):
            owed = base_share + (remainder if idx == 0 else Decimal("0.00"))
            splits_data.append((m.id, owed, round(Decimal("100.00") / n, 2)))
    elif split_method == "percentage":
        total_pct = Decimal("0.00")
        running_amt = Decimal("0.00")
        temp = []
        for m in members:
            pct = parse_non_negative_decimal(request.form.get(f"split_pct_{m.id}"))
            if pct is None:
                flash("Invalid split percentage.", "danger")
                return redirect(url_for("groups.detail", gid=gid)), 400
            total_pct += pct
            temp.append((m.id, pct))
        if abs(total_pct - Decimal("100.00")) > Decimal("0.05"):
            flash(f"Split percentages must add up to 100% (got {total_pct}%).", "danger")
            return redirect(url_for("groups.detail", gid=gid)), 400
        for idx, (mid, pct) in enumerate(temp):
            if idx == len(temp) - 1:
                owed = total_amount - running_amt
            else:
                owed = (total_amount * pct / Decimal("100")).quantize(Decimal("0.01"))
                running_amt += owed
            splits_data.append((mid, owed, pct))
    else:  # custom
        total_custom = Decimal("0.00")
        for m in members:
            owed = parse_non_negative_decimal(request.form.get(f"split_amt_{m.id}"))
            if owed is None:
                flash("Invalid custom split amount.", "danger")
                return redirect(url_for("groups.detail", gid=gid)), 400
            total_custom += owed
            splits_data.append((m.id, owed, None))
        if abs(total_custom - total_amount) > Decimal("0.01"):
            flash(
                f"Custom split amounts ({total_custom}) must equal total expense ({total_amount}).",
                "danger",
            )
            return redirect(url_for("groups.detail", gid=gid)), 400

    shared = SharedExpense(
        user_id=current_user.id,
        group_id=group.id,
        paid_by_member_id=int(payer_id_raw),
        title=title[:160],
        total_amount=total_amount,
        split_method=split_method,
        expense_date=exp_date,
    )
    db.session.add(shared)
    db.session.flush()

    for mid, owed, pct in splits_data:
        db.session.add(
            ExpenseSplit(
                user_id=current_user.id,
                shared_expense_id=shared.id,
                member_id=mid,
                owed_amount=owed,
                percentage=pct,
            )
        )
    db.session.commit()
    flash(f"Shared expense '{title}' split across {len(members)} member(s).", "success")
    return redirect(url_for("groups.detail", gid=gid))


@groups_bp.route("/<int:gid>/settle", methods=["POST"])
@login_required
def record_settlement(gid: int):
    group = ExpenseGroup.query.filter_by(id=gid, user_id=current_user.id).first()
    if not group:
        flash("Group not found.", "danger")
        return redirect(url_for("groups.index")), 404

    from_id = request.form.get("from_member_id", "").strip()
    to_id = request.form.get("to_member_id", "").strip()
    amount = parse_positive_decimal(request.form.get("amount"))
    s_date = parse_iso_date(request.form.get("settled_at"), fallback=date.today())
    note = (request.form.get("note") or "").strip() or None

    member_ids = {m.id for m in group.members.all()}
    if (
        not from_id.isdigit()
        or not to_id.isdigit()
        or from_id == to_id
        or int(from_id) not in member_ids
        or int(to_id) not in member_ids
        or amount is None
        or s_date is None
    ):
        flash("Select two different group members and a positive settlement amount.", "danger")
        return redirect(url_for("groups.detail", gid=gid)), 400

    db.session.add(
        Settlement(
            user_id=current_user.id,
            group_id=group.id,
            from_member_id=int(from_id),
            to_member_id=int(to_id),
            amount=amount,
            settled_at=s_date,
            note=note,
        )
    )
    db.session.commit()
    flash("Settlement recorded.", "success")
    return redirect(url_for("groups.detail", gid=gid))


@groups_bp.route("/<int:gid>/delete", methods=["POST"])
@login_required
def delete_group(gid: int):
    group = ExpenseGroup.query.filter_by(id=gid, user_id=current_user.id).first()
    if not group:
        flash("Group not found.", "danger")
        return redirect(url_for("groups.index")), 404
    db.session.delete(group)
    db.session.commit()
    flash("Expense group deleted.", "info")
    return redirect(url_for("groups.index"))
