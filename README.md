# StockLink — Web-Based Inventory Management System for SMEs

Implementation of the project *"Design and Implementation of a Web-Based Inventory Management
System for Small and Medium Enterprises (SMEs)"* (Terfa Sekegh David, Rev. Fr. Moses Orshio Adasu
University, Makurdi).

Inventory management is the core of the system. Business/service-provider profiles, WhatsApp
contact and online payment are supporting features connected to it (Chapter 1.4 and 3.4).

**Stack:** Python 3.10+, Django 5.2, Bootstrap 5.3, Chart.js, SQLite (or PostgreSQL/MySQL).
Bootstrap, the icons, Chart.js and the font are bundled in `static/vendor/`, so the site works
without an internet connection, which helps if you demonstrate it offline.

---

## 1. Run it on your computer

```bash
# 1. Create and activate a virtual environment
python -m venv venv
venv\Scripts\activate            # Windows
# source venv/bin/activate       # macOS / Linux

# 2. Install packages
pip install -r requirements.txt

# 3. Settings
copy .env.example .env           # Windows   (cp .env.example .env on macOS/Linux)

# 4. Create the database tables
python manage.py migrate

# 5. (Optional) Load demo businesses, products, 30 days of transactions and payments
python manage.py seed_demo

# 6. (Optional) Create a superuser for the Django admin at /admin/
python manage.py createsuperuser

# 7. Start the server
python manage.py runserver
```

Open <http://127.0.0.1:8000>.

### Demo logins (after `seed_demo`)

| Role | Email | Password |
|---|---|---|
| Administrator, Wurukum Provisions Store | `admin@demo.ng` | `Demo@12345` |
| Staff, Wurukum Provisions Store | `staff@demo.ng` | `Demo@12345` |
| Owners of the artisan businesses | `terkula@demo.ng`, `mngohol@demo.ng`, `aondona@demo.ng`, `msughter@demo.ng`, `iorhemba@demo.ng` | `Demo@12345` |

`python manage.py seed_demo --reset` deletes the demo data and loads it again.

### Run the tests

```bash
python manage.py test
```

There are 30 automated tests. They cover stock in/out rules, overselling protection, low-stock
detection, role permissions, keeping each business's data separate, WhatsApp link building, the
full payment flow (successful, failed, duplicate confirmation, paid but out of stock, underpaid),
the OPay request signing and the reports/CSV export.

---

## 2. How the code maps to Chapter 3

| Chapter 3 module | Django app | Main files |
|---|---|---|
| 3.6.1 Authentication Module | `accounts` | `models.py` (User with role), `backends.py` (login with email **or** username), `decorators.py` (`business_required`, `admin_required`), `views.py` (register, login, users, password) |
| 3.6.2 Inventory Management Module | `inventory` | `models.py` (Category, Product), `views.py` (dashboard, products, categories) |
| 3.6.3 Stock Transaction Module | `inventory` | `models.py` (StockTransaction), `services.py` (`record_transaction`: the only place stock quantities change) |
| 3.6.4 Business Profile Module | `businesses` | `models.py` (Business, Service), `views.py` (public directory and profile page, profile editing) |
| 3.6.5 WhatsApp and Payment Module | `businesses/utils.py` + `payments` | `utils.py` (`whatsapp_link`), `payments/gateways.py` (OPay, Paystack, demo), `payments/services.py` (links a confirmed payment to a sale) |
| 3.6.6 Reporting Module | `reports` | `views.py` (current stock, low stock/reorder, transaction history, payments; print and CSV) |

**Three-layer architecture (3.5.1):** templates in `templates/` (presentation), views/services
(application), models and the database (data).

**Process flow (3.7):** login → dashboard → choose a function → the form is validated →
`record_transaction` saves the entry and updates the stock quantity in one database transaction
→ updated inventory and reports.

### Database tables (3.5.4)

| ERD entity | Model / table | Fields matching the ERD |
|---|---|---|
| Users | `accounts.User` → `accounts_user` | id, `full_name` (name), email, password (hashed), role |
| Categories | `inventory.Category` | id, name |
| Products | `inventory.Product` | id, category_id, name, quantity, price, `reorder_level` |
| Stock Transactions | `inventory.StockTransaction` | id, product_id, user_id, `transaction_type`, quantity, date |
| Business Profile | `businesses.Business` | id, name, description, location (address/city/state), contact (phone/WhatsApp/email) |
| Payments | `payments.Payment` | id, transaction_id, amount, reference, status |

