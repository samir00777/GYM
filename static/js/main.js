(() => {
  "use strict";

  const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

  // Navbar turns solid after 80px of scroll, or while the mobile menu is open.
  const navbar = document.querySelector(".gf-navbar");
  const menu = document.getElementById("mainNav");
  let menuOpen = false;
  const paintNavbar = () => navbar.classList.toggle("is-solid", menuOpen || scrollY > 80);
  addEventListener("scroll", paintNavbar, { passive: true });
  menu.addEventListener("show.bs.collapse", () => { menuOpen = true; paintNavbar(); });
  menu.addEventListener("hidden.bs.collapse", () => { menuOpen = false; paintNavbar(); });
  paintNavbar();

  // Toasts: Django messages, plus a notice for pages that are not built yet.
  const toasts = document.getElementById("toasts");
  const showToast = (element) => {
    element.addEventListener("hidden.bs.toast", () => element.remove());
    bootstrap.Toast.getOrCreateInstance(element).show();
  };
  toasts.querySelectorAll(".toast").forEach(showToast);

  document.addEventListener("click", (event) => {
    const link = event.target.closest("[data-soon]");
    if (!link) return;
    event.preventDefault();
    const toast = document.getElementById("toast-template").content.firstElementChild.cloneNode(true);
    toast.querySelector(".toast-body").textContent = `${link.dataset.soon}: coming soon.`;
    toasts.replaceChildren(toast);
    showToast(toast);
  });

  // Counters roll from 0 to their value in 1.5s when they come into view.
  const countUp = (element) => {
    const target = Number(element.dataset.count);
    const start = performance.now();
    const step = (now) => {
      const done = Math.min((now - start) / 1500, 1);
      element.textContent = Math.round(target * (1 - (1 - done) ** 3)).toLocaleString("en-IN");
      if (done < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  };
  if (!reducedMotion) {
    const observer = new IntersectionObserver((entries) => {
      entries.filter((entry) => entry.isIntersecting).forEach((entry) => {
        observer.unobserve(entry.target);
        countUp(entry.target);
      });
    });
    document.querySelectorAll("[data-count]").forEach((element) => observer.observe(element));
  }
})();
