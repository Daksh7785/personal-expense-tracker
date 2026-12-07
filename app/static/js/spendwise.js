(() => {
  const THEME_KEY = "spendwise_theme";

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    document.querySelectorAll("[data-theme-icon]").forEach((icon) => {
      icon.className = theme === "dark" ? "fa-solid fa-sun" : "fa-solid fa-moon";
    });
    window.dispatchEvent(new CustomEvent("spendwise:themechange", { detail: { theme } }));
  }

  function initTheme() {
    const saved = localStorage.getItem(THEME_KEY);
    const defaultAttr = document.documentElement.getAttribute("data-default-theme");
    const preferred =
      saved ||
      defaultAttr ||
      (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches
        ? "dark"
        : "light");
    applyTheme(preferred);

    document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const current = document.documentElement.getAttribute("data-theme") || "light";
        const next = current === "dark" ? "light" : "dark";
        localStorage.setItem(THEME_KEY, next);
        applyTheme(next);
      });
    });
  }

  function initSidebar() {
    const sidebar = document.getElementById("swSidebar");
    const backdrop = document.getElementById("swSidebarBackdrop");
    const toggleBtn = document.getElementById("swSidebarToggle");
    if (!sidebar || !backdrop || !toggleBtn) return;

    const close = () => {
      sidebar.classList.remove("open");
      backdrop.classList.remove("open");
    };

    toggleBtn.addEventListener("click", () => {
      sidebar.classList.toggle("open");
      backdrop.classList.toggle("open");
    });

    backdrop.addEventListener("click", close);
  }

  function initToasts() {
    document.querySelectorAll(".sw-toast").forEach((el) => {
      if (window.bootstrap && window.bootstrap.Toast) {
        const toast = new window.bootstrap.Toast(el, { delay: 4500 });
        toast.show();
      }
    });
  }

  function initDoubleSubmitGuard() {
    document.querySelectorAll("form[data-guard-submit]").forEach((form) => {
      form.addEventListener("submit", () => {
        const btn = form.querySelector('button[type="submit"], input[type="submit"]');
        if (btn && !btn.disabled) {
          btn.disabled = true;
          const original = btn.innerHTML;
          btn.dataset.originalHtml = original;
          if (btn.tagName === "BUTTON") {
            btn.innerHTML =
              '<span class="spinner-border spinner-border-sm me-2" role="status"></span>Processing...';
          }
          setTimeout(() => {
            btn.disabled = false;
            if (btn.dataset.originalHtml && btn.tagName === "BUTTON") {
              btn.innerHTML = btn.dataset.originalHtml;
            }
          }, 8000);
        }
      });
    });
  }

  function initPasswordToggles() {
    document.querySelectorAll("[data-toggle-password]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const targetId = btn.getAttribute("data-toggle-password");
        const input = document.getElementById(targetId);
        if (!input) return;
        const showing = input.type === "text";
        input.type = showing ? "password" : "text";
        const icon = btn.querySelector("i");
        if (icon) {
          icon.className = showing ? "fa-regular fa-eye" : "fa-regular fa-eye-slash";
        }
      });
    });
  }

  function initPasswordStrengthMeters() {
    document.querySelectorAll("[data-strength-input]").forEach((input) => {
      const containerId = input.getAttribute("data-strength-input");
      const box = document.getElementById(containerId);
      if (!box) return;

      const fill = box.querySelector(".sw-strength-fill");
      const label = box.querySelector("[data-strength-label]");

      const evaluate = () => {
        const val = input.value || "";
        const checks = {
          len: val.length >= 8,
          upper: /[A-Z]/.test(val),
          lower: /[a-z]/.test(val),
          num: /\d/.test(val),
          sym: /[^A-Za-z0-9]/.test(val),
        };

        Object.entries(checks).forEach(([key, ok]) => {
          const ruleEl = box.querySelector(`[data-rule="${key}"]`);
          if (ruleEl) {
            ruleEl.classList.toggle("met", ok);
            const icon = ruleEl.querySelector("i");
            if (icon) {
              icon.className = ok
                ? "fa-solid fa-circle-check me-1"
                : "fa-regular fa-circle me-1";
            }
          }
        });

        const score = Object.values(checks).filter(Boolean).length;
        const pct = (score / 5) * 100;
        if (fill) {
          fill.style.width = `${pct}%`;
          fill.style.backgroundColor =
            score <= 2 ? "#ef4444" : score === 3 ? "#f59e0b" : score === 4 ? "#0ea5e9" : "#10b981";
        }
        if (label) {
          const names = ["Very Weak", "Weak", "Fair", "Good", "Strong", "Excellent"];
          label.textContent = val ? names[score] : "Enter a strong password";
        }
      };

      input.addEventListener("input", evaluate);
      evaluate();
    });
  }

  function initDeleteConfirmModal() {
    const modalEl = document.getElementById("swDeleteModal");
    if (!modalEl || !window.bootstrap) return;
    const modal = new window.bootstrap.Modal(modalEl);
    const formEl = document.getElementById("swDeleteForm");
    const msgEl = document.getElementById("swDeleteMessage");

    document.addEventListener("click", (e) => {
      const trigger = e.target.closest("[data-delete-url]");
      if (!trigger) return;
      e.preventDefault();
      formEl.action = trigger.getAttribute("data-delete-url");
      msgEl.textContent =
        trigger.getAttribute("data-delete-message") ||
        "Are you sure you want to delete this record? This action cannot be undone.";
      modal.show();
    });
  }

  window.SpendWise = {
    filterCategorySelect(typeSelectId, categorySelectId) {
      const typeEl = document.getElementById(typeSelectId);
      const catEl = document.getElementById(categorySelectId);
      if (!typeEl || !catEl) return;

      const selectedType = typeEl.value;
      let firstMatch = null;
      let currentValid = false;

      Array.from(catEl.options).forEach((opt) => {
        if (!opt.dataset.type) return;
        const match = opt.dataset.type === selectedType;
        opt.hidden = !match;
        opt.disabled = !match;
        if (match && !firstMatch) firstMatch = opt;
        if (match && opt.selected) currentValid = true;
      });

      if (!currentValid && firstMatch) {
        firstMatch.selected = true;
      }
    },
    bindSmartCategorizer(titleId, typeId, catId, hintId) {
      const titleEl = document.getElementById(titleId);
      const typeEl = document.getElementById(typeId);
      const catEl = document.getElementById(catId);
      const hintEl = document.getElementById(hintId);
      if (!titleEl || !typeEl || !catEl || !hintEl) return;

      let timer = null;
      let manualOverride = false;
      catEl.addEventListener("change", () => {
        manualOverride = true;
      });
      typeEl.addEventListener("change", () => {
        manualOverride = false;
        hintEl.textContent = "";
      });

      titleEl.addEventListener("input", () => {
        clearTimeout(timer);
        const val = titleEl.value.trim();
        if (val.length < 3) {
          hintEl.textContent = "";
          return;
        }
        timer = setTimeout(async () => {
          try {
            const resp = await fetch(
              `/transactions/api/suggest-category?title=${encodeURIComponent(val)}&type=${encodeURIComponent(typeEl.value)}`
            );
            const data = await resp.json();
            if (data.suggestion) {
              const s = data.suggestion;
              hintEl.innerHTML = `<i class="fa-solid fa-wand-magic-sparkles text-primary me-1"></i>Suggested: <strong>${s.category_name}</strong> (matched "${s.matched_keyword}")`;
              if (!manualOverride) {
                catEl.value = String(s.category_id);
              }
            } else {
              hintEl.textContent = "";
            }
          } catch (_e) {
            hintEl.textContent = "";
          }
        }, 250);
      });
    },
    bindCurrencyRate(currId, rateWrapId, rateInputId, baseCurrency) {
      const currEl = document.getElementById(currId);
      const wrapEl = document.getElementById(rateWrapId);
      const rateEl = document.getElementById(rateInputId);
      if (!currEl || !wrapEl || !rateEl) return;

      const update = async () => {
        const chosen = currEl.value;
        const diff = chosen !== baseCurrency;
        wrapEl.classList.toggle("d-none", !diff);
        rateEl.required = diff;
        if (!diff) {
          rateEl.value = "1.000000";
        } else {
          try {
            const r = await fetch(`/transactions/api/exchange-rate?from=${chosen}&to=${baseCurrency}`);
            const d = await r.json();
            if (d.configured && d.rate) {
              rateEl.value = d.rate;
            }
          } catch (_e) {}
        }
      };
      currEl.addEventListener("change", update);
      update();
    },
    formatINR(amount) {
      const num = Number(amount || 0);
      return new Intl.NumberFormat("en-IN", {
        style: "currency",
        currency: "INR",
        minimumFractionDigits: 2,
      }).format(num);
    },
    chartColors() {
      const isDark = document.documentElement.getAttribute("data-theme") === "dark";
      return {
        text: isDark ? "#cbd5e1" : "#475569",
        grid: isDark ? "rgba(148, 163, 184, 0.14)" : "rgba(148, 163, 184, 0.25)",
      };
    },
  };

  document.addEventListener("DOMContentLoaded", () => {
    initTheme();
    initSidebar();
    initToasts();
    initDoubleSubmitGuard();
    initPasswordToggles();
    initPasswordStrengthMeters();
    initDeleteConfirmModal();
  });
})();
