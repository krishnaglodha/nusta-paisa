(function () {
  function isVisible(el) {
    if (!el) return false;
    const style = window.getComputedStyle(el);
    if (style.display === "none" || style.visibility === "hidden" || style.opacity === "0") {
      return false;
    }
    const rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  }

  function pick(selector) {
    const nodes = document.querySelectorAll(selector);
    for (const el of nodes) {
      if (isVisible(el)) return el;
    }
    return null;
  }

  function step(selector, title, intro, position) {
    return { selector, title, intro, position: position || "auto" };
  }

  function getCommonSteps() {
    return [
      step(
        "#open-cmd-palette-btn",
        "Quick Jump (⌘K / Ctrl+K)",
        "Press ⌘K (or Ctrl+K) anywhere to instantly jump to any page or start creating a document."
      ),
      step(
        "#open-shortcuts-help-btn",
        "Keyboard Shortcuts (?)",
        "Click here or press ? to see all role-aware keyboard shortcuts available to you."
      ),
      step(
        "#open-page-tour-btn",
        "Page Guide (i)",
        "Click this i button anytime on any page to replay the guided walkthrough for that screen."
      ),
    ];
  }

  const TOURS = {
    "core:dashboard": {
      title: "Home",
      intro:
        "Welcome to Rotten Grapes Private Limited's billing workspace. Use this launchpad to jump quickly into your everyday modules.",
      steps: [
        step("aside.sidebar-desktop", "Navigation Sidebar", "Switch between Home, Custom Dashboards, Sales & Billing, Vendors, Compliance & Finance, and Settings.", "right"),
        step("main .grid", "Quick Access Cards", "Open your most-used modules directly from these role-scoped cards."),
      ],
    },
    "dashboards:list": {
      title: "Custom Dashboards",
      intro: "Create personal dashboards combining KPI cards, Profit calculators, per-currency charts, and filtered data tables.",
      steps: [
        step('main a[href*="/dashboards/new/"]', "Create Dashboard", "Click + to create a new private dashboard (e.g., per-client P&L or international non-INR sales)."),
        step("main .grid", "Your Dashboards", "Each dashboard is private to your account and respects your role permissions."),
      ],
    },
    "dashboards:detail": {
      title: "Dashboard View",
      intro: "Customize widgets, filter by date range, reorder cards, and export any widget to CSV.",
      steps: [
        step('main a[href*="/widgets/new/"]', "Add Widget", "Add a KPI card, Profit calculator, Bar/Line/Doughnut chart, or filtered Table."),
        step('main form[method="get"]', "Global Date Filter", "Override the date window across all widgets on this dashboard."),
        step('main a[href*="/export-csv/"]', "Export CSV", "Download the underlying data for any widget as CSV."),
      ],
    },
    "dashboards:create": {
      title: "New Dashboard",
      intro: "Give your custom dashboard a clear name and optional description, then add widgets on the next screen.",
      steps: [step("main form", "Dashboard Details", "Enter a title like 'Satpalda P&L' or 'International Sales' and save.")],
    },
    "dashboards:edit": {
      title: "Edit Dashboard",
      intro: "Update your dashboard's name or description.",
      steps: [step("main form", "Dashboard Details", "Make changes and click Save.")],
    },
    "dashboards:widget_create": {
      title: "Add Dashboard Widget",
      intro: "Configure the widget type, source table (Invoices, Proformas, Quotations, Vendor Payments), and filters.",
      steps: [step("main form", "Widget Builder", "Pick a chart/table/profit type, filter by client, vendor, or currency (charts stay grouped per currency).")],
    },
    "dashboards:widget_edit": {
      title: "Edit Dashboard Widget",
      intro: "Adjust the widget's visualization, data source, date range, or filters.",
      steps: [step("main form", "Widget Configuration", "Update your settings and save to refresh the chart or table.")],
    },
    "clients:list": {
      title: "Clients",
      intro: "Manage all active and archived clients, their GST treatment, currency, and default receiving bank account.",
      steps: [
        step('main a[href*="status=active"]', "Active / Archived Tabs", "Archived clients are hidden from the default list and new invoice dropdowns. Switch tabs to restore them anytime."),
        step('main form[method="get"]', "Search & Filter", "Search by client name, email, or GSTIN and filter by currency."),
        step('main a[href*="/clients/new/"]', "Add Client", "Click + to add a new domestic or international client."),
        step("main table", "Client Directory", "Use the action icons to view, edit, archive/restore, or delete a client."),
      ],
    },
    "clients:detail": {
      title: "Client Profile",
      intro: "Review address, GST/PAN details, default bank account, and active Quotations/Invoices for this client.",
      steps: [
        step("main .flex.gap-1\\.5", "Client Actions", "Use the icon buttons to edit, archive/restore, or delete this client."),
        step("main .grid.lg\\:grid-cols-2", "Linked Documents", "Active Quotations (excluding converted ones) and Tax Invoices appear here."),
      ],
    },
    "clients:create": {
      title: "Add Client",
      intro: "Set up client billing info, GST treatment, currency, and preferred receiving bank account.",
      steps: [step("main form", "Client Form", "Leave receiving bank blank to use your company default bank account on PDFs.")],
    },
    "clients:edit": {
      title: "Edit Client",
      intro: "Update contact details, GSTIN, default TDS rate, or receiving bank account.",
      steps: [step("main form", "Client Form", "Changes apply to future documents created for this client.")],
    },
    "billing:quotation_list": {
      title: "Quotations",
      intro: "Track open quotations and convert approved ones into Proforma Invoices or Tax Invoices.",
      steps: [
        step('main a[href*="status=CONVERTED"]', "Active / Converted Tabs", "Once converted to a Proforma or Invoice, a quotation moves to the Converted tab so deals aren't duplicated."),
        step('main form[method="get"]', "Filters", "Filter by search text, client, status, currency, tax type, or issue date."),
        step('main a[href*="/new/"]', "New Quotation", "Click + to create a new quotation."),
        step("main table", "Bulk Selection & Actions", "Use checkboxes for bulk CSV export, Brevo email sending, or deletion. Row icons open or delete."),
      ],
    },
    "billing:proforma_list": {
      title: "Proforma Invoices",
      intro: "Manage active proforma invoices before converting them into final Tax Invoices.",
      steps: [
        step('main a[href*="status=CONVERTED"]', "Active / Converted Tabs", "Converted proformas move automatically to the Converted tab."),
        step('main form[method="get"]', "Filters", "Filter by client, status, currency, tax type, or date range."),
        step('main a[href*="/new/"]', "New Proforma", "Click + to create a new proforma invoice."),
        step("main table", "Proforma Table", "Select rows for bulk actions, or use the icons to open or delete."),
      ],
    },
    "billing:invoice_list": {
      title: "Tax Invoices",
      intro: "Create, filter, share, email (via Brevo), and manage all Tax Invoices.",
      steps: [
        step('main form[method="get"]', "Invoice Filters", "Search by number/client or filter by status, currency, tax type, and issue date."),
        step('main a[href*="/invoices/new/"]', "New Invoice", "Click + to issue a new invoice (with optional recurring schedule)."),
        step("main table", "Bulk Actions & Row Icons", "Select one, page, or all matching invoices to export CSV, send via Brevo, or delete. Click a number to open details."),
      ],
    },
    "billing:payments_received_list": {
      title: "Payment Received",
      intro: "View every invoice where money or TDS has been received, with currency breakdowns and CSV export.",
      steps: [
        step("main .grid.grid-cols-1", "Collection Summary", "See invoice count, total INR-equivalent received (broken down by currency), and TDS deducted."),
        step('main form[method="get"]', "Filters & CSV Export", "Filter by client, Paid/Partially Paid, currency, or payment date, then download CSV using the icon button."),
        step("main table", "Received Invoices", "Each row shows invoice total, cash received, TDS, remaining balance, and latest payment reference."),
      ],
    },
    "billing:quotation_create": {
      title: "New Quotation",
      intro: "Build a quotation with automatic GST detection, searchable Select2 dropdowns, and rich-text line descriptions.",
      steps: [
        step("main form", "Document Editor", "Pick a client to auto-fill currency, GST type (CGST/SGST vs IGST vs Export), and default bank account."),
        step("#line-items-body", "Line Items", "Descriptions support rich text (bold, lists, links). Use + Add Row for more items."),
      ],
    },
    "billing:quotation_edit": {
      title: "Edit Quotation",
      intro: "Update quotation items, dates, notes, or terms. Totals recalculate automatically.",
      steps: [step("main form", "Document Editor", "Edit details and save to regenerate PDF totals.")],
    },
    "billing:proforma_create": {
      title: "New Proforma Invoice",
      intro: "Create a proforma invoice with automatic tax detection and live totals.",
      steps: [
        step("main form", "Document Details", "Select a client to auto-fill currency, tax treatment, and bank account."),
        step("#line-items-body", "Line Items", "Add rich-text line items and verify live GST totals at the bottom."),
      ],
    },
    "billing:proforma_edit": {
      title: "Edit Proforma Invoice",
      intro: "Update proforma items, bank account, or due date.",
      steps: [step("main form", "Document Editor", "Save to update the proforma and its PDF.")],
    },
    "billing:invoice_create": {
      title: "New Tax Invoice",
      intro: "Issue a GST-compliant Tax Invoice with optional recurring schedule and automatic FX rate lookup.",
      steps: [
        step("main form", "Invoice Details", "Select a client to auto-detect GST type, currency, exchange rate, and receiving bank account."),
        step("#line-items-body", "Rich-Text Line Items", "Add descriptions with formatting, HSN/SAC codes, quantities, and GST rates."),
        step("#id_make_recurring", "Recurring Schedule", "Enable this to auto-generate drafts or send directly via Brevo on a schedule."),
      ],
    },
    "billing:invoice_edit": {
      title: "Edit Tax Invoice",
      intro: "Update invoice details, line items, or recurring schedule settings.",
      steps: [step("main form", "Invoice Editor", "Save to recalculate totals and update the PDF & public share link.")],
    },
    "billing:quotation_detail": {
      title: "Quotation Details",
      intro: "Preview line items, download PDF, email via Brevo, or convert this quotation to a Proforma or Invoice.",
      steps: [
        step("main .flex.flex-wrap.gap-2", "Document Actions", "Download PDF, edit, delete, or convert directly to the next stage."),
        step('main form[action*="/send/"]', "Send via Brevo", "Email this quotation with its PDF attached right from here."),
      ],
    },
    "billing:proforma_detail": {
      title: "Proforma Details",
      intro: "Review the proforma invoice, email the client via Brevo, or convert it to a Tax Invoice.",
      steps: [
        step("main .flex.flex-wrap.gap-2", "Document Actions", "Download PDF, edit, delete, or convert to a final Tax Invoice."),
        step('main form[action*="/send/"]', "Send via Brevo", "Send the proforma PDF to the client with one click."),
      ],
    },
    "billing:invoice_detail": {
      title: "Invoice Details",
      intro: "Share a public client link, download PDF, record payments/TDS, and email via Brevo.",
      steps: [
        step("main .flex.flex-wrap.gap-2", "Share, PDF & Actions", "Copy the unauthenticated public invoice link, open Public View, download PDF, edit, or delete."),
        step('main form[action*="/payments/add/"]', "Record Payment & TDS", "Log received payments and client-deducted TDS. Status updates to Partially Paid or Paid automatically."),
        step('main form[action*="/send/"]', "Send via Brevo", "Send this invoice PDF and your Bottom Marketing note via Brevo."),
      ],
    },
    "billing:recurring_list": {
      title: "Recurring Invoices",
      intro: "Monitor automated billing schedules that run daily via Celery Beat (08:00 IST).",
      steps: [step("main table", "Schedule Controls", "Use the action icons to edit, Run Now, pause, or resume each schedule.")],
    },
    "vendors:vendor_list": {
      title: "Vendors",
      intro: "Maintain vendor profiles, GSTINs, PANs, and default TDS sections/rates.",
      steps: [
        step('main a[href*="/vendors/new/"]', "Add Vendor", "Click + to register a new vendor."),
        step("main table", "Vendor Directory", "Edit or delete vendors using the row icon buttons."),
      ],
    },
    "vendors:payment_list": {
      title: "Vendor Payments",
      intro: "Track bills paid to vendors, input GST credit (ITC), TDS payable, and optional client attribution for profit charts.",
      steps: [
        step('main a[href*="/payments/new/"]', "Record Vendor Payment", "Click + to log a vendor bill/payment (optionally tag a client for custom profit dashboards)."),
        step("main table", "Payment Ledger", "Edit or delete payments using the icon buttons. Linked items sync to the Accounts Checklist automatically."),
      ],
    },
    "checklist:list": {
      title: "Accounts Checklist (CA)",
      intro: "Central GST & TDS compliance tracker covering both client receivables and vendor payables.",
      steps: [
        step("main .grid.grid-cols-1", "Pending Summary", "See total entries and pending GST / TDS counts and INR amounts."),
        step('main form[method="get"]', "Filters & N/A Toggle", "Zero-GST export rows are hidden by default. Toggle 'Show N/A (0% exports)' to inspect them."),
        step("main table", "Update GST & TDS Status", "Record filing statuses, ARN/CIN/26AS references, and CA notes, then click the checkmark icon to save each row."),
      ],
    },
    "documents:list": {
      title: "Documentation",
      intro: "Store and share monthly bank statements and finance files securely with CEO and CA access.",
      steps: [
        step('main a[href*="/documents/new/"]', "Upload Document", "Click + to upload a bank statement or compliance PDF."),
        step("main table", "Document Vault", "Use the icons to download, edit metadata, or delete documents."),
      ],
    },
    "reports:index": {
      title: "GST & Financial Reports",
      intro: "Generate GSTR-1, GSTR-3B, Monthly, and Quarterly (FY) reports and export to CSV, Excel, or PDF.",
      steps: [
        step("main .border-b.pb-3", "Report Tabs", "Switch between GSTR-1, GSTR-3B, Monthly, and Quarterly reports."),
        step('main form[method="get"]', "Period Selection", "Select dates, month, or Indian FY quarter and click Apply."),
        step('main a[href*="export=csv"]', "Export Options", "Export the current view directly to CSV, Excel (.xlsx), or PDF."),
      ],
    },
    "core:currency_list": {
      title: "Currencies & FX Rates",
      intro: "Inspect live ExchangeRate-API v6 rates converted to INR and manage supported currencies.",
      steps: [
        step('main form[action*="refresh"]', "Refresh FX Rates", "Sync the latest rates from ExchangeRate-API on demand."),
        step("main table", "Active Currencies", "Base currency is INR. All foreign currencies store their latest INR conversion rate."),
      ],
    },
    "core:settings": {
      title: "Company Settings",
      intro: "Configure company info, logo & signature branding, bottom marketing text, multiple bank accounts, and Brevo email.",
      steps: [
        step("main .border-b", "Settings Tabs", "Switch between Company Profile, Branding & Invoice Defaults, Bank Accounts, and Brevo Email."),
        step("main form", "Configuration", "Upload your logo/signature, add multiple receiving bank accounts, or configure your verified Brevo sender."),
      ],
    },
    "notifications:logs": {
      title: "Email Logs",
      intro: "Audit every Brevo transactional email sent for quotations, invoices, reminders, and user invites.",
      steps: [step("main table", "Delivery History", "Inspect recipient, email type, subject, status, timestamp, and any API errors.")],
    },
    "accounts:user_list": {
      title: "Users & Roles",
      intro: "Invite team members without setting a password — they receive a one-time setup link via Brevo.",
      steps: [
        step('main a[href*="/users/new/"]', "Invite User", "Click + to add a user and send them a password-setup invite email."),
        step("main table", "User Controls", "Use the email icon to resend an invite or the pencil icon to edit roles and active status."),
      ],
    },
    "accounts:token_list": {
      title: "MCP API Tokens",
      intro: "Generate scoped Bearer tokens to connect AI agents to the Streamable HTTP MCP endpoint.",
      steps: [
        step("main form", "Generate Token", "Create a named token (the raw value is shown once only)."),
        step("main table", "Active Tokens", "Track last-used timestamps and revoke tokens immediately using the revoke icon."),
      ],
    },
    "accounts:profile": {
      title: "My Profile",
      intro: "View and update your personal details and password.",
      steps: [step("main form", "Profile Settings", "Save your changes below.")],
    },
  };

  function buildFallbackTour() {
    const title = document.querySelector("header h1")?.textContent?.trim() || "This Page";
    return {
      title,
      intro: `Quick guide to ${title}. Use the controls below to filter, manage, or update records.`,
      steps: [
        step('main form[method="get"]', "Search & Filter", "Narrow down records using the filters here."),
        step('main a[href*="/new/"]', "Create New", "Add a new record using this button."),
        step("main table", "Data Table", "Browse records and use the icon buttons on each row for quick actions."),
        step("main form", "Form", "Fill out the fields here and save your changes."),
      ],
    };
  }

  function startPageTour() {
    if (typeof window.introJs !== "function") {
      alert("Guided tour library (Intro.js) could not be loaded. Check your internet connection and refresh.");
      return;
    }

    const app = document.body.dataset.tourApp || "";
    const page = document.body.dataset.tourPage || "";
    const key = app && page ? `${app}:${page}` : page;
    const def = TOURS[key] || TOURS[page] || buildFallbackTour();

    const steps = [
      {
        title: def.title,
        intro: def.intro,
      },
    ];

    const used = new Set();
    for (const s of (def.steps || []).concat(getCommonSteps())) {
      const el = pick(s.selector);
      if (!el || used.has(el)) continue;
      used.add(el);
      steps.push({
        element: el,
        title: s.title,
        intro: s.intro,
        position: s.position || "auto",
      });
    }

    window
      .introJs()
      .setOptions({
        steps,
        showProgress: true,
        showBullets: false,
        exitOnOverlayClick: true,
        disableInteraction: false,
        scrollToElement: true,
        nextLabel: "Next →",
        prevLabel: "← Back",
        doneLabel: "Got it",
      })
      .start();
  }

  window.startPageTour = startPageTour;

  function init() {
    const btn = document.getElementById("open-page-tour-btn");
    if (btn && btn.dataset.tourBound !== "1") {
      btn.dataset.tourBound = "1";
      btn.addEventListener("click", function (e) {
        e.preventDefault();
        startPageTour();
      });
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