**Additions made during implementation** (worth mentioning in Chapter 4):

* A `business_id` foreign key on Users, Categories, Products, Stock Transactions and Payments, so
  several SMEs can use one installation and each sees only its own records.
* `Service` table for service providers (e.g. "Fix leaking pipe, ₦5,000 per visit").
* Products also store `cost_price`, `unit`, `sku`, `show_on_profile`, `is_active`.
* Transactions also store `unit_price`, `balance_after`, `reference`, `note`.
* Payments also store the customer's details, the item, the gateway used and the provider's
  order number.

### Transaction types

| Stock in (adds) | Stock out (removes) |
|---|---|
| Stock received, Customer return, Adjustment (add) | Sale, Issued/used (e.g. pipes used on a job), Damaged/expired, Adjustment (remove) |

Stock out is refused if it is more than the quantity available. Stock history can't be edited or
deleted; mistakes are corrected with an adjustment, so the record stays auditable. A product that
has history is deactivated instead of deleted.

### Roles

* **Administrator** (the person who registers the business): everything, including products,
  categories, services, business profile, users and payment follow-up.
* **Staff:** view inventory, record stock in/out, view payments and reports.

---

## 3. Payments

Choose the provider with `PAYMENT_GATEWAY` in `.env`.

* `demo` (default): a built-in test checkout page so the whole flow can be shown without
  money. It works only while `DEBUG=True`, unless you set `ALLOW_DEMO_PAYMENTS=True`.
* `opay`: OPay Cashier (Express Checkout). Fill in `OPAY_MERCHANT_ID`, `OPAY_PUBLIC_KEY` and
  `OPAY_SECRET_KEY` from the OPay merchant dashboard. `OPAY_SANDBOX=True` uses
  `testapi.opaycheckout.com`.
* `paystack`: Paystack Standard. Fill in `PAYSTACK_SECRET_KEY`.

**Flow:** customer clicks *Buy & pay online* → enters name/email/phone/quantity → a `Payment`
is saved as *pending* → customer is sent to the provider's page → on return (and on the
provider's webhook) the site **asks the provider for the real status** → if successful, a
*Sale* stock transaction is recorded with the payment reference, so stock goes down
automatically. The system never sees or stores card or bank details.

Safety checks: a payment is processed only once even if the return page and webhook both arrive;
an underpayment is marked failed; if stock ran out before payment was confirmed, the payment is
kept as successful and flagged *Needs attention* on the dashboard.

For a live gateway, `SITE_URL` must be the public https address of the site, and the webhook
address to give the provider is `SITE_URL/pay/webhook/opay/` or `SITE_URL/pay/webhook/paystack/`.

---

## 4. Deploying (summary)

1. Set `DEBUG=False`, a new `SECRET_KEY`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` and `SITE_URL`.
2. `pip install gunicorn` and, for PostgreSQL, `psycopg[binary]`; set `DB_ENGINE=postgresql` and
   the `DB_*` values.
3. `python manage.py migrate` and `python manage.py collectstatic`.
4. Run `gunicorn config.wsgi` behind Nginx (or use a host such as Render/Railway/PythonAnywhere).
   Static files are served by WhiteNoise; serve `media/` (logos, product photos) from Nginx or
   cloud storage.

---

## 5. Main URLs

| Page | URL |
|---|---|
| Home | `/` |
| Business directory | `/businesses/` |
| Public business profile | `/b/<business-slug>/` |
| Register / sign in | `/accounts/register/`, `/accounts/login/` |
| Dashboard | `/app/` |
| Products / categories / transactions | `/app/products/`, `/app/categories/`, `/app/transactions/` |
| Business profile and services | `/app/business/`, `/app/business/services/` |
| Payments | `/app/payments/` |
| Reports | `/app/reports/` |
| Users (admin only) | `/accounts/users/` |
| Django admin | `/admin/` |
