// Small helpers for the dashboard. No framework needed.
document.addEventListener("DOMContentLoaded", function () {
  // Mobile sidebar toggle
  const sidebar = document.querySelector(".sidebar");
  const backdrop = document.querySelector(".sidebar-backdrop");
  document.querySelectorAll("[data-toggle-sidebar]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      sidebar && sidebar.classList.toggle("show");
      backdrop && backdrop.classList.toggle("show");
    });
  });
  backdrop && backdrop.addEventListener("click", function () {
    sidebar.classList.remove("show");
    backdrop.classList.remove("show");
  });

  // Auto-submit filter selects
  document.querySelectorAll("[data-autosubmit]").forEach(function (el) {
    el.addEventListener("change", function () { el.form.submit(); });
  });

  // Live total on checkout page
  const qty = document.querySelector("#id_quantity");
  const totalEl = document.querySelector("[data-total]");
  if (qty && totalEl) {
    const unit = parseFloat(totalEl.dataset.unit);
    const fmt = new Intl.NumberFormat("en-NG", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    const update = function () {
      const n = Math.max(parseInt(qty.value || "1", 10), 1);
      totalEl.textContent = "₦" + fmt.format(unit * n);
    };
    qty.addEventListener("input", update);
    update();
  }

  // Bootstrap tooltips
  document.querySelectorAll('[data-bs-toggle="tooltip"]').forEach(function (el) {
    new bootstrap.Tooltip(el);
  });
});
