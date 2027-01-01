# nusta-paisa

Invoice, GST/TDS compliance, vendor, recurring billing, custom dashboards, and CA documentation management software built for **Rotten Grapes Private Limited**.

## Features

- **Home & Custom Dashboards** — Minimal Home launchpad plus a personal **Dashboard** builder (`/dashboards/`) with KPI cards, Profit calculators, per-currency charts (`Bar`, `Line`, `Doughnut`), filtered data tables, and CSV export.
- **Clients** — Multi-currency clients with Indian GST treatments (`Registered Regular`, `Composition`, `Unregistered`, `SEZ`, `Export LUT 0%`, `Export IGST`), state/place-of-supply validation, default TDS rates, preferred receiving bank account, and **Active / Archived** tabs (archiving hides clients from the default list and new document dropdowns).
- **Indian GST & FX Engine** — Automatic `CGST + SGST` (intra-state), `IGST` (inter-state / SEZ), and `0% Export (LUT)` calculation. Live exchange rates synced from **ExchangeRate-API v6** (`/latest/USD`) with INR rate snapshots per document.
- **Document Lifecycle, Payment Received & Branded PDFs**:
  - Indian Financial Year (`Apr–Mar`) atomic auto-numbering (`QT/2026-27/001`, `PI/2026-27/001`, `INV/2026-27/001`).
  - 1-click `Quotation → Proforma Invoice → Tax Invoice` conversion (converted quotations/proformas automatically move to the **Converted** tab so deals aren't duplicated across lists).
  - **Payment Received** tab (`/billing/payments-received/`) listing every invoice with received money or TDS, per-currency totals, payment-date filters, and CSV export.
  - Rich-text line-item descriptions (Quill 2), searchable Select2 dropdowns, rich filters, and bulk actions (**CSV export**, **Brevo email**, **Delete**).
  - UUID-keyed invoices with unauthenticated **public share links** (`/i/<uuid>/` and `/i/<uuid>/pdf/`) featuring print, PDF download, and website navbar.
  - **WeasyPrint** PDFs styled with company logo, authorized signature, multiple **Company Bank Accounts**, bottom marketing rich text, and pinned bottom footer.
- **Recurring Invoices** — Toggle **Make this a Recurring Invoice** directly while creating/editing any invoice (`Weekly`, `Monthly`, `Quarterly`, `Half-Yearly`, `Yearly`, or `Custom Days`), choose **Create as Draft** or **Issue & Send Email Directly**, optional auto FX refresh, pause/resume/run-now controls.
- **Vendors & Vendor Payments** — Track vendor bills, GST Input Tax Credit (`CGST/SGST/IGST`), TDS deductions (`194J/194C/194I/194H`), optional client attribution (for profit dashboards), and bill attachments.
- **Accounts Checklist (CA & CEO)** — Automatically tracks GST filing/GSTR-2B reconciliation and TDS deposit/26AS verification for every client invoice and vendor payment (hides `0%` export `N/A` rows by default with a toggle to inspect them).
- **Documentation (CEO & CA)** — Upload, organize, and download monthly bank account statements, GST returns, TDS challans, LUTs, and audit files (full CRUD for both `CEO` and `CA`).
- **Reports & Exports** — **GSTR-1**, **GSTR-3B** (output tax minus vendor ITC), **Monthly**, and **Quarterly (Indian FY)** reports exported to **CSV**, **Excel (`.xlsx`)**, and **PDF**.
- **Brevo Email & Celery Beat** — Transactional email via **Brevo v3 API** (`BREVO_API_KEY` in `.env`), async email delivery with PDF attachments, daily FX sync, daily recurring invoice generation, overdue status updates, idempotent payment reminders, and **Email Logs**.
- **Users & Passwordless Invites** — Admin adds users without setting passwords; a signed one-time setup link (`/accounts/invite/<uid>/<token>/`) is emailed via Brevo with `Invite Pending` badges and resend support.
- **Navigation, Shortcuts & Guided Tours** — Icon-based actions across tables and detail screens, `⌘K` / `Ctrl+K` Quick Jump palette, `?` shortcuts cheat sheet (`G+<key>`, `N+<key>` chords), and **Intro.js** guided walkthroughs via the top-right **`i`** button on every page.
- **Role-Based Access Control (Web UI + MCP)**:
  - **CEO**: Full access across all modules, users, settings, and API tokens.
  - **CA**: Read-only + PDFs on billing & vendor payments, GST/financial reports & exports, **full access to Accounts Checklist & Documentation**.
  - **Vendor Manager**: Full CRUD on Vendors & Vendor Payments.
  - **Sales**: Add clients, create/send Quotations & Proforma Invoices (**strictly scoped to records they created**).
- **Embedded Streamable HTTP MCP Server (`/mcp/`)** — Authenticated via per-user SHA-256 Bearer API tokens (`MCP Tokens` page), enforcing the exact same RBAC and `Sales` scoping as the web UI.

## Screenshots

> Captured using isolated demo seed data (no real client, invoice, or bank records).

### Getting Started, Home & Custom Dashboards

| Login | Home Launchpad |
|---|---|
| ![Login](docs/screenshots/01-login.png) | ![Home](docs/screenshots/02-home.png) |

| Custom Dashboard (KPI, Profit, Chart & Table) | Guided Tour (`i` Button — Intro.js) |
|---|---|
| ![Custom Dashboard](docs/screenshots/03-custom-dashboard.png) | ![Intro.js Guided Tour](docs/screenshots/23-introjs-tour.png) |

### Sales & Billing

| Clients (Active / Archived Tabs) | Quotations (Active / Converted Tabs) |
|---|---|
| ![Clients](docs/screenshots/04-clients.png) | ![Quotations](docs/screenshots/05-quotations.png) |

| Proforma Invoices | Tax Invoices (Filters & Bulk Actions) |
|---|---|
| ![Proforma Invoices](docs/screenshots/06-proformas.png) | ![Tax Invoices](docs/screenshots/07-invoices.png) |

| Invoice Editor (Rich Text & Recurring Toggle) | Invoice Detail (Share, Payment & Brevo) |
|---|---|
| ![Invoice Editor](docs/screenshots/08-invoice-form.png) | ![Invoice Detail](docs/screenshots/09-invoice-detail.png) |

| Public Shareable Invoice (`/i/<uuid>/`) | Payment Received |
|---|---|
| ![Public Invoice](docs/screenshots/10-public-invoice.png) | ![Payment Received](docs/screenshots/11-payments-received.png) |

| Recurring Invoice Schedules |
|---|
| ![Recurring Invoices](docs/screenshots/12-recurring.png) |

### Vendors

| Vendors | Vendor Payments |
|---|---|
| ![Vendors](docs/screenshots/13-vendors.png) | ![Vendor Payments](docs/screenshots/14-vendor-payments.png) |

### Compliance & Finance

| Accounts Checklist (CA — GST & TDS Tracker) | Documentation (Bank Statements Vault) |
|---|---|
| ![Accounts Checklist](docs/screenshots/15-accounts-checklist.png) | ![Documentation](docs/screenshots/16-documents.png) |

| GST & Financial Reports (GSTR-1) |
|---|
| ![GST & Financial Reports](docs/screenshots/17-reports-gstr1.png) |

### System, Users & Integrations

| Currencies & Live FX Rates | Company Settings & Bank Accounts |
|---|---|
| ![Currencies & FX Rates](docs/screenshots/18-currencies.png) | ![Company Settings](docs/screenshots/19-settings-bank.png) |

| Users & Passwordless Invites | MCP API Tokens |
|---|---|
| ![Users & Roles](docs/screenshots/20-users.png) | ![MCP API Tokens](docs/screenshots/21-mcp-tokens.png) |

| Brevo Email Logs |
|---|
| ![Email Logs](docs/screenshots/22-email-logs.png) |

## Quick Start (Docker Compose)

1. Copy `.env.example` to `.env` and fill in `DJANGO_SECRET_KEY`, `EXCHANGE_RATE_API_KEY`, and `BREVO_API_KEY`:
   ```bash
   cp .env.example .env
   ```
2. Build and start PostgreSQL, Redis, Django, Celery Worker, and Celery Beat:
   ```bash
   docker compose up --build -d
   ```
3. Seed initial logins and demo data:
   ```bash
   docker compose exec web python manage.py seed_demo
   ```
   *(Optional CSV importers: `import_clients_csv` and `import_invoices_csv`.)*
4. Open `http://localhost:8000`

For production deployment with hardened HTTPS/security headers, use `docker-compose.prod.yml`.

### Initial Login Credentials (`seed_demo`)

Password for all seeded accounts: **`Nusta@2027`**

| Role | Username | Email |
|---|---|---|
| **CEO** (Admin) | `ceo` | `ceo@nustapaisa.local` |
| **CA** | `ca` | `ca@nustapaisa.local` |
| **Vendor Manager** | `vendor_mgr` | `vendor@nustapaisa.local` |
| **Sales** | `sales` | `sales@nustapaisa.local` |

## Testing & Code Quality

```bash
docker compose exec web pytest -v
docker compose exec web ruff check .
docker compose exec web black --check .
```

## Tech Stack

- Django 5.1 + Django Templates + Tailwind CSS v4 (standalone CLI)
- PostgreSQL 16 + Redis 7 + Celery + Django Celery Beat
- WeasyPrint (PDFs) + OpenPyXL (Excel exports) + Chart.js
- Select2 + Quill 2 + Intro.js
- Brevo Transactional Email API (`BREVO_API_KEY`)

## License

Licensed under the [Apache License 2.0](LICENSE). Copyright 2027 Rotten Grapes Private Limited.
