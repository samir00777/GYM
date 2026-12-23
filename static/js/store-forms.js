(() => {
  "use strict";

  // Checkout: show only the fields that belong to pick-up or delivery.
  const choices = document.querySelectorAll("input[name=fulfilment]");
  if (choices.length) {
    const field = (name) => document.querySelector(`[name=${name}]`).closest(".gf-field");
    const paint = () => {
      const delivery = document.querySelector("input[name=fulfilment]:checked")?.value === "DELIVERY";
      field("branch").hidden = delivery;
      field("address").hidden = !delivery;
      field("pincode").hidden = !delivery;
      field("state").hidden = !delivery;
    };
    choices.forEach((choice) => choice.addEventListener("change", paint));
    paint();
  }

  // Cafe and point of sale: a running total, and a search over the product rows.
  document.querySelectorAll("[data-items]").forEach((box) => {
    const inputs = [...box.querySelectorAll("input[data-price]")];
    const sum = box.querySelector("[data-sum]");
    const add = () => {
      const total = inputs.reduce((all, input) => all + Number(input.dataset.price) * (parseInt(input.value, 10) || 0), 0);
      sum.textContent = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" }).format(total);
    };
    box.addEventListener("input", add);
    add();
    const search = document.querySelector("[data-items-search]");
    search?.addEventListener("input", () => {
      const text = search.value.trim().toLowerCase();
      box.querySelectorAll("li").forEach((row) => { row.hidden = !row.textContent.toLowerCase().includes(text); });
    });
  });
})();
