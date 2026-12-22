/**
 * main.js - Presentation and form interactivity helpers for WayUp.
 * Handles mobile navigation toggle, flash alert dismissal, role tab switching,
 * inline field validation feedback, delete confirmation, and filter submission.
 */

document.addEventListener("DOMContentLoaded", () => {
  // Mobile navbar toggle
  const navToggle = document.getElementById("navToggle");
  const navCollapse = document.getElementById("navCollapse");
  if (navToggle && navCollapse) {
    navToggle.addEventListener("click", () => {
      const isOpen = navCollapse.classList.toggle("open");
      navToggle.setAttribute("aria-expanded", String(isOpen));
    });
  }

  // Dismissible flash alerts
  document.querySelectorAll(".alert-close").forEach((btn) => {
    btn.addEventListener("click", () => {
      const alertEl = btn.closest(".alert");
      if (alertEl) alertEl.remove();
    });
  });

  // Login / Register role tab switcher
  document.querySelectorAll("[data-role-switch]").forEach((tab) => {
    tab.addEventListener("click", () => {
      const targetRole = tab.getAttribute("data-role-switch");
      const roleInput = document.getElementById("roleInput");
      if (roleInput) {
        roleInput.value = targetRole;
      }

      document.querySelectorAll("[data-role-switch]").forEach((btn) => {
        const isActive = btn === tab;
        btn.classList.toggle("active", isActive);
        btn.setAttribute("aria-selected", String(isActive));
      });

      document.querySelectorAll("[data-role-panel]").forEach((panel) => {
        const match = panel.getAttribute("data-role-panel") === targetRole;
        panel.style.display = match ? "block" : "none";
        // Disable hidden required inputs so HTML5 validation only checks active role
        panel.querySelectorAll("input, select, textarea").forEach((field) => {
          field.disabled = !match;
          if (!match) clearFieldError(field);
        });
      });
    });
  });

  // Ensure initial hidden role panel inputs are disabled on registration page
  const activeRoleTab = document.querySelector("[data-role-switch].active");
  if (activeRoleTab && document.querySelector("[data-role-panel]")) {
    activeRoleTab.click();
  }

  // Inline field validation beside relevant form fields (preserves server-side checks)
  function clearFieldError(field) {
    field.classList.remove("is-invalid");
    field.removeAttribute("aria-invalid");
    const group = field.closest(".form-group");
    if (!group) return;
    const existing = group.querySelector(".field-error");
    if (existing) existing.remove();
  }

  function showFieldError(field, message) {
    clearFieldError(field);
    field.classList.add("is-invalid");
    field.setAttribute("aria-invalid", "true");
    const group = field.closest(".form-group");
    if (!group) return;
    const err = document.createElement("span");
    err.className = "field-error";
    err.setAttribute("role", "alert");
    err.textContent = message;
    group.appendChild(err);
  }

  document.querySelectorAll("form[data-inline-validate]").forEach((form) => {
    form.setAttribute("novalidate", "novalidate");

    form.querySelectorAll("input, select, textarea").forEach((field) => {
      field.addEventListener("input", () => clearFieldError(field));
      field.addEventListener("change", () => clearFieldError(field));
    });

    form.addEventListener("submit", (event) => {
      let firstInvalid = null;

      form.querySelectorAll("input, select, textarea").forEach((field) => {
        if (field.disabled || field.type === "hidden") return;
        clearFieldError(field);

        if (!field.checkValidity()) {
          let message = field.validationMessage || "Please check this field.";
          if (field.validity.valueMissing) {
            message = "This field is required.";
          } else if (field.validity.typeMismatch && field.type === "email") {
            message = "Please enter a valid email address.";
          } else if (field.validity.tooShort) {
            message = `Please enter at least ${field.minLength} characters.`;
          } else if (field.validity.rangeUnderflow || field.validity.rangeOverflow) {
            message = `Enter a value between ${field.min} and ${field.max}.`;
          }
          showFieldError(field, message);
          if (!firstInvalid) firstInvalid = field;
        }
      });

      const pass = form.querySelector("#password");
      const confirmPass = form.querySelector("#confirm_password");
      if (pass && confirmPass && !confirmPass.disabled && confirmPass.value && pass.value !== confirmPass.value) {
        showFieldError(confirmPass, "Passwords do not match.");
        if (!firstInvalid) firstInvalid = confirmPass;
      }

      if (firstInvalid) {
        event.preventDefault();
        firstInvalid.focus();
      }
    });
  });

  // Confirmation prompt for delete forms
  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      const message = form.getAttribute("data-confirm");
      if (message && !window.confirm(message)) {
        event.preventDefault();
      }
    });
  });

  // Auto-submit filter form when hide_expired checkbox toggles
  const hideExpiredCheckbox = document.getElementById("hideExpiredCheckbox");
  if (hideExpiredCheckbox && hideExpiredCheckbox.form) {
    hideExpiredCheckbox.addEventListener("change", () => {
      hideExpiredCheckbox.form.submit();
    });
  }

  // Keyboard shortcut: press "/" on Explore page to focus search quickly
  const searchInput = document.getElementById("searchQ");
  if (searchInput) {
    document.addEventListener("keydown", (event) => {
      const tag = document.activeElement ? document.activeElement.tagName : "";
      if (event.key === "/" && tag !== "INPUT" && tag !== "TEXTAREA" && tag !== "SELECT") {
        event.preventDefault();
        searchInput.focus();
      }
    });
  }
});
