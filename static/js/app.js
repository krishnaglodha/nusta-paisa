(function () {
  const root = document.documentElement;
  const SIDEBAR_KEY = "nusta_sidebar_collapsed";

  // Restore desktop sidebar collapsed state
  if (localStorage.getItem(SIDEBAR_KEY) === "1") {
    root.classList.add("sidebar-collapsed");
  }

  document.addEventListener("DOMContentLoaded", function () {
    const collapseBtn = document.getElementById("sidebar-collapse-btn");
    if (collapseBtn) {
      collapseBtn.addEventListener("click", function () {
        root.classList.toggle("sidebar-collapsed");
        localStorage.setItem(SIDEBAR_KEY, root.classList.contains("sidebar-collapsed") ? "1" : "0");
      });
    }

    // Mobile sidebar drawer
    const drawer = document.getElementById("mobile-sidebar");
    const backdrop = document.getElementById("mobile-backdrop");
    const openBtn = document.getElementById("mobile-menu-btn");
    const closeBtn = document.getElementById("mobile-close-btn");
    const toggleDrawer = (open) => {
      if (!drawer || !backdrop) return;
      drawer.classList.toggle("-translate-x-full", !open);
      backdrop.classList.toggle("hidden", !open);
    };
    if (openBtn) openBtn.addEventListener("click", () => toggleDrawer(true));
    if (closeBtn) closeBtn.addEventListener("click", () => toggleDrawer(false));
    if (backdrop) backdrop.addEventListener("click", () => toggleDrawer(false));

    // Auto-init document line-item calculator, recurring toggle & global Select2
    initLineItemCalculator();
    initRecurringToggle();
    initSelect2(document);
  });

  function initSelect2(scope) {
    if (typeof window.jQuery === "undefined" || !window.jQuery.fn.select2) return;
    const $ = window.jQuery;
    const rootEl = scope || document;
    rootEl.querySelectorAll("select:not(.no-select2)").forEach((el) => {
      if (el.classList.contains("select2-hidden-accessible")) return;
      if (el.closest("template")) return;
      const inInlineFilter = el.closest("form")?.method?.toLowerCase() === "get" && el.closest("form")?.classList.contains("flex");
      const width = el.classList.contains("w-full") ? "100%" : (inInlineFilter ? "resolve" : "100%");
      $(el).select2({
        width: width,
        dropdownAutoWidth: inInlineFilter,
        minimumResultsForSearch: 0,
      });
      // Bridge Select2 selection events to native DOM change events
      $(el).on("select2:select select2:unselect select2:clear", function () {
        el.dispatchEvent(new Event("change", { bubbles: true }));
      });
    });
  }
  window.initSelect2 = initSelect2;

  function initRecurringToggle() {
    const cb = document.getElementById("id_make_recurring");
    const panel = document.getElementById("recurring-panel");
    const freq = document.getElementById("id_rec_frequency");
    const intervalWrap = document.getElementById("custom-interval-wrap");
    if (!cb || !panel) return;
    const sync = () => panel.classList.toggle("hidden", !cb.checked);
    const syncFreq = () => {
      if (intervalWrap && freq) {
        intervalWrap.classList.toggle("hidden", freq.value !== "CUSTOM_DAYS");
      }
    };
    cb.addEventListener("change", sync);
    if (freq) freq.addEventListener("change", syncFreq);
    sync();
    syncFreq();
  }

  function initLineItemCalculator() {
    const container = document.getElementById("line-items-body");
    if (!container) return;
    const addBtn = document.getElementById("add-line-item-btn");
    const emptyTpl = document.getElementById("empty-item-template");
    const totalForms = document.getElementById("id_items-TOTAL_FORMS");
    const clientSelect = document.querySelector("[data-role='client-select']");
    const currencySelect = document.querySelector("[data-role='currency-select']");
    const fxInput = document.querySelector("[data-role='fx-rate']");
    const discountInput = document.querySelector("[data-role='discount']");
    const tdsInput = document.querySelector("[data-role='tds-rate']");
    const clientMeta = window.CLIENT_META || {};
    const currencyMeta = window.CURRENCY_META || {};

    let currentTaxType = window.INITIAL_TAX_TYPE || "CGST_SGST";
    let currentSymbol = "₹";

    const updateFromClient = () => {
      if (!clientSelect) return;
      const meta = clientMeta[clientSelect.value];
      if (!meta) return;
      const syncSelect = (el, val) => {
        if (!el) return;
        el.value = val;
        if (window.jQuery && window.jQuery.fn.select2) {
          window.jQuery(el).trigger("change.select2");
        }
      };
      if (currencySelect && !currencySelect.dataset.userLocked) {
        syncSelect(currencySelect, meta.currency_id);
      }
      const bankSelect = document.querySelector("[name='bank_account']");
      if (bankSelect && !bankSelect.dataset.userLocked && meta.bank_account_id) {
        syncSelect(bankSelect, String(meta.bank_account_id));
      }
      if (fxInput) fxInput.value = meta.fx_rate;
      currentTaxType = meta.tax_type;
      currentSymbol = meta.currency_symbol || "₹";
      if (tdsInput && (!tdsInput.value || Number(tdsInput.value) === 0)) {
        tdsInput.value = meta.default_tds_rate;
      }
      const badge = document.getElementById("tax-type-badge");
      if (badge) {
        const labels = {
          CGST_SGST: "CGST + SGST (Intra-State)",
          IGST: "IGST (Inter-State / SEZ)",
          EXPORT_ZERO: "Export — 0% GST (LUT)",
        };
        badge.textContent = `${labels[currentTaxType] || currentTaxType} • ${meta.place_of_supply}`;
      }
      recalc();
    };

    const updateFromCurrency = () => {
      if (!currencySelect) return;
      const meta = currencyMeta[currencySelect.value];
      if (!meta) return;
      if (fxInput) fxInput.value = meta.fx_rate;
      currentSymbol = meta.symbol || "₹";
      recalc();
    };

    const recalc = () => {
      let subtotal = 0, cgst = 0, sgst = 0, igst = 0;
      container.querySelectorAll("tr.item-row").forEach((row) => {
        const del = row.querySelector("input[type='checkbox'][name$='-DELETE']");
        if (del && del.checked) {
          row.classList.add("opacity-40");
          return;
        }
        row.classList.remove("opacity-40");
        const qty = parseFloat(row.querySelector("[data-col='qty']")?.value || 0) || 0;
        const price = parseFloat(row.querySelector("[data-col='price']")?.value || 0) || 0;
        const gst = parseFloat(row.querySelector("[data-col='gst']")?.value || 0) || 0;
        const taxable = qty * price;
        let lineTax = 0;
        if (currentTaxType === "EXPORT_ZERO") {
          lineTax = 0;
        } else if (currentTaxType === "CGST_SGST") {
          const half = taxable * (gst / 2) / 100;
          cgst += half;
          sgst += half;
          lineTax = half * 2;
        } else {
          const i = taxable * gst / 100;
          igst += i;
          lineTax = i;
        }
        subtotal += taxable;
        const cell = row.querySelector(".line-total-cell");
        if (cell) cell.textContent = `${currentSymbol}${(taxable + lineTax).toFixed(2)}`;
      });

      const discount = Math.min(subtotal, parseFloat(discountInput?.value || 0) || 0);
      const taxableTotal = Math.max(0, subtotal - discount);
      const ratio = subtotal > 0 ? taxableTotal / subtotal : 1;
      cgst *= ratio;
      sgst *= ratio;
      igst *= ratio;
      const grand = taxableTotal + cgst + sgst + igst;
      const fx = parseFloat(fxInput?.value || 1) || 1;
      const grandInr = grand * fx;
      const tdsRate = parseFloat(tdsInput?.value || 0) || 0;
      const tdsAmt = taxableTotal * tdsRate / 100;

      const setText = (id, val) => {
        const el = document.getElementById(id);
        if (el) el.textContent = val;
      };
      setText("sum-subtotal", `${currentSymbol}${subtotal.toFixed(2)}`);
      setText("sum-taxable", `${currentSymbol}${taxableTotal.toFixed(2)}`);
      setText("sum-cgst", `${currentSymbol}${cgst.toFixed(2)}`);
      setText("sum-sgst", `${currentSymbol}${sgst.toFixed(2)}`);
      setText("sum-igst", `${currentSymbol}${igst.toFixed(2)}`);
      setText("sum-grand", `${currentSymbol}${grand.toFixed(2)}`);
      setText("sum-grand-inr", `₹${grandInr.toFixed(2)}`);
      setText("sum-tds", `${currentSymbol}${tdsAmt.toFixed(2)}`);
      setText("sum-net", `${currentSymbol}${(grand - tdsAmt).toFixed(2)}`);
    };

    if (clientSelect) {
      clientSelect.addEventListener("change", () => {
        if (currencySelect) delete currencySelect.dataset.userLocked;
        const bankSelect = document.querySelector("[name='bank_account']");
        if (bankSelect) delete bankSelect.dataset.userLocked;
        updateFromClient();
      });
    }
    const bankSelectEl = document.querySelector("[name='bank_account']");
    if (bankSelectEl) {
      bankSelectEl.addEventListener("change", () => {
        bankSelectEl.dataset.userLocked = "1";
      });
    }
    if (currencySelect) {
      currencySelect.addEventListener("change", () => {
        currencySelect.dataset.userLocked = "1";
        updateFromCurrency();
      });
    }
    [fxInput, discountInput, tdsInput].forEach((el) => {
      if (el) el.addEventListener("input", recalc);
    });
    container.addEventListener("input", recalc);
    container.addEventListener("change", recalc);

    if (addBtn && emptyTpl && totalForms) {
      addBtn.addEventListener("click", () => {
        const idx = parseInt(totalForms.value, 10);
        const html = emptyTpl.innerHTML.replace(/__prefix__/g, idx);
        container.insertAdjacentHTML("beforeend", html);
        totalForms.value = idx + 1;
        initSelect2(container);
        recalc();
      });
    }

    if (clientSelect && clientSelect.value) {
      const meta = clientMeta[clientSelect.value];
      if (meta) {
        currentTaxType = meta.tax_type;
        currentSymbol = meta.currency_symbol || "₹";
      }
    }
    recalc();
  }
})();
