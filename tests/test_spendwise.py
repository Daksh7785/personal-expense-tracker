import csv
import io
import re
from datetime import date

import pytest

from app import create_app
from app.extensions import db
from app.models import Budget, Category, SavingsGoal, Transaction, User
from config import TestingConfig


@pytest.fixture
def app():
    app = create_app(TestingConfig)
    with app.app_context():
        db.create_all()
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def extract_hidden_field(html: str, name: str) -> str:
    pattern = rf'name="{re.escape(name)}"[^>]*value="([^"]+)"'
    match = re.search(pattern, html)
    assert match, f"Hidden field '{name}' not found in HTML response"
    return match.group(1)


def register_and_login(client, full_name: str, email: str, password: str = "StrongPass@123"):
    reg_page = client.get("/register")
    assert reg_page.status_code == 200
    csrf_tok = extract_hidden_field(reg_page.get_data(as_text=True), "csrf_token")
    resp = client.post(
        "/register",
        data={
            "csrf_token": csrf_tok,
            "full_name": full_name,
            "email": email,
            "password": password,
            "confirm_password": password,
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200

    login_page = client.get("/login")
    csrf_tok = extract_hidden_field(login_page.get_data(as_text=True), "csrf_token")
    resp = client.post(
        "/login",
        data={"csrf_token": csrf_tok, "email": email, "password": password},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert full_name in resp.get_data(as_text=True)


def test_auth_protection_registration_validation_and_logout(client, app):
    # Protected route redirects when unauthenticated
    resp = client.get("/dashboard", follow_redirects=False)
    assert resp.status_code == 302
    assert "/login" in resp.location

    # Invalid registration (password mismatch + short password)
    reg_page = client.get("/register")
    csrf_tok = extract_hidden_field(reg_page.get_data(as_text=True), "csrf_token")
    bad_reg = client.post(
        "/register",
        data={
            "csrf_token": csrf_tok,
            "full_name": "Test User",
            "email": "not-an-email",
            "password": "short",
            "confirm_password": "other",
        },
    )
    assert bad_reg.status_code == 400

    # Valid registration + login
    register_and_login(client, "Aarav Sharma", "aarav@example.com")

    with app.app_context():
        user = User.query.filter_by(email="aarav@example.com").first()
        assert user is not None
        assert user.password_hash != "StrongPass@123"
        # Default categories seeded (14 expense + 8 income)
        assert Category.query.filter_by(user_id=user.id, type="expense").count() == 14
        assert Category.query.filter_by(user_id=user.id, type="income").count() == 8

    # Weak password without special character is rejected
    client_weak = app.test_client()
    reg_html = client_weak.get("/register").get_data(as_text=True)
    csrf_weak = extract_hidden_field(reg_html, "csrf_token")
    weak_resp = client_weak.post(
        "/register",
        data={
            "csrf_token": csrf_weak,
            "full_name": "Weak Pw",
            "email": "weakpw@example.com",
            "password": "WeakPassword123",
            "confirm_password": "WeakPassword123",
        },
    )
    assert weak_resp.status_code == 400
    assert "special character" in weak_resp.get_data(as_text=True)

    # Logout works and blocks dashboard again
    dash_html = client.get("/dashboard").get_data(as_text=True)
    csrf_tok = extract_hidden_field(dash_html, "csrf_token")
    logout_resp = client.post("/logout", data={"csrf_token": csrf_tok}, follow_redirects=True)
    assert logout_resp.status_code == 200
    assert client.get("/dashboard", follow_redirects=False).status_code == 302


def test_transaction_crud_validation_duplicate_guard_and_csv(client, app):
    register_and_login(client, "Priya Patel", "priya@example.com")

    with app.app_context():
        user = User.query.filter_by(email="priya@example.com").first()
        food_cat = Category.query.filter_by(user_id=user.id, name="Food").first()
        salary_cat = Category.query.filter_by(user_id=user.id, name="Salary").first()
        food_id, salary_id = food_cat.id, salary_cat.id

    # Fetch dashboard for CSRF & one-time submission token
    dash_html = client.get("/dashboard").get_data(as_text=True)
    csrf_tok = extract_hidden_field(dash_html, "csrf_token")
    sub_tok = extract_hidden_field(dash_html, "submission_token")

    today_str = date.today().isoformat()

    # Add income
    add_inc = client.post(
        "/transactions/add",
        data={
            "csrf_token": csrf_tok,
            "submission_token": sub_tok,
            "transaction_type": "income",
            "category_id": str(salary_id),
            "title": "Monthly Salary",
            "amount": "85000.00",
            "transaction_date": today_str,
            "payment_method": "Bank Transfer",
            "description": "December payroll",
            "next": "/transactions/",
        },
        follow_redirects=False,
    )
    assert add_inc.status_code == 302

    # Re-submitting same submission_token must be rejected (no duplicate!)
    dup_resp = client.post(
        "/transactions/add",
        data={
            "csrf_token": csrf_tok,
            "submission_token": sub_tok,
            "transaction_type": "income",
            "category_id": str(salary_id),
            "title": "Monthly Salary",
            "amount": "85000.00",
            "transaction_date": today_str,
            "payment_method": "Bank Transfer",
            "next": "/transactions/",
        },
    )
    assert dup_resp.status_code == 400

    # Add expense with fresh token
    tx_html = client.get("/transactions/").get_data(as_text=True)
    sub_tok_2 = extract_hidden_field(tx_html, "submission_token")
    add_exp = client.post(
        "/transactions/add",
        data={
            "csrf_token": csrf_tok,
            "submission_token": sub_tok_2,
            "transaction_type": "expense",
            "category_id": str(food_id),
            "title": "=Dinner Out",
            "amount": "1500.50",
            "transaction_date": today_str,
            "payment_method": "UPI",
            "description": "Team dinner",
            "next": "/transactions/",
        },
        follow_redirects=False,
    )
    assert add_exp.status_code == 302

    # Invalid form submission (negative amount + mismatched category)
    tx_html = client.get("/transactions/").get_data(as_text=True)
    sub_tok_3 = extract_hidden_field(tx_html, "submission_token")
    bad_tx = client.post(
        "/transactions/add",
        data={
            "csrf_token": csrf_tok,
            "submission_token": sub_tok_3,
            "transaction_type": "expense",
            "category_id": str(salary_id),  # income category for expense!
            "title": "Invalid",
            "amount": "-50",
            "transaction_date": "bad-date",
            "payment_method": "UPI",
            "next": "/transactions/",
        },
    )
    assert bad_tx.status_code == 400

    with app.app_context():
        txs = Transaction.query.order_by(Transaction.id.asc()).all()
        assert len(txs) == 2
        exp_id = txs[1].id

    # Edit transaction
    edit_page = client.get(f"/transactions/{exp_id}/edit")
    assert edit_page.status_code == 200
    edit_resp = client.post(
        f"/transactions/{exp_id}/edit",
        data={
            "csrf_token": csrf_tok,
            "transaction_type": "expense",
            "category_id": str(food_id),
            "title": "=Team Dinner Updated",
            "amount": "2000.00",
            "transaction_date": today_str,
            "payment_method": "Credit Card",
            "description": "Updated note",
        },
        follow_redirects=False,
    )
    assert edit_resp.status_code == 302

    # CSV export check + CSV injection mitigation
    csv_resp = client.get("/transactions/export")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.content_type
    rows = list(csv.reader(io.StringIO(csv_resp.get_data(as_text=True))))
    assert rows[0] == [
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
    assert len(rows) == 3
    titles = {r[1] for r in rows[1:]}
    assert "'=Team Dinner Updated" in titles

    # Delete transaction
    del_resp = client.post(
        f"/transactions/{exp_id}/delete",
        data={"csrf_token": csrf_tok},
        follow_redirects=False,
    )
    assert del_resp.status_code == 302
    with app.app_context():
        assert Transaction.query.count() == 1


def test_budgets_alerts_savings_and_analytics_api(client, app):
    register_and_login(client, "Rohan Verma", "rohan@example.com")
    today = date.today()
    period = f"{today.year}-{today.month:02d}"

    with app.app_context():
        user = User.query.filter_by(email="rohan@example.com").first()
        food_cat = Category.query.filter_by(user_id=user.id, name="Food").first()
        salary_cat = Category.query.filter_by(user_id=user.id, name="Salary").first()
        db.session.add(
            Transaction(
                user_id=user.id,
                category_id=salary_cat.id,
                title="Salary",
                amount=50000,
                transaction_type="income",
                payment_method="Bank Transfer",
                transaction_date=today,
            )
        )
        db.session.add(
            Transaction(
                user_id=user.id,
                category_id=food_cat.id,
                title="Groceries",
                amount=4500,
                transaction_type="expense",
                payment_method="UPI",
                transaction_date=today,
            )
        )
        db.session.commit()
        food_id = food_cat.id

    budgets_html = client.get(f"/budgets/?period={period}").get_data(as_text=True)
    csrf_tok = extract_hidden_field(budgets_html, "csrf_token")

    # Create category budget of 5000 (4500/5000 = 90% -> 80%+ warning!)
    client.post(
        "/budgets/create",
        data={
            "csrf_token": csrf_tok,
            "period": period,
            "category_id": str(food_id),
            "monthly_limit": "5000",
        },
        follow_redirects=True,
    )

    # Create overall budget of 4000 (4500/4000 = 112.5% -> exceeded!)
    page = client.post(
        "/budgets/create",
        data={
            "csrf_token": csrf_tok,
            "period": period,
            "category_id": "",
            "monthly_limit": "4000",
        },
        follow_redirects=True,
    )
    body = page.get_data(as_text=True)
    assert "90.0%" in body
    assert "112.5%" in body
    assert "Budget Exceeded Alert" in body
    assert "Spending Warning" in body

    # Savings goals create + contribute + percentage
    sav_resp = client.post(
        "/savings/create",
        data={
            "csrf_token": csrf_tok,
            "title": "Emergency Fund",
            "target_amount": "10000",
            "current_amount": "2500",
            "deadline": today.isoformat(),
        },
        follow_redirects=True,
    )
    assert "25.0%" in sav_resp.get_data(as_text=True)

    with app.app_context():
        goal = SavingsGoal.query.first()
        gid = goal.id

    contrib_resp = client.post(
        f"/savings/{gid}/contribute",
        data={"csrf_token": csrf_tok, "amount": "2500"},
        follow_redirects=True,
    )
    assert "50.0%" in contrib_resp.get_data(as_text=True)

    # Analytics API returns dynamic MySQL/SQLAlchemy values
    for rng in ("current_month", "prev_month", "last_3_months", "last_6_months", "current_year"):
        r = client.get(f"/analytics/api/data?range={rng}")
        assert r.status_code == 200

    api_resp = client.get(
        f"/analytics/api/data?range=custom&start_date={today.isoformat()}&end_date={today.isoformat()}"
    )
    assert api_resp.status_code == 200
    payload = api_resp.get_json()
    assert payload["summary"]["income"] == 50000.0
    assert payload["summary"]["expense"] == 4500.0
    assert payload["summary"]["savings"] == 45500.0
    assert payload["categories"]["labels"] == ["Food"]
    assert payload["categories"]["values"] == [4500.0]
    assert len(payload["budgets"]["labels"]) == 2

    # Dedicated income, expense, dashboard, analytics, and settings pages render cleanly
    assert client.get("/dashboard").status_code == 200
    assert client.get("/transactions/income").status_code == 200
    assert client.get("/transactions/expenses").status_code == 200
    assert client.get("/analytics/").status_code == 200
    assert client.get("/settings").status_code == 200


def test_user_data_isolation(app):
    client_a = app.test_client()
    client_b = app.test_client()

    register_and_login(client_a, "User Alpha", "alpha@example.com")
    register_and_login(client_b, "User Beta", "beta@example.com")

    with app.app_context():
        user_a = User.query.filter_by(email="alpha@example.com").first()
        cat_a = Category.query.filter_by(user_id=user_a.id, type="expense").first()
        tx_a = Transaction(
            user_id=user_a.id,
            category_id=cat_a.id,
            title="Alpha Private Expense",
            amount=999,
            transaction_type="expense",
            payment_method="Cash",
            transaction_date=date.today(),
        )
        budget_a = Budget(
            user_id=user_a.id,
            category_id=cat_a.id,
            monthly_limit=2000,
            budget_month=date.today().month,
            budget_year=date.today().year,
        )
        goal_a = SavingsGoal(
            user_id=user_a.id,
            title="Alpha Private Goal",
            target_amount=10000,
            current_amount=1000,
        )
        db.session.add_all([tx_a, budget_a, goal_a])
        db.session.commit()
        tx_id, budget_id, goal_id = tx_a.id, budget_a.id, goal_a.id

    # User B cannot see Alpha's records
    assert "Alpha Private Expense" not in client_b.get("/transactions/").get_data(as_text=True)
    assert "Alpha Private Goal" not in client_b.get("/savings/").get_data(as_text=True)

    # User B cannot edit or delete Alpha's transaction, budget, or goal
    b_html = client_b.get("/dashboard").get_data(as_text=True)
    csrf_b = extract_hidden_field(b_html, "csrf_token")

    assert client_b.get(f"/transactions/{tx_id}/edit").status_code == 404
    assert client_b.post(f"/transactions/{tx_id}/delete", data={"csrf_token": csrf_b}).status_code == 404
    assert client_b.post(f"/budgets/{budget_id}/delete", data={"csrf_token": csrf_b}).status_code == 404
    assert client_b.post(f"/savings/{goal_id}/delete", data={"csrf_token": csrf_b}).status_code == 404

    with app.app_context():
        assert db.session.get(Transaction, tx_id) is not None
        assert db.session.get(Budget, budget_id) is not None
        assert db.session.get(SavingsGoal, goal_id) is not None


def test_account_lockout_session_revocation_and_multi_user_scale(app):
    # 5 distinct users can register, login, and transact independently
    clients = []
    for idx in range(5):
        c = app.test_client()
        register_and_login(c, f"User {idx}", f"multi{idx}@example.com")
        clients.append(c)

    with app.app_context():
        assert User.query.count() == 5

    # Brute-force lockout on multi0@example.com after 5 wrong passwords
    attacker = app.test_client()
    for attempt in range(5):
        login_html = attacker.get("/login").get_data(as_text=True)
        csrf_tok = extract_hidden_field(login_html, "csrf_token")
        resp = attacker.post(
            "/login",
            data={
                "csrf_token": csrf_tok,
                "email": "multi0@example.com",
                "password": f"WrongPass@{attempt}",
            },
        )
        expected_code = 429 if attempt == 4 else 401
        assert resp.status_code == expected_code

    # Even the correct password is blocked while locked
    login_html = attacker.get("/login").get_data(as_text=True)
    csrf_tok = extract_hidden_field(login_html, "csrf_token")
    locked_resp = attacker.post(
        "/login",
        data={
            "csrf_token": csrf_tok,
            "email": "multi0@example.com",
            "password": "StrongPass@123",
        },
    )
    assert locked_resp.status_code == 429

    # Session revocation invalidates other active devices for User 1
    second_device = app.test_client()
    login_html = second_device.get("/login").get_data(as_text=True)
    csrf_tok = extract_hidden_field(login_html, "csrf_token")
    r2 = second_device.post(
        "/login",
        data={
            "csrf_token": csrf_tok,
            "email": "multi1@example.com",
            "password": "StrongPass@123",
        },
        follow_redirects=True,
    )
    assert r2.status_code == 200

    # User 1 revokes all other sessions from first client
    settings_html = clients[1].get("/settings").get_data(as_text=True)
    csrf_u1 = extract_hidden_field(settings_html, "csrf_token")
    rev = clients[1].post(
        "/settings/revoke-sessions",
        data={"csrf_token": csrf_u1},
        follow_redirects=True,
    )
    assert rev.status_code == 200
    assert clients[1].get("/dashboard").status_code == 200
    # Second device is now forced back to login
    assert second_device.get("/dashboard", follow_redirects=False).status_code == 302


def test_wallets_transfers_net_worth_and_loans(client, app):
    register_and_login(client, "Wallet User", "wallet@example.com")
    html = client.get("/wallets/").get_data(as_text=True)
    csrf_tok = extract_hidden_field(html, "csrf_token")

    # Create Savings Bank (10,000) and Credit Card (0 due, 50,000 limit)
    assert client.post(
        "/wallets/create",
        data={
            "csrf_token": csrf_tok,
            "name": "HDFC Savings",
            "wallet_type": "Savings Bank Account",
            "initial_balance": "10000.00",
            "currency": "INR",
        },
        follow_redirects=False,
    ).status_code == 302

    assert client.post(
        "/wallets/create",
        data={
            "csrf_token": csrf_tok,
            "name": "ICICI Card",
            "wallet_type": "Credit Card",
            "initial_balance": "0.00",
            "credit_limit": "50000.00",
            "currency": "INR",
        },
        follow_redirects=False,
    ).status_code == 302

    from app.models import Loan, Wallet

    with app.app_context():
        u = User.query.filter_by(email="wallet@example.com").first()
        sav = Wallet.query.filter_by(user_id=u.id, name="HDFC Savings").first()
        cc = Wallet.query.filter_by(user_id=u.id, name="ICICI Card").first()
        food = Category.query.filter_by(user_id=u.id, name="Food").first()
        sav_id, cc_id, food_id = sav.id, cc.id, food.id

    # Expense of 2000 on HDFC Savings -> balance 8000
    dash = client.get("/dashboard").get_data(as_text=True)
    sub1 = extract_hidden_field(dash, "submission_token")
    assert client.post(
        "/transactions/add",
        data={
            "csrf_token": csrf_tok,
            "submission_token": sub1,
            "transaction_type": "expense",
            "category_id": str(food_id),
            "wallet_id": str(sav_id),
            "title": "Dinner",
            "amount": "2000.00",
            "currency": "INR",
            "transaction_date": date.today().isoformat(),
            "payment_method": "UPI",
            "next": "/transactions/",
        },
        follow_redirects=False,
    ).status_code == 302

    # Expense of 1500 on ICICI Card -> due becomes 1500
    dash = client.get("/dashboard").get_data(as_text=True)
    sub2 = extract_hidden_field(dash, "submission_token")
    assert client.post(
        "/transactions/add",
        data={
            "csrf_token": csrf_tok,
            "submission_token": sub2,
            "transaction_type": "expense",
            "category_id": str(food_id),
            "wallet_id": str(cc_id),
            "title": "Card Lunch",
            "amount": "1500.00",
            "currency": "INR",
            "transaction_date": date.today().isoformat(),
            "payment_method": "Credit Card",
            "next": "/transactions/",
        },
        follow_redirects=False,
    ).status_code == 302

    # Over-spending 50,000 on non-negative HDFC Savings is blocked
    dash = client.get("/dashboard").get_data(as_text=True)
    sub3 = extract_hidden_field(dash, "submission_token")
    assert client.post(
        "/transactions/add",
        data={
            "csrf_token": csrf_tok,
            "submission_token": sub3,
            "transaction_type": "expense",
            "category_id": str(food_id),
            "wallet_id": str(sav_id),
            "title": "Too Expensive",
            "amount": "50000.00",
            "currency": "INR",
            "transaction_date": date.today().isoformat(),
            "payment_method": "UPI",
            "next": "/transactions/",
        },
    ).status_code == 400

    # Transfer 1500 from HDFC Savings (8000 -> 6500) to pay ICICI Card (1500 -> 0)
    assert client.post(
        "/wallets/transfer",
        data={
            "csrf_token": csrf_tok,
            "from_wallet_id": str(sav_id),
            "to_wallet_id": str(cc_id),
            "amount": "1500.00",
            "transfer_date": date.today().isoformat(),
            "note": "Pay CC bill",
        },
        follow_redirects=False,
    ).status_code == 302

    with app.app_context():
        assert db.session.get(Wallet, sav_id).balance_float == 6500.0
        assert db.session.get(Wallet, cc_id).balance_float == 0.0

    # Assets, Liabilities, and Loans
    client.post(
        "/net-worth/assets/create",
        data={
            "csrf_token": csrf_tok,
            "name": "Mutual Fund",
            "asset_type": "Investments",
            "value": "50000.00",
            "valuation_date": date.today().isoformat(),
        },
    )
    client.post(
        "/debts/create",
        data={
            "csrf_token": csrf_tok,
            "person_or_institution": "Friend Loan",
            "loan_direction": "borrowed",
            "principal_amount": "5000.00",
            "interest_rate": "0.00",
        },
    )
    with app.app_context():
        loan = Loan.query.first()
        lid = loan.id

    client.post(
        f"/debts/{lid}/repay",
        data={
            "csrf_token": csrf_tok,
            "amount": "2000.00",
            "payment_date": date.today().isoformat(),
        },
    )
    with app.app_context():
        from app.utils import compute_net_worth

        u = User.query.filter_by(email="wallet@example.com").first()
        nw = compute_net_worth(u.id)
        # Assets: 6500 (wallet) + 50000 (asset) = 56500; Liabilities: 3000 (loan) -> Net Worth = 53500
        assert nw["total_assets"] == 56500.0
        assert nw["total_liabilities"] == 3000.0
        assert nw["net_worth"] == 53500.0


def test_recurring_bills_receipts_and_smart_categorization(client, app):
    register_and_login(client, "Automation User", "auto@example.com")
    html = client.get("/recurring/").get_data(as_text=True)
    csrf_tok = extract_hidden_field(html, "csrf_token")

    with app.app_context():
        u = User.query.filter_by(email="auto@example.com").first()
        food = Category.query.filter_by(user_id=u.id, name="Food").first()
        bills_cat = Category.query.filter_by(user_id=u.id, name="Bills").first()
        food_id, bills_cat_id = food.id, bills_cat.id

    # Smart categorization API
    sug = client.get("/transactions/api/suggest-category?title=Zomato%20Dinner&type=expense").get_json()
    assert sug["suggestion"]["category_name"] == "Food"

    # Recurring rule due today executes once and never duplicates
    client.post(
        "/recurring/create",
        data={
            "csrf_token": csrf_tok,
            "transaction_type": "expense",
            "category_id": str(bills_cat_id),
            "title": "Internet Fiber",
            "amount": "999.00",
            "frequency": "monthly",
            "start_date": date.today().isoformat(),
            "payment_method": "UPI",
        },
        follow_redirects=False,
    )
    client.post("/recurring/process-due", data={"csrf_token": csrf_tok})
    with app.app_context():
        assert Transaction.query.filter_by(title="Internet Fiber").count() == 1

    # Bill create -> mark paid -> creates transaction & payment
    from app.models import Bill, Receipt

    client.post(
        "/bills/create",
        data={
            "csrf_token": csrf_tok,
            "bill_name": "Electricity Bill",
            "bill_type": "Electricity",
            "amount": "1800.00",
            "due_date": date.today().isoformat(),
            "category_id": str(bills_cat_id),
        },
    )
    with app.app_context():
        bid = Bill.query.first().id
    client.post(f"/bills/{bid}/mark-paid", data={"csrf_token": csrf_tok})
    with app.app_context():
        assert db.session.get(Bill, bid).status == "paid"

    # Receipt upload + owner access + unauthorized access block
    from PIL import Image
    import io as pyio

    img_buf = pyio.BytesIO()
    Image.new("RGB", (20, 20), color="blue").save(img_buf, format="PNG")
    img_buf.seek(0)
    up_resp = client.post(
        "/receipts/upload",
        data={"csrf_token": csrf_tok, "receipt": (img_buf, "test_receipt.png")},
        content_type="multipart/form-data",
        follow_redirects=False,
    )
    assert up_resp.status_code == 302

    # Invalid executable extension blocked
    bad_up = client.post(
        "/receipts/upload",
        data={"csrf_token": csrf_tok, "receipt": (pyio.BytesIO(b"MZevil"), "bad.exe")},
        content_type="multipart/form-data",
    )
    assert bad_up.status_code == 400

    with app.app_context():
        rid = Receipt.query.first().id

    assert client.get(f"/receipts/{rid}/view").status_code == 200

    # Other user cannot access receipt (IDOR protection)
    other = app.test_client()
    register_and_login(other, "Other User", "other_receipt@example.com")
    assert other.get(f"/receipts/{rid}/view").status_code == 404


def test_groups_ai_reports_calendar_and_subscriptions(client, app):
    register_and_login(client, "Group Owner", "grp@example.com")
    html = client.get("/groups/").get_data(as_text=True)
    csrf_tok = extract_hidden_field(html, "csrf_token")

    from app.models import ExpenseGroup, GroupMember

    client.post("/groups/create", data={"csrf_token": csrf_tok, "name": "Trip Squad"})
    with app.app_context():
        gid = ExpenseGroup.query.first().id
    client.post(f"/groups/{gid}/members/add", data={"csrf_token": csrf_tok, "member_name": "Alex"})
    with app.app_context():
        members = GroupMember.query.filter_by(group_id=gid).order_by(GroupMember.id.asc()).all()
        m1_id, m2_id = members[0].id, members[1].id

    # Invalid custom split rejected
    bad_split = client.post(
        f"/groups/{gid}/expenses/add",
        data={
            "csrf_token": csrf_tok,
            "title": "Cab",
            "total_amount": "500.00",
            "paid_by_member_id": str(m1_id),
            "split_method": "custom",
            f"split_amt_{m1_id}": "100.00",
            f"split_amt_{m2_id}": "100.00",
            "expense_date": date.today().isoformat(),
        },
    )
    assert bad_split.status_code == 400

    # Valid equal split
    assert client.post(
        f"/groups/{gid}/expenses/add",
        data={
            "csrf_token": csrf_tok,
            "title": "Hotel",
            "total_amount": "1000.00",
            "paid_by_member_id": str(m1_id),
            "split_method": "equal",
            "expense_date": date.today().isoformat(),
        },
        follow_redirects=False,
    ).status_code == 302

    # AI Assistant grounded query
    ai_resp = client.post(
        "/ai-assistant/ask",
        json={"question": "How much did I spend this month?"},
        headers={"X-CSRFToken": csrf_tok, "X-Requested-With": "fetch"},
    )
    assert ai_resp.status_code == 200
    assert "spent" in ai_resp.get_json()["answer"].lower()

    # PDF & Excel export
    pdf_resp = client.get("/reports/pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.data.startswith(b"%PDF-")

    xlsx_resp = client.get("/reports/excel")
    assert xlsx_resp.status_code == 200
    assert xlsx_resp.data.startswith(b"PK")

    # Calendar, Subscriptions, Predictions, Alerts
    assert client.get("/calendar/").status_code == 200
    assert client.get(f"/calendar/api/day/{date.today().isoformat()}").status_code == 200
    assert client.get("/subscriptions/").status_code == 200
    assert client.get("/predictions/").status_code == 200
    assert client.get("/alerts/").status_code == 200


def test_delete_account_with_recurring_and_transactions(client, app):
    register_and_login(client, "Cleanup User", "cleanup_reg@example.com")
    dash = client.get("/dashboard").get_data(as_text=True)
    csrf_tok = extract_hidden_field(dash, "csrf_token")
    sub_tok = extract_hidden_field(dash, "submission_token")

    with app.app_context():
        u = User.query.filter_by(email="cleanup_reg@example.com").first()
        food = Category.query.filter_by(user_id=u.id, name="Food").first()
        food_id = food.id

    client.post(
        "/recurring/create",
        data={
            "csrf_token": csrf_tok,
            "transaction_type": "expense",
            "category_id": str(food_id),
            "title": "Monthly Snack",
            "amount": "150.00",
            "frequency": "monthly",
            "start_date": date.today().isoformat(),
            "payment_method": "UPI",
        },
    )
    client.post(
        "/transactions/add",
        data={
            "csrf_token": csrf_tok,
            "submission_token": sub_tok,
            "transaction_type": "expense",
            "category_id": str(food_id),
            "title": "Lunch",
            "amount": "200.00",
            "transaction_date": date.today().isoformat(),
            "payment_method": "Cash",
            "next": "/transactions/",
        },
    )

    resp = client.post(
        "/settings/delete-account",
        data={"csrf_token": csrf_tok, "confirm_password": "StrongPass@123"},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    with app.app_context():
        assert User.query.filter_by(email="cleanup_reg@example.com").first() is None
