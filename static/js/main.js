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

  // Toasts: Django messages, and messages from scripts.
  const toasts = document.getElementById("toasts");
  const showToast = (element) => {
    element.addEventListener("hidden.bs.toast", () => element.remove());
    bootstrap.Toast.getOrCreateInstance(element).show();
  };
  toasts.querySelectorAll(".toast").forEach(showToast);

  // Any script can call gainz.toast("Saved").
  const toast = (text) => {
    const element = document.getElementById("toast-template").content.firstElementChild.cloneNode(true);
    element.querySelector(".toast-body").textContent = text;
    toasts.append(element);
    showToast(element);
  };

  // Confetti in lime and orange. Loads the library the first time it is needed.
  const confetti = () => {
    if (reducedMotion) return;
    const fire = () => window.confetti({ particleCount: 140, spread: 80, origin: { y: .7 }, colors: ["#C6FF00", "#FF5A1F", "#F2F5F7"] });
    if (window.confetti) return fire();
    const script = document.createElement("script");
    script.src = document.body.dataset.confetti;
    script.onload = fire;
    document.head.append(script);
  };
  window.gainz = { toast, confetti, reducedMotion };
  if (document.querySelector("[data-celebrate]")) confetti();
  // A view can answer an HTMX request with HX-Trigger: {"gainz:toast": "text", "gainz:confetti": true}
  document.addEventListener("gainz:toast", (event) => toast(event.detail.value));
  document.addEventListener("gainz:confetti", confetti);
  document.addEventListener("htmx:responseError", () => toast("That did not work. Please try again."));
  document.addEventListener("htmx:sendError", () => toast("You seem to be offline. Please try again."));

  // Dark and light theme, remembered in this browser.
  document.querySelectorAll("[data-theme-toggle]").forEach((button) => button.addEventListener("click", () => {
    const next = document.documentElement.dataset.bsTheme === "dark" ? "light" : "dark";
    document.documentElement.dataset.bsTheme = next;
    localStorage.setItem("gf-theme", next);
    document.dispatchEvent(new Event("gainz:theme"));
  }));

  // Before-and-after sliders, and filter forms that submit when a field changes.
  document.addEventListener("input", (event) => {
    const slider = event.target.closest(".gf-before-after input");
    if (slider) slider.parentElement.style.setProperty("--split", `${slider.value}%`);
  });
  document.addEventListener("submit", (event) => {
    const question = event.target.dataset.confirm;
    if (question && !confirm(question)) event.preventDefault();
  });

  // Sections fade up as they come into view.
  const seen = new IntersectionObserver((entries) => entries.forEach((entry) => {
    if (!entry.isIntersecting) return;
    entry.target.classList.add("is-seen");
    seen.unobserve(entry.target);
  }), { rootMargin: "0px 0px -40px" });
  document.querySelectorAll(".gf-reveal").forEach((element) => seen.observe(element));

  // On phones a row of tabs scrolls sideways: start with the open tab in view.
  document.querySelectorAll(".gf-tabs .active").forEach((tab) => {
    const row = tab.closest(".gf-tabs");
    row.scrollLeft = tab.offsetLeft - row.offsetLeft - (row.clientWidth - tab.offsetWidth) / 2;
  });

  // The footer's install button appears when the browser offers to install the app.
  addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    const button = document.getElementById("install-app");
    if (!button) return;
    button.hidden = false;
    button.addEventListener("click", () => { event.prompt(); button.hidden = true; }, { once: true });
  });

  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/service-worker.js").catch(() => {});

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
