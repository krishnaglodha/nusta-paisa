(function () {
  const shortcuts = () => window.NUSTA_SHORTCUTS || [];
  let pendingPrefix = null;
  let pendingTimer = null;
  let activeIndex = 0;
  let filteredItems = [];

  function isTypingTarget(el) {
    if (!el || !el.tagName) return false;
    const tag = el.tagName.toLowerCase();
    if (tag === "input" || tag === "textarea" || tag === "select") return true;
    if (el.isContentEditable) return true;
    if (el.closest && el.closest(".ql-editor")) return true;
    return false;
  }

  function showChordIndicator(text) {
    const el = document.getElementById("chord-indicator");
    if (!el) return;
    if (!text) {
      el.style.display = "none";
      el.classList.add("hidden");
      return;
    }
    el.textContent = text;
    el.classList.remove("hidden");
    el.style.display = "block";
  }

  function clearChord() {
    pendingPrefix = null;
    if (pendingTimer) clearTimeout(pendingTimer);
    pendingTimer = null;
    showChordIndicator("");
  }

  function openPalette() {
    closeHelp();
    const modal = document.getElementById("cmd-palette-modal");
    const input = document.getElementById("cmd-palette-input");
    if (!modal || !input) return;
    modal.classList.remove("hidden");
    modal.classList.add("flex");
    modal.style.display = "flex";
    input.value = "";
    activeIndex = 0;
    renderPaletteList("");
    setTimeout(() => input.focus(), 10);
  }

  function closePalette() {
    const modal = document.getElementById("cmd-palette-modal");
    if (!modal) return;
    modal.classList.add("hidden");
    modal.classList.remove("flex");
    modal.style.display = "none";
  }

  function renderPaletteList(query) {
    const list = document.getElementById("cmd-palette-list");
    if (!list) return;
    const q = (query || "").trim().toLowerCase();
    filteredItems = shortcuts().filter((s) =>
      !q ||
      s.label.toLowerCase().includes(q) ||
      s.chord.toLowerCase().includes(q) ||
      s.group.toLowerCase().includes(q)
    );
    if (activeIndex >= filteredItems.length) activeIndex = 0;
    if (!filteredItems.length) {
      list.innerHTML = '<div class="px-4 py-6 text-center text-xs text-slate-400">No matching pages.</div>';
      return;
    }
    list.innerHTML = filteredItems.map((item, idx) => {
      const keys = item.chord.split(" ").map((k) => `<kbd class="px-1.5 py-0.5 rounded bg-slate-100 border border-slate-200 text-[10px] font-mono uppercase text-slate-600">${k}</kbd>`).join(" <span class='text-slate-300 text-[10px]'>then</span> ");
      const cls = idx === activeIndex ? "bg-[#39C5C7]/15 text-[#177e80]" : "hover:bg-slate-50 text-slate-800";
      return `<a href="${item.url}" class="flex items-center justify-between px-4 py-2.5 text-sm ${cls}" data-idx="${idx}">
        <span><span class="text-[10px] uppercase tracking-wider text-slate-400 mr-2">${item.group}</span><span class="font-medium">${item.label}</span></span>
        <span class="flex items-center gap-1 shrink-0">${keys}</span>
      </a>`;
    }).join("");
  }

  function openHelp() {
    closePalette();
    const modal = document.getElementById("shortcuts-help-modal");
    const body = document.getElementById("shortcuts-help-body");
    if (!modal || !body) return;
    const items = [
      { label: "Quick Jump / Command Palette", keys: ["⌘/Ctrl", "K"] },
      { label: "Show This Shortcuts Help", keys: ["?"] },
      ...shortcuts().map((s) => ({
        label: s.label,
        keys: s.chord.toUpperCase().split(" "),
        alt: s.alt ? `⌥+${s.alt.toUpperCase()}` : null,
      })),
    ];
    body.innerHTML = items.map((it) => {
      const kHtml = it.keys.map((k) => `<kbd class="px-1.5 py-0.5 rounded bg-slate-100 border border-slate-200 text-[11px] font-mono text-slate-700">${k}</kbd>`).join(" ");
      const altHtml = it.alt ? `<span class="text-[10px] text-slate-400 ml-1">(${it.alt})</span>` : "";
      return `<div class="flex items-center justify-between px-3 py-2 rounded-lg border border-slate-100 bg-slate-50/50">
        <span class="text-xs font-medium text-slate-700">${it.label}</span>
        <span class="flex items-center gap-1 shrink-0">${kHtml}${altHtml}</span>
      </div>`;
    }).join("");
    modal.classList.remove("hidden");
    modal.classList.add("flex");
    modal.style.display = "flex";
  }

  function closeHelp() {
    const modal = document.getElementById("shortcuts-help-modal");
    if (!modal) return;
    modal.classList.add("hidden");
    modal.classList.remove("flex");
    modal.style.display = "none";
  }

  // Expose globally for direct testing/buttons
  window.NUSTA_OPEN_PALETTE = openPalette;
  window.NUSTA_OPEN_HELP = openHelp;

  function init() {
    const paletteModal = document.getElementById("cmd-palette-modal");
    const paletteInput = document.getElementById("cmd-palette-input");
    const helpModal = document.getElementById("shortcuts-help-modal");
    const openBtn = document.getElementById("open-cmd-palette-btn");
    const helpBtn = document.getElementById("open-shortcuts-help-btn");
    const helpClose = document.getElementById("shortcuts-help-close");

    if (openBtn) openBtn.addEventListener("click", openPalette);
    if (helpBtn) helpBtn.addEventListener("click", openHelp);
    if (helpClose) helpClose.addEventListener("click", closeHelp);
    if (paletteModal) paletteModal.addEventListener("click", (e) => { if (e.target === paletteModal) closePalette(); });
    if (helpModal) helpModal.addEventListener("click", (e) => { if (e.target === helpModal) closeHelp(); });

    if (paletteInput) {
      paletteInput.addEventListener("input", () => {
        activeIndex = 0;
        renderPaletteList(paletteInput.value);
      });
      paletteInput.addEventListener("keydown", (e) => {
        if (e.key === "ArrowDown") {
          e.preventDefault();
          activeIndex = (activeIndex + 1) % Math.max(1, filteredItems.length);
          renderPaletteList(paletteInput.value);
        } else if (e.key === "ArrowUp") {
          e.preventDefault();
          activeIndex = (activeIndex - 1 + Math.max(1, filteredItems.length)) % Math.max(1, filteredItems.length);
          renderPaletteList(paletteInput.value);
        } else if (e.key === "Enter" && filteredItems[activeIndex]) {
          e.preventDefault();
          window.location.href = filteredItems[activeIndex].url;
        }
      });
    }

    // Capture phase ensures Select2 / Quill / charts don't swallow navigation shortcuts
    window.addEventListener("keydown", function (e) {
      if (e.key === "Escape") {
        closePalette();
        closeHelp();
        clearChord();
        return;
      }

      const keyLower = (e.key || "").toLowerCase();
      const code = e.code || "";

      // Cmd/Ctrl + K -> Command Palette (works even inside inputs)
      if ((e.metaKey || e.ctrlKey) && (keyLower === "k" || code === "KeyK") && !e.shiftKey && !e.altKey) {
        e.preventDefault();
        e.stopPropagation();
        openPalette();
        return;
      }

      if (isTypingTarget(e.target)) return;

      // Option/Alt + <letter> single-press jump
      if (e.altKey && !e.metaKey && !e.ctrlKey && code.startsWith("Key")) {
        const letter = code.slice(3).toLowerCase();
        const match = shortcuts().find((s) => s.alt === letter);
        if (match) {
          e.preventDefault();
          e.stopPropagation();
          window.location.href = match.url;
          return;
        }
      }

      if (e.metaKey || e.ctrlKey || e.altKey) return;

      // ? -> Shortcuts Help
      if (e.key === "?") {
        e.preventDefault();
        openHelp();
        return;
      }

      // Second key of chord (g + <k> or n + <k>)
      if (pendingPrefix) {
        const chord = `${pendingPrefix} ${keyLower}`;
        clearChord();
        const match = shortcuts().find((s) => s.chord === chord);
        if (match) {
          e.preventDefault();
          window.location.href = match.url;
        }
        return;
      }

      // Start chord
      if (keyLower === "g" || keyLower === "n") {
        pendingPrefix = keyLower;
        showChordIndicator(keyLower === "g" ? "G then… (Go to)" : "N then… (New)");
        pendingTimer = setTimeout(clearChord, 2000);
      }
    }, true);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
