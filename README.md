<div align="center">

<img src="app/static/images/spendwise-logo.svg" alt="SpendWise Logo" width="76" height="76" />

# SpendWise — Smart Personal Finance Management System

**A full-stack, multi-user FinTech web platform built with Python Flask, SQLAlchemy ORM, MySQL 8, Bootstrap 5, Chart.js, and ReportLab.**

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/Flask-3.0.3-000000?style=for-the-badge&logo=flask&logoColor=white)](https://flask.palletsprojects.com/)
[![MySQL](https://img.shields.io/badge/MySQL-8.0-4479A1?style=for-the-badge&logo=mysql&logoColor=white)](https://www.mysql.com/)
[![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.0-D71F00?style=for-the-badge)](https://www.sqlalchemy.org/)
[![Bootstrap](https://img.shields.io/badge/Bootstrap-5.3-7952B3?style=for-the-badge&logo=bootstrap&logoColor=white)](https://getbootstrap.com/)
[![Chart.js](https://img.shields.io/badge/Chart.js-4.4-FF6384?style=for-the-badge&logo=chartdotjs&logoColor=white)](https://www.chartjs.org/)
[![Tests](https://img.shields.io/badge/Pytest-9%2F9%20Passing-10B981?style=for-the-badge&logo=pytest&logoColor=white)](tests/test_spendwise.py)

<p>
  <a href="#-architecture">Architecture</a> •
  <a href="#-core-modules">19 Modules</a> •
  <a href="#-database-design-31-tables">Database (31 Tables)</a> •
  <a href="#-security-model">Security</a> •
  <a href="#-quick-start-windows--vs-code">Quick Start</a> •
  <a href="#-mysql-workbench-queries">Workbench SQL</a> •
  <a href="#-testing--verification">Tests</a>
</p>

</div>

---

## ✨ Why SpendWise?

**SpendWise** is a real, database-connected personal finance operating system — not a static UI mockup or `localStorage` demo. Every user gets an isolated financial ledger backed by **31 normalized MySQL 8 tables**, atomic multi-wallet accounting, smart alerts, statistical forecasting, group bill splitting, PDF/Excel reporting, and a data-grounded AI assistant.

> [!NOTE]
> **100% Real Persistence:** Every KPI card, chart, budget progress bar, loan balance, and AI answer is computed live from your authenticated records in `spendwise_db`.

---

## 🛠 Tech Stack

| Layer | Technologies | Role in SpendWise |
| :--- | :--- | :--- |
| **Frontend** | HTML5, CSS3, JavaScript, Bootstrap 5.3.3, Chart.js 4.4.3, Font Awesome 6.5.2 | Responsive FinTech SaaS UI, Light/Dark themes, 8 interactive charts, toast alerts, modals |
| **Backend** | Python 3, Flask 3.0.3, Flask-SQLAlchemy, Flask-Login, Flask-WTF, Flask-Migrate, Werkzeug | 19 modular blueprints, ORM models, CSRF protection, session versioning, password hashing |
| **Database** | MySQL 8 (`spendwise_db`), PyMySQL, SQLAlchemy 2.0 | 31 normalized InnoDB tables, `DECIMAL(14,2)` money precision, pooled connections (`pool_size=20`) |
| **Reports & Files** | ReportLab 4.3, OpenPyXL 3.1, Python `csv`, Pillow | Multi-section PDF reports, 3-sheet `.xlsx` workbooks, formula-safe CSVs, receipt verification |
| **Intelligence** | Python `statistics`, rule-based NLP, optional OpenAI API | Next-month spending forecasts, anomaly alerts, 0–100 health score, financial Q&A |

---

## 🏗 Architecture

```mermaid
flowchart LR
    Browser["Browser UI<br/>Bootstrap 5 · Chart.js · Light/Dark"] -->|HTTPS / CSRF + Session| Flask["Flask App Factory<br/>19 Blueprints · Flask-Login"]
    Flask --> Core["Core Modules<br/>Transactions · Wallets · Budgets · Bills"]
    Flask --> Intel["Intelligence Engine<br/>AI Chat · Forecasts · Alerts · Health Score"]
    Flask --> Export["Export & Vault<br/>ReportLab PDF · OpenPyXL · CSV · Receipts"]
    Core --> ORM["SQLAlchemy 2.0 ORM<br/>PyMySQL Pool (20 + 30)"]
    Intel --> ORM
    Export --> ORM
    ORM --> MySQL[("MySQL 8<br/>spendwise_db (31 Tables)")]
```

<details>
<summary><strong>📁 Expand Complete Project File Tree</strong></summary>

```text
.
├── app/
│   ├── __init__.py              # App factory, Jinja filters (inr, fdate), blueprint & error registration
│   ├── extensions.py            # SQLAlchemy, Flask-Migrate, LoginManager ("strong"), CSRFProtect
│   ├── utils.py                 # Currency formatting, input validators, wallet math, net worth, budgets
│   ├── intelligence_engine.py   # Smart categorization, forecasting, anomaly alerts, health score, AI Q&A
│   ├── models/                  # Modular SQLAlchemy ORM models (31 tables)
│   │   ├── __init__.py          # Exports all models and default constants
│   │   ├── core.py              # User, UserSettings, Category, CategoryRule, Wallet, WalletTransfer, Transaction, Receipt
│   │   ├── planning.py          # Budget, RecurringTransaction, RecurringExecutionLog, Bill, BillPayment, Subscription
│   │   ├── wealth.py            # SavingsGoal, SavingsChallenge, ChallengeProgress, UserBadge, Asset, Liability, Loan, LoanPayment
│   │   ├── social.py            # ExpenseGroup, GroupMember, SharedExpense, ExpenseSplit, Settlement
│   │   └── intelligence.py      # FinancialAlert, FinancialHealthScore, ChatHistory, Notification
│   ├── auth/                    # Registration, login, lockout, password reset, settings, categories, data export
│   ├── dashboard/               # Main dashboard (7 KPIs, 8 date filters, charts, bills, alerts, Quick Add)
│   ├── transactions/            # Unified ledger, Income/Expense views, search/filter/sort, CSV export
│   ├── wallets/                 # Cash/bank/UPI/card wallets, atomic transfers, per-wallet activity timeline
│   ├── budgets/                 # Monthly & category budgets, 50%/80%/100% alerts, month-over-month comparison
│   ├── recurring/               # Daily/weekly/monthly/yearly rules + idempotent execution logs
│   ├── bills/                   # Bill/EMI tracker, overdue alerts, Pay/Reopen workflow, payment history
│   ├── receipts/                # Secure receipt upload (JPG/PNG/PDF), preview, download, delete
│   ├── savings/                 # Savings goals, challenges, and activity-based achievement badges
│   ├── analytics/               # 8 Chart.js visualizations powered by /analytics/api/data
│   ├── calendar/                # Monthly cash-flow heatmap + click-to-inspect date endpoint
│   ├── assets/                  # Net Worth tracker (Assets vs Liabilities + breakdown chart)
│   ├── debts/                   # Borrowed vs Lent loan tracker + partial repayment history
│   ├── groups/                  # Group expense splitting (Equal, Percentage, Custom) & settlements
│   ├── ai_assistant/            # Chat interface grounded strictly in verified MySQL user data
│   ├── predictions/             # Next-month category & total statistical expense forecast
│   ├── alerts/                  # Unusual spending anomalies, notification feed, Financial Health Score
│   ├── reports/                 # ReportLab PDF & OpenPyXL Excel (.xlsx) report generator
│   ├── subscriptions/           # Monthly/yearly subscription cost & 7-day renewal tracker
│   ├── templates/               # 26 responsive Jinja2 HTML templates
│   └── static/                  # spendwise.css, spendwise.js, spendwise-logo.svg
├── migrations/                  # Flask-Migrate / Alembic database migration environment
├── instance/                    # Local runtime/test storage
├── uploads/                     # Server-side UUID-renamed receipt attachments (gitignored)
├── tests/
│   └── test_spendwise.py        # 9 end-to-end automated pytest test cases
├── config.py                    # Environment-based MySQL & security configuration + TestingConfig
├── run.py                       # Application entry point (threaded Flask server)
├── schema.sql                   # Complete MySQL 8 DDL script for spendwise_db
├── requirements.txt             # Python package dependencies
├── .env.example                 # Template for environment variables
├── .gitignore                   # Excludes venv/, .env, uploads/, __pycache__/
└── README.md
```

</details>

---

## 🧩 Core Modules (19 Blueprints)

### 💳 1. Cash Flow, Banking & Ledger
| Module | Key Capabilities |
| :--- | :--- |
| **Dashboard** (`app/dashboard`) | **7 KPI cards** (Balance, Income, Expenses, Monthly Savings, Assets, Liabilities, Net Worth), **8 date filters** (Today → Custom), wallet overview, budget progress, upcoming bills/recurring, alerts, health score, and **Quick Add** modal |
| **Transactions** (`app/transactions`) | Unified **Transaction History** + dedicated **Income** & **Expenses** views, multi-field search/filter/sort, pagination, multi-currency (`INR`, `USD`, `EUR`, `GBP`, `AED`), duplicate-submit guard, and CSV export |
| **Wallets & Transfers** (`app/wallets`) | *Cash, Savings, Current, UPI, Digital Wallet, Credit Card* (cards tracked separately as liabilities). **Internal transfers** update both wallets atomically without counting as income/expense |
| **Receipt Vault** (`app/receipts`) | Upload `.jpg`, `.jpeg`, `.png`, `.pdf` (max 5 MB) attached to transactions or standalone; verified via Pillow / `%PDF-` magic headers, UUID filenames, and owner-only view/download |

### 📅 2. Planning, Budgets & Automation
| Module | Key Capabilities |
| :--- | :--- |
| **Budgets** (`app/budgets`) | Overall monthly & category-wise budgets with **50% progress**, **80% warning**, and **100%+ exceeded** alerts, plus a 4-month comparison table |
| **Recurring** (`app/recurring`) | *Daily, Weekly, Monthly, Yearly* schedules with pause/resume and unique `idempotency_key` (`recurring_execution_logs`) so rules never double-post |
| **Bills & EMIs** (`app/bills`) | Due/overdue detection, EMI installment progress, one-click **Pay** (creates linked expense + deducts wallet + logs `BillPayment`), and reopen support |
| **Subscriptions** (`app/subscriptions`) | Monthly & annualized subscription cost totals, active/cancelled toggle, and 7-day upcoming renewal reminders |

### 🏦 3. Wealth, Debts & Group Splitting
| Module | Key Capabilities |
| :--- | :--- |
| **Savings & Challenges** (`app/savings`) | Categorized goals with deadlines & "+ Add" contributions, *30-Day / Weekly / No-Spend / Monthly / Custom* challenges, and real activity badges (*First Saver*, *Budget Master*, *Consistent Saver*, *No-Spend Champion*, *Financial Discipline Champion*) |
| **Net Worth** (`app/assets`) | `Net Worth = Total Assets − Total Liabilities` combining wallet balances, manual assets, credit card dues, manual liabilities, and borrowed loans |
| **Loans & Debts** (`app/debts`) | Separate tracking for **Borrowed (Money Owed)** vs **Lent (Money to Receive)** with interest rates, partial repayments, and auto-paid completion |
| **Split Expenses** (`app/groups`) | Groups, participants, **Equal / Percentage (100%) / Custom (Total)** validated splits, *"who owes whom"* balance matching, and settlement history |

### 🤖 4. AI, Analytics & Reports
| Module | Key Capabilities |
| :--- | :--- |
| **Analytics** (`app/analytics`) | **8 dynamic Chart.js charts**: Income vs Expense Bar, Category Doughnut, Spending Trend Line, Wallet Distribution, Cumulative Savings Growth, Budget Performance, Daily Distribution, and Year-over-Year Overview |
| **Spending Calendar** (`app/calendar`) | Color-coded monthly spending intensity heatmap with daily income, expense, net flow, and click-to-inspect transaction drawer |
| **AI Assistant** (`app/ai_assistant`) | Persistent chat grounded strictly in verified backend MySQL calculations; supports `OPENAI_API_KEY` or built-in rule-based NLP fallback |
| **Smart Categorization** (`app/intelligence_engine.py`) | Real-time merchant suggestion (`Zomato → Food`, `Uber → Transportation`, `Amazon → Shopping`) + user-learned `category_rules` |
| **Expense Prediction** (`app/predictions`) | Weighted moving-average forecast (`statistics`) for next month's total & category spending with confidence & insufficient-history guard |
| **Alerts & Health Score** (`app/alerts`) | Unusual spending spike detection (`≥ 40%` above 2+ months average) + transparent **0–100 Educational Health Score** (20 pts each: Savings Ratio, Budget Adherence, Consistency, Debt Burden, Emergency Cushion) |
| **Reports Center** (`app/reports`) | Downloadable **PDF** (ReportLab), 3-sheet **Excel `.xlsx`** (OpenPyXL), and **CSV** reports for Monthly, Yearly, or Custom periods |

---

## 🗄 Database Design (31 Tables)

All tables live in **`spendwise_db`** (`utf8mb4`, InnoDB) using exact `DECIMAL(14,2)` types for money and indexed foreign keys (`ON DELETE CASCADE` / `ON DELETE RESTRICT`).

<details>
<summary><strong>📊 View All 31 Tables Grouped by Domain</strong></summary>

| Domain | Tables |
| :--- | :--- |
| **Auth & Core** | `users`, `user_settings`, `categories`, `category_rules`, `wallets`, `transactions`, `wallet_transfers`, `receipts` |
| **Planning & Bills** | `budgets`, `recurring_transactions`, `recurring_execution_logs`, `bills`, `bill_payments`, `subscriptions` |
| **Wealth & Debts** | `savings_goals`, `savings_challenges`, `challenge_progress`, `user_badges`, `assets`, `liabilities`, `loans`, `loan_payments` |
| **Group Splitting** | `expense_groups`, `group_members`, `shared_expenses`, `expense_splits`, `settlements` |
| **Intelligence** | `financial_alerts`, `financial_health_scores`, `chat_history`, `notifications` |

</details>

---

## 🔐 Security Model

- **Strong Password Policy & Hashing**: Requires 8+ characters with uppercase, lowercase, digit, and special character; stored with salted Werkzeug `scrypt` / `pbkdf2` hashes.
- **Brute-Force Lockout**: 5 consecutive failed sign-in attempts lock the account for 15 minutes (`HTTP 429`).
- **Session Hardening & Revocation**: `session_protection = "strong"`, `HttpOnly` + `SameSite=Lax` cookies, session regeneration on login, SHA-256 30-minute password reset tokens, and `session_version` binding (*Sign Out All Other Devices*).
- **CSRF & Duplicate Guard**: `Flask-WTF` CSRF protection on all forms/APIs + one-time `submission_token` preventing duplicate transactions.
- **Strict Per-User Isolation (Anti-IDOR)**: Every query and mutation verifies `user_id == current_user.id`; cross-user access returns `404`.
- **Upload & Export Sanitization**: Binary header/image validation for receipts and spreadsheet formula-injection escaping (`= + - @`) for CSV exports.

---

## 🚀 Quick Start (Windows + VS Code)

> [!IMPORTANT]
> Make sure **Python 3.11+** and **MySQL Server 8.0** (running on `localhost:3306`) are installed before starting.

### 1. Set Up Virtual Environment & Dependencies
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Initialize `spendwise_db` in MySQL 8
```powershell
mysql -u root -p < schema.sql
```
*(Or open `schema.sql` in **MySQL Workbench** and click the lightning bolt icon to execute.)*

### 3. Configure `.env`
```powershell
Copy-Item .env.example .env
```
Update `DB_PASSWORD` and `SECRET_KEY` in `.env`:
```env
FLASK_APP=run.py
FLASK_ENV=development
SECRET_KEY=replace-with-a-strong-random-secret-key

DB_HOST=localhost
DB_PORT=3306
DB_USER=root
DB_PASSWORD=your_mysql_password
DB_NAME=spendwise_db

# Optional external integrations (leave blank for built-in fallbacks)
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4o-mini
EXCHANGE_RATE_API_URL=
```

### 4. Run Migrations & Launch SpendWise
```powershell
.\venv\Scripts\python.exe -m flask --app run.py db upgrade
.\venv\Scripts\python.exe run.py
```
Open **http://127.0.0.1:5000** in your browser, create an account, and start tracking!

---

## 🔍 MySQL Workbench Queries

<details>
<summary><strong>📋 Click to Copy-Paste Inspection Queries for MySQL Workbench</strong></summary>

```sql
USE spendwise_db;
SHOW TABLES;

-- Registered users (excluding password hashes)
SELECT id, full_name, email, failed_login_attempts, last_login_at, created_at
FROM users ORDER BY id;

-- Wallets & balances
SELECT w.id, u.full_name AS owner, w.name, w.wallet_type, w.balance, w.currency
FROM wallets w JOIN users u ON w.user_id = u.id;

-- Transactions with category and wallet names
SELECT t.id, u.full_name AS owner, t.transaction_date, t.title, t.transaction_type,
       c.name AS category, COALESCE(w.name, 'Ledger Only') AS wallet,
       t.payment_method, t.amount, t.currency
FROM transactions t
JOIN users u ON t.user_id = u.id
JOIN categories c ON t.category_id = c.id
LEFT JOIN wallets w ON t.wallet_id = w.id
ORDER BY t.transaction_date DESC, t.id DESC;
```

</details>

---

## 🧪 Testing & Verification

Run the automated test suite ([tests/test_spendwise.py](tests/test_spendwise.py)):
```powershell
.\venv\Scripts\python.exe -m pytest -v
```

| Test Coverage | Status |
| :--- | :---: |
| Registration validation, strong password policy, login, protected routes & logout | ✅ Passed |
| Transaction CRUD, invalid inputs, duplicate `submission_token` guard & CSV escaping | ✅ Passed |
| Budgets (50%/80%/100% alerts), savings contributions & `/analytics/api/data` | ✅ Passed |
| Multi-user data isolation & IDOR protection across all record types | ✅ Passed |
| 5-attempt lockout (`HTTP 429`), session revocation & 5 concurrent users | ✅ Passed |
| Wallets, overdraft prevention, credit cards, transfers, net worth & loans | ✅ Passed |
| Recurring idempotency, bill payments, receipt security & smart categorization | ✅ Passed |
| Group splits, AI Q&A, PDF/Excel exports, calendar, subscriptions & account deletion | ✅ Passed |

---

## ⚠️ Offline Behavior & Known Limitations

- **Offline Usage**: The Flask backend, MySQL 8 database, PDF/Excel/CSV exports, forecasting, alerts, and rule-based AI assistant run **100% locally**. However, [base.html](app/templates/base.html) currently loads Bootstrap 5, Chart.js, Font Awesome, and Google Fonts from CDNs (which require internet on an uncached browser unless vendored locally).
- **Optional External APIs**: OpenAI chat and live currency exchange rates activate only when `OPENAI_API_KEY` / `EXCHANGE_RATE_API_URL` are set in `.env`; built-in fallbacks work out of the box.
- **Manual / Scheduled Entry**: No open-banking or bank-scraping integration is included; records are entered or scheduled inside SpendWise.
- **Local Reset Flow**: `/forgot-password` generates a secure 30-minute SHA-256 reset link directly in-app for local development rather than sending SMTP emails.
- **Production Deployment**: `run.py` uses Flask's threaded development server; deploy `run:app` behind Waitress or Gunicorn with HTTPS for production.
