import csv
import io
import json
import urllib.error
import urllib.request
from datetime import date
from decimal import Decimal

from flask import (
    Response,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import or_

from app.extensions import db
from app.intelligence_engine import (
    evaluate_unusual_spending,
    learn_category_rule,
    suggest_category_for_title,
)
from app.models import (
    PAYMENT_METHODS,
    SUPPORTED_CURRENCIES,
    Category,
    Transaction,
    Wallet,
)
from app.receipts.routes import save_receipt_file
from app.transactions import transactions_bp
from app.utils import (
    apply_wallet_delta,
    consume_submission_token,
    parse_iso_date,
    parse_positive_decimal,
)


def _safe_csv_cell(value) -> str:
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def _build_filtered_query(user_id: int, args, forced_type: str | None = None):
    query = Transaction.query.join(Category, Transaction.category_id == Category.id).filter(
        Transaction.user_id == user_id
    )

    tx_type = forced_type or args.get("type", "").strip().lower()
    if tx_type in ("income", "expense"):
        query = query.filter(Transaction.transaction_type == tx_type)

    category_id = args.get("category_id", "").strip()
    if category_id.isdigit():
        query = query.filter(Transaction.category_id == int(category_id))

    wallet_id = args.get("wallet_id", "").strip()
    if wallet_id.isdigit():
        query = query.filter(Transaction.wallet_id == int(wallet_id))

    payment_method = args.get("payment_method", "").strip()
    if payment_method:
        query = query.filter(Transaction.payment_method == payment_method)

    start_date = parse_iso_date(args.get("start_date"))
    if start_date:
        query = query.filter(Transaction.transaction_date >= start_date)

    end_date = parse_iso_date(args.get("end_date"))
    if end_date:
        query = query.filter(Transaction.transaction_date <= end_date)

    search = args.get("q", "").strip()
    if search:
        pattern = f"%{search}%"
        query = query.filter(
            or_(
                Transaction.title.ilike(pattern),
                Transaction.description.ilike(pattern),
                Category.name.ilike(pattern),
                Transaction.payment_method.ilike(pattern),
            )
        )

    sort = args.get("sort", "date_desc").strip()
    sort_map = {
        "date_desc": (Transaction.transaction_date.desc(), Transaction.id.desc()),
        "date_asc": (Transaction.transaction_date.asc(), Transaction.id.asc()),
        "amount_desc": (Transaction.amount.desc(), Transaction.transaction_date.desc()),
        "amount_asc": (Transaction.amount.asc(), Transaction.transaction_date.desc()),
    }
    order_cols = sort_map.get(sort, sort_map["date_desc"])
    query = query.order_by(*order_cols)
    return query, {
        "q": search,
        "type": tx_type,
        "category_id": int(category_id) if category_id.isdigit() else "",
        "wallet_id": int(wallet_id) if wallet_id.isdigit() else "",
        "payment_method": payment_method,
        "start_date": start_date.isoformat() if start_date else "",
        "end_date": end_date.isoformat() if end_date else "",
        "sort": sort if sort in sort_map else "date_desc",
    }


def _render_ledger_page(forced_type: str | None = None, page_title: str = "Transaction History"):
    page = max(request.args.get("page", 1, type=int), 1)
    per_page = current_app.config.get("ITEMS_PER_PAGE", 10)

    filtered_query, filters = _build_filtered_query(
        current_user.id, request.args, forced_type=forced_type
    )
    all_matching = filtered_query.all()
    total_income = round(
        sum(t.amount_float for t in all_matching if t.transaction_type == "income"), 2
    )
    total_expense = round(
        sum(t.amount_float for t in all_matching if t.transaction_type == "expense"), 2
    )

    pagination = filtered_query.paginate(page=page, per_page=per_page, error_out=False)

    cat_query = Category.query.filter_by(user_id=current_user.id)
    if forced_type in ("income", "expense"):
        cat_query = cat_query.filter_by(type=forced_type)
    categories = cat_query.order_by(Category.type.asc(), Category.name.asc()).all()

    all_categories = (
        Category.query.filter_by(user_id=current_user.id)
        .order_by(Category.name.asc())
        .all()
    )
    wallets = (
        Wallet.query.filter_by(user_id=current_user.id)
        .order_by(Wallet.name.asc())
        .all()
    )
    base_currency = (
        current_user.settings.preferred_currency if current_user.settings else "INR"
    )

    return render_template(
        "transactions.html",
        transactions=pagination.items,
        pagination=pagination,
        filters=filters,
        forced_type=forced_type,
        page_title=page_title,
        categories=categories,
        all_categories=all_categories,
        wallets=wallets,
        payment_methods=PAYMENT_METHODS,
        currencies=SUPPORTED_CURRENCIES,
        base_currency=base_currency,
        total_income=total_income,
        total_expense=total_expense,
        net_total=round(total_income - total_expense, 2),
        total_count=len(all_matching),
        today_iso=date.today().isoformat(),
    )


@transactions_bp.route("/")
@login_required
def list_transactions():
    return _render_ledger_page(forced_type=None, page_title="Transaction History")


@transactions_bp.route("/income")
@login_required
def list_income():
    return _render_ledger_page(forced_type="income", page_title="Income Management")


@transactions_bp.route("/expenses")
@login_required
def list_expenses():
    return _render_ledger_page(forced_type="expense", page_title="Expense Management")


@transactions_bp.route("/api/suggest-category")
@login_required
def api_suggest_category():
    title = request.args.get("title", "")
    tx_type = request.args.get("type", "expense").strip().lower()
    if tx_type not in ("income", "expense"):
        tx_type = "expense"
    suggestion = suggest_category_for_title(current_user.id, title, tx_type)
    return jsonify({"suggestion": suggestion})


@transactions_bp.route("/api/exchange-rate")
@login_required
def api_exchange_rate():
    src = request.args.get("from", "INR").strip().upper()
    dst = request.args.get("to", "INR").strip().upper()
    if src == dst:
        return jsonify({"configured": True, "rate": "1.000000"})

    api_url = current_app.config.get("EXCHANGE_RATE_API_URL", "")
    if not api_url:
        return jsonify(
            {
                "configured": False,
                "message": "External exchange-rate API is not configured. Enter conversion rate manually.",
            }
        )
    try:
        url = f"{api_url.rstrip('/')}?from={src}&to={dst}"
        with urllib.request.urlopen(url, timeout=8) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            rate = payload.get("rate") or payload.get("rates", {}).get(dst)
            if rate:
                return jsonify({"configured": True, "rate": str(rate)})
    except (urllib.error.URLError, ValueError, KeyError, TimeoutError):
        pass
    return jsonify(
        {
            "configured": False,
            "message": "Unable to fetch live rate. Please enter conversion rate manually.",
        }
    )


def _validate_transaction_payload(form_data, user_id: int):
    errors = []
    title = (form_data.get("title") or "").strip()
    if not title or len(title) > 160:
        errors.append("Title is required and must be under 160 characters.")

    tx_type = (form_data.get("transaction_type") or "").strip().lower()
    if tx_type not in ("income", "expense"):
        errors.append("Transaction type must be income or expense.")

    original_amount = parse_positive_decimal(form_data.get("amount"))
    if original_amount is None:
        errors.append("Amount must be a positive number.")

    base_currency = (
        current_user.settings.preferred_currency if current_user.settings else "INR"
    )
    currency = (form_data.get("currency") or base_currency).strip().upper()
    if currency not in SUPPORTED_CURRENCIES:
        currency = base_currency

    rate_raw = (form_data.get("exchange_rate") or "").strip()
    if currency == base_currency:
        exchange_rate = Decimal("1.000000")
    else:
        parsed_rate = parse_positive_decimal(rate_raw) if rate_raw else None
        if parsed_rate is None:
            errors.append(
                f"Exchange rate to {base_currency} is required for {currency} transactions."
            )
            exchange_rate = Decimal("1.000000")
        else:
            exchange_rate = parsed_rate.quantize(Decimal("0.000001"))

    converted_amount = (
        (original_amount * exchange_rate).quantize(Decimal("0.01"))
        if original_amount is not None
        else None
    )

    cat_raw = (form_data.get("category_id") or "").strip()
    category = None
    if not cat_raw.isdigit():
        errors.append("Please choose a valid category.")
    else:
        category = Category.query.filter_by(id=int(cat_raw), user_id=user_id).first()
        if not category:
            errors.append("Selected category was not found.")
        elif tx_type in ("income", "expense") and category.type != tx_type:
            errors.append("Selected category does not match the transaction type.")

    wallet_raw = (form_data.get("wallet_id") or "").strip()
    wallet = None
    if wallet_raw:
        if not wallet_raw.isdigit():
            errors.append("Invalid wallet selected.")
        else:
            wallet = Wallet.query.filter_by(id=int(wallet_raw), user_id=user_id).first()
            if not wallet:
                errors.append("Selected wallet was not found.")

    payment_method = (form_data.get("payment_method") or "").strip()
    if not payment_method or len(payment_method) > 50:
        errors.append("Payment method is required.")

    tx_date = parse_iso_date(form_data.get("transaction_date"))
    if tx_date is None:
        errors.append("Please enter a valid transaction date.")

    description = (form_data.get("description") or "").strip()
    if len(description) > 2000:
        errors.append("Description cannot exceed 2000 characters.")

    return {
        "title": title,
        "transaction_type": tx_type,
        "amount": converted_amount,
        "original_amount": original_amount,
        "currency": currency,
        "exchange_rate": exchange_rate,
        "category": category,
        "wallet": wallet,
        "payment_method": payment_method,
        "transaction_date": tx_date,
        "description": description or None,
    }, errors


def _redirect_after_mutation(default_endpoint: str = "transactions.list_transactions"):
    next_url = request.form.get("next") or request.referrer
    if next_url and (next_url.startswith("/") and not next_url.startswith("//")):
        return redirect(next_url)
    return redirect(url_for(default_endpoint))


@transactions_bp.route("/add", methods=["POST"])
@login_required
def add_transaction():
    token = request.form.get("submission_token")
    if not consume_submission_token(token):
        flash("Duplicate or expired form submission ignored.", "warning")
        return _redirect_after_mutation(), 400

    cleaned, errors = _validate_transaction_payload(request.form, current_user.id)
    if errors:
        for err in errors:
            flash(err, "danger")
        return _redirect_after_mutation(), 400

    try:
        if cleaned["wallet"] is not None:
            apply_wallet_delta(
                cleaned["wallet"], cleaned["transaction_type"], cleaned["amount"]
            )

        tx = Transaction(
            user_id=current_user.id,
            category_id=cleaned["category"].id,
            wallet_id=cleaned["wallet"].id if cleaned["wallet"] else None,
            title=cleaned["title"],
            amount=cleaned["amount"],
            currency=cleaned["currency"],
            original_amount=cleaned["original_amount"],
            exchange_rate=cleaned["exchange_rate"],
            transaction_type=cleaned["transaction_type"],
            payment_method=cleaned["payment_method"],
            transaction_date=cleaned["transaction_date"],
            description=cleaned["description"],
        )
        db.session.add(tx)
        db.session.flush()

        receipt_file = request.files.get("receipt")
        if receipt_file and receipt_file.filename:
            save_receipt_file(receipt_file, current_user.id, tx.id)

        db.session.commit()
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return _redirect_after_mutation(), 400

    if request.form.get("learn_rule") == "on":
        learn_category_rule(current_user.id, cleaned["title"], cleaned["category"].id)

    if cleaned["transaction_type"] == "expense":
        evaluate_unusual_spending(current_user.id)

    flash(
        f"{cleaned['transaction_type'].capitalize()} '{cleaned['title']}' added.",
        "success",
    )
    return _redirect_after_mutation()


@transactions_bp.route("/<int:tid>/edit", methods=["GET", "POST"])
@login_required
def edit_transaction(tid: int):
    tx = Transaction.query.filter_by(id=tid, user_id=current_user.id).first()
    if not tx:
        flash("Transaction not found.", "danger")
        return redirect(url_for("transactions.list_transactions")), 404

    categories = (
        Category.query.filter_by(user_id=current_user.id)
        .order_by(Category.name.asc())
        .all()
    )
    wallets = (
        Wallet.query.filter_by(user_id=current_user.id)
        .order_by(Wallet.name.asc())
        .all()
    )

    if request.method == "POST":
        cleaned, errors = _validate_transaction_payload(request.form, current_user.id)
        if errors:
            for err in errors:
                flash(err, "danger")
            return (
                render_template(
                    "transaction_edit.html",
                    tx=tx,
                    categories=categories,
                    wallets=wallets,
                    payment_methods=PAYMENT_METHODS,
                    currencies=SUPPORTED_CURRENCIES,
                ),
                400,
            )

        try:
            # Reverse previous wallet effect if any
            if tx.wallet_id:
                old_wallet = Wallet.query.filter_by(
                    id=tx.wallet_id, user_id=current_user.id
                ).first()
                if old_wallet:
                    apply_wallet_delta(old_wallet, tx.transaction_type, tx.amount, reverse=True)

            # Apply new wallet effect
            if cleaned["wallet"] is not None:
                apply_wallet_delta(
                    cleaned["wallet"], cleaned["transaction_type"], cleaned["amount"]
                )

            tx.title = cleaned["title"]
            tx.transaction_type = cleaned["transaction_type"]
            tx.amount = cleaned["amount"]
            tx.original_amount = cleaned["original_amount"]
            tx.currency = cleaned["currency"]
            tx.exchange_rate = cleaned["exchange_rate"]
            tx.category_id = cleaned["category"].id
            tx.wallet_id = cleaned["wallet"].id if cleaned["wallet"] else None
            tx.payment_method = cleaned["payment_method"]
            tx.transaction_date = cleaned["transaction_date"]
            tx.description = cleaned["description"]

            receipt_file = request.files.get("receipt")
            if receipt_file and receipt_file.filename:
                save_receipt_file(receipt_file, current_user.id, tx.id)

            db.session.commit()
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
            return (
                render_template(
                    "transaction_edit.html",
                    tx=tx,
                    categories=categories,
                    wallets=wallets,
                    payment_methods=PAYMENT_METHODS,
                    currencies=SUPPORTED_CURRENCIES,
                ),
                400,
            )

        if request.form.get("learn_rule") == "on":
            learn_category_rule(current_user.id, cleaned["title"], cleaned["category"].id)

        flash(f"Transaction '{tx.title}' updated.", "success")
        return redirect(url_for("transactions.list_transactions"))

    return render_template(
        "transaction_edit.html",
        tx=tx,
        categories=categories,
        wallets=wallets,
        payment_methods=PAYMENT_METHODS,
        currencies=SUPPORTED_CURRENCIES,
    )


@transactions_bp.route("/<int:tid>/delete", methods=["POST"])
@login_required
def delete_transaction(tid: int):
    tx = Transaction.query.filter_by(id=tid, user_id=current_user.id).first()
    if not tx:
        flash("Transaction not found.", "danger")
        return redirect(url_for("transactions.list_transactions")), 404

    title = tx.title
    try:
        if tx.wallet_id:
            w = Wallet.query.filter_by(id=tx.wallet_id, user_id=current_user.id).first()
            if w:
                apply_wallet_delta(w, tx.transaction_type, tx.amount, reverse=True)
        db.session.delete(tx)
        db.session.commit()
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return _redirect_after_mutation(), 400

    flash(f"Transaction '{title}' deleted.", "info")
    return _redirect_after_mutation()


@transactions_bp.route("/export")
@login_required
def export_csv():
    filtered_query, _ = _build_filtered_query(current_user.id, request.args)
    rows = filtered_query.all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Date",
            "Title",
            "Type",
            "Category",
            "Wallet",
            "Payment Method",
            "Currency",
            "Amount",
            "Description",
        ]
    )
    for tx in rows:
        writer.writerow(
            [
                tx.transaction_date.isoformat(),
                _safe_csv_cell(tx.title),
                tx.transaction_type,
                _safe_csv_cell(tx.category.name if tx.category else ""),
                _safe_csv_cell(tx.wallet.name if tx.wallet else "—"),
                _safe_csv_cell(tx.payment_method),
                tx.currency,
                f"{tx.amount:.2f}",
                _safe_csv_cell(tx.description or ""),
            ]
        )

    return Response(
        output.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=spendwise_transactions.csv"},
    )
