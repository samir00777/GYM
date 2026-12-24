(() => {
  "use strict";

  // Shows or hides the password on the sign-in page.
  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-password-toggle]");
    if (!button) return;
    const input = document.querySelector(button.dataset.passwordToggle);
    const visible = input.type === "password";
    input.type = visible ? "text" : "password";
    button.toggleAttribute("data-visible", visible);
    button.setAttribute("aria-label", visible ? "Hide password" : "Show password");
  });

  // "/" jumps to the search, as long as nobody is typing in a field.
  document.addEventListener("keydown", (event) => {
    const typing = event.target.closest("input, textarea, select, [contenteditable]");
    const search = document.querySelector("[data-panel-search]");
    if (event.key !== "/" || typing || !search) return;
    event.preventDefault();
    search.focus();
  });

  // The menu is long: the open page is moved into view.
  const menu = document.querySelector("[data-panel-menu]");
  const here = menu?.querySelector("[aria-current]");
  if (here) menu.scrollTop = here.offsetTop - menu.offsetTop - menu.clientHeight / 2;

  // Django leaves some fields without a name: dates, rows in a table, search boxes.
  // A screen reader then says only "edit". The name is taken from the label or column.
  const text = (element) => element?.textContent.replace(/[:*\s]+$/g, "").trim() || "";
  const nameOf = (field) => {
    if (field.labels?.length) return text(field.labels[0]);
    const cell = field.closest("td");
    if (cell) return text(cell.closest("table").tHead?.rows[0].cells[cell.cellIndex]);
    const name = text(field.closest(".form-row, .fieldBox")?.querySelector("label, legend"));
    const part = field.matches(".vTimeField") ? ", time" : field.matches(".vDateField") ? ", date" : "";
    return name && name + part;
  };
  const nameFields = (root) => {
    root.querySelectorAll("#content :is(input:not([type=hidden]), select, textarea)").forEach((field) => {
      if (field.labels?.length || field.ariaLabel) return;
      const name = nameOf(field);
      if (name) field.setAttribute("aria-label", name);
    });
    root.querySelectorAll(".select2-selection[role=combobox]").forEach((box) => {
      const field = box.closest(".select2-container").previousElementSibling;
      box.removeAttribute("aria-labelledby");
      const name = field.ariaLabel || nameOf(field);
      [box, ...box.querySelectorAll("[role=textbox]")].forEach((part) => part.setAttribute("aria-label", name));
    });
    root.querySelectorAll(".help-tooltip[aria-label]").forEach((icon) => icon.setAttribute("role", "img"));
    root.querySelectorAll(".inline-group thead th").forEach((cell) => {
      if (!text(cell)) cell.innerHTML = '<span class="sr-only">More</span>';
    });
  };
  window.addEventListener("load", () => nameFields(document));
  document.addEventListener("formset:added", () => setTimeout(() => nameFields(document)));

  // A click that the server refused must not look as if it had worked.
  document.body.addEventListener("htmx:responseError", () => {
    window.alert("That did not work. Please load the page again.");
  });
})();
